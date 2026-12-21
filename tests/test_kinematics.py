import math

import pytest

from bodyflow.kinematics import solve_two_bone_ik
from bodyflow.models import Vec3


def distance(a, b):
    return math.sqrt((a.x-b.x)**2 + (a.y-b.y)**2 + (a.z-b.z)**2)


def test_two_bone_solver_preserves_bone_lengths_for_reachable_target():
    root = Vec3(0.0, 1.0, 0.0)
    target = Vec3(0.2, 0.4, 0.1)
    middle, endpoint = solve_two_bone_ik(root, target, 0.42, 0.36, Vec3(1.0, 0.0, 0.0))
    assert distance(root, middle) == pytest.approx(0.42, abs=1e-6)
    assert distance(middle, endpoint) == pytest.approx(0.36, abs=1e-6)
    assert distance(endpoint, target) < 1e-8


def test_two_bone_solver_clamps_unreachable_target_without_stretching():
    root = Vec3(0.0, 0.0, 0.0)
    target = Vec3(3.0, 0.0, 0.0)
    middle, endpoint = solve_two_bone_ik(root, target, 0.4, 0.3, Vec3(0.0, 1.0, 0.0))
    assert distance(root, middle) == pytest.approx(0.4, abs=1e-5)
    assert distance(middle, endpoint) == pytest.approx(0.3, abs=1e-5)
    assert distance(root, endpoint) < 0.701


def test_two_bone_solver_uses_finite_fallback_for_collinear_bend_direction():
    middle, endpoint = solve_two_bone_ik(
        Vec3(0.0, 0.0, 0.0), Vec3(0.0, 0.0, 0.5),
        0.4, 0.4, Vec3(0.0, 0.0, 1.0)
    )
    assert all(math.isfinite(value) for value in (
        middle.x, middle.y, middle.z, endpoint.x, endpoint.y, endpoint.z
    ))


@pytest.mark.parametrize("upper,lower", [(0.0, 0.4), (-0.2, 0.4)])
def test_two_bone_solver_rejects_non_positive_segment_lengths(upper, lower):
    with pytest.raises(ValueError):
        solve_two_bone_ik(Vec3(0,0,0), Vec3(0,0,0.5), upper, lower, Vec3(0,1,0))
