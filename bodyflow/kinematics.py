"""Fast, deterministic two-bone inverse kinematics helpers."""

from __future__ import annotations

import math

from .models import Vec3


def _dot(a: Vec3, b: Vec3) -> float:
    return a.x*b.x + a.y*b.y + a.z*b.z


def _sub(a: Vec3, b: Vec3) -> Vec3:
    return Vec3(a.x-b.x, a.y-b.y, a.z-b.z)


def _add(a: Vec3, b: Vec3) -> Vec3:
    return Vec3(a.x+b.x, a.y+b.y, a.z+b.z)


def _scale(v: Vec3, k: float) -> Vec3:
    return Vec3(v.x*k, v.y*k, v.z*k)


def _length(v: Vec3) -> float:
    return math.sqrt(_dot(v, v))


def _unit(v: Vec3) -> Vec3:
    length = _length(v)
    return _scale(v, 1.0/length) if length > 1e-10 else Vec3(0.0, 0.0, 1.0)


def solve_two_bone_ik(
    root: Vec3,
    target: Vec3,
    upper_length: float,
    lower_length: float,
    bend_direction: Vec3,
) -> tuple[Vec3, Vec3]:
    """Return middle joint and reachable endpoint without stretching segments."""
    values=(root.x,root.y,root.z,target.x,target.y,target.z,
            bend_direction.x,bend_direction.y,bend_direction.z,
            upper_length,lower_length)
    if not all(math.isfinite(v) for v in values):
        raise ValueError("IK inputs must be finite.")
    if upper_length <= 0.0 or lower_length <= 0.0:
        raise ValueError("IK segment lengths must be positive.")
    delta=_sub(target,root)
    direction=_unit(delta)
    raw_distance=_length(delta)
    epsilon=min(1e-5,min(upper_length,lower_length)*1e-4)
    distance=min(max(raw_distance,abs(upper_length-lower_length)+epsilon),
                 upper_length+lower_length-epsilon)
    endpoint=_add(root,_scale(direction,distance))
    projected=_sub(bend_direction,_scale(direction,_dot(bend_direction,direction)))
    projected_length=_length(projected)
    if projected_length <= 1e-8:
        fallback=Vec3(0.0,1.0,0.0) if abs(direction.y)<0.9 else Vec3(1.0,0.0,0.0)
        projected=_sub(fallback,_scale(direction,_dot(fallback,direction)))
        projected_length=_length(projected)
    bend=_scale(projected,1.0/max(projected_length,1e-10))
    along=(upper_length**2+distance**2-lower_length**2)/(2.0*distance)
    height=math.sqrt(max(0.0,upper_length**2-along**2))
    middle=_add(root,_add(_scale(direction,along),_scale(bend,height)))
    return middle,endpoint
