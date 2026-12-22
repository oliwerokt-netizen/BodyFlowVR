"""Optional SteamVR/OpenVR tracking source.

The OpenVR dependency is imported only when the hardware source is started so
BodyFlow VR can still run in simulator mode without SteamVR installed.
"""

from __future__ import annotations

import importlib
import math
import time
from typing import Any, Protocol

from .models import Euler3, TrackingFrame, Transform, Vec3


class PoseSource(Protocol):
    """Structural contract shared by hardware and simulator pose sources."""

    def start(self) -> None: ...

    def read_frame(self) -> TrackingFrame: ...

    def stop(self) -> None: ...


class OpenVRPoseSource:
    """Read HMD and controller transforms from the active SteamVR runtime."""

    def __init__(self, openvr_module: Any | None = None):
        self._module = openvr_module
        self._vr: Any | None = None
        self.runtime_available = False
        self.error = "SteamVR has not been started."

    def start(self) -> None:
        """Initialize OpenVR once; retain an error state if the runtime is absent."""
        if self.runtime_available:
            return
        try:
            if self._module is None:
                self._module = importlib.import_module("openvr")
            self._vr = self._module.init(self._module.VRApplication_Utility)
            self.runtime_available = True
            self.error = ""
        except Exception as exc:  # OpenVR raises runtime-specific exception types.
            self._vr = None
            self.runtime_available = False
            self.error = str(exc) or exc.__class__.__name__

    def read_frame(self) -> TrackingFrame:
        """Read one pose sample and invalidate it instead of reusing stale data."""
        now = time.monotonic()
        if not self.runtime_available or self._vr is None or self._module is None:
            return _invalid_frame(now, self.error or "SteamVR is unavailable.")

        try:
            module = self._module
            pose_buffer = (
                module.TrackedDevicePose_t * module.k_unMaxTrackedDeviceCount
            )()
            poses = self._vr.getDeviceToAbsoluteTrackingPose(
                module.TrackingUniverseStanding,
                0.0,
                pose_buffer,
            )
            if poses is None:
                poses = pose_buffer

            hmd_index = module.k_unTrackedDeviceIndex_Hmd
            hmd_pose = poses[hmd_index]
            hmd_connected = self._vr.isTrackedDeviceConnected(hmd_index)
            hmd_valid = hmd_connected and bool(hmd_pose.bPoseIsValid)
            if not hmd_valid:
                hmd_transform = _zero_transform(valid=False)
                connected = False
            else:
                hmd_transform = _convert_transform(hmd_pose)
                connected = True

            left_transform: Transform | None = None
            right_transform: Transform | None = None
            for index in range(module.k_unMaxTrackedDeviceCount):
                if index == hmd_index or not self._vr.isTrackedDeviceConnected(index):
                    continue
                if self._vr.getTrackedDeviceClass(index) != module.TrackedDeviceClass_Controller:
                    continue
                pose = poses[index]
                if not bool(pose.bPoseIsValid):
                    continue
                role = _controller_role(self._vr, module, index)
                if role == module.TrackedControllerRole_LeftHand:
                    left_transform = _convert_transform(pose)
                elif role == module.TrackedControllerRole_RightHand:
                    right_transform = _convert_transform(pose)

            return TrackingFrame(
                timestamp=now,
                hmd=hmd_transform,
                left_controller=left_transform,
                right_controller=right_transform,
                connected=connected,
                source="steamvr",
            )
        except Exception as exc:
            self.error = f"SteamVR pose read failed: {exc}"
            return _invalid_frame(now, self.error)

    def get_play_area_bounds(self) -> tuple[tuple[float, float], ...]:
        """Return SteamVR's four Chaperone corners as BodyFlow X/Z points.

        OpenVR's forward axis is -Z; BodyFlow mirrors Z to +Z. This query is
        read-only and intentionally fails soft while Chaperone calibration is
        still loading or when no boundary is configured.
        """
        if not self.runtime_available or self._module is None:
            return ()
        try:
            factory = getattr(self._module, "VRChaperone", None)
            if not callable(factory):
                return ()
            chaperone = factory()
            rectangle = chaperone.getPlayAreaRect()
            corners = getattr(rectangle, "vCorners", None)
            if corners is None or len(corners) != 4:
                return ()

            points: list[tuple[float, float]] = []
            for corner in corners:
                vector = getattr(corner, "v", None)
                if vector is None or len(vector) < 3:
                    return ()
                x = float(vector[0])
                z = -float(vector[2])
                if not math.isfinite(x) or not math.isfinite(z):
                    return ()
                points.append((x, z))
            return tuple(points)
        except Exception:
            # Boundary data may not exist yet even while the HMD is tracking.
            return ()

    def stop(self) -> None:
        """Shut down the OpenVR session once if it was initialized."""
        if self.runtime_available and self._module is not None:
            try:
                self._module.shutdown()
            except Exception as exc:
                self.error = f"SteamVR shutdown warning: {exc}"
        self._vr = None
        self.runtime_available = False


def _controller_role(vr: Any, module: Any, index: int) -> int:
    """Return a controller role, preferring the OpenVR role API."""
    role_reader = getattr(vr, "getControllerRoleForTrackedDeviceIndex", None)
    if callable(role_reader):
        try:
            return role_reader(index)
        except Exception:
            pass

    property_id = getattr(module, "Prop_ControllerRoleHint_Int32", None)
    property_reader = getattr(vr, "getInt32TrackedDeviceProperty", None)
    if property_id is not None and callable(property_reader):
        try:
            return property_reader(index, property_id)
        except Exception:
            return module.TrackedControllerRole_Invalid
    return module.TrackedControllerRole_Invalid


def _convert_transform(pose: Any) -> Transform:
    """Reflect SteamVR's -Z-forward frame into BodyFlow's +Z-forward frame."""
    matrix = pose.mDeviceToAbsoluteTracking.m
    values = [float(matrix[row][column]) for row in range(3) for column in range(4)]
    if not all(math.isfinite(value) for value in values):
        raise ValueError("OpenVR returned a non-finite device transform")
    position = Vec3(values[3], values[7], -values[11])

    # F R F (F = diag(1, 1, -1)) keeps a proper rotation after reflecting Z.
    signs = (1.0, 1.0, -1.0)
    rotation_matrix = [
        [float(matrix[row][column]) * signs[row] * signs[column] for column in range(3)]
        for row in range(3)
    ]
    pitch_sine = max(-1.0, min(1.0, -rotation_matrix[1][2]))
    pitch = math.asin(pitch_sine)
    cosine_pitch = math.cos(pitch)
    if abs(cosine_pitch) > 1e-7:
        yaw = math.atan2(rotation_matrix[0][2], rotation_matrix[2][2])
        roll = math.atan2(rotation_matrix[1][0], rotation_matrix[1][1])
    else:
        yaw = math.atan2(-rotation_matrix[2][0], rotation_matrix[0][0])
        roll = 0.0

    rotation = Euler3(
        math.degrees(pitch),
        math.degrees(yaw),
        math.degrees(roll),
    )
    return Transform(position=position, rotation=rotation, valid=True)


def _zero_transform(*, valid: bool) -> Transform:
    return Transform(
        position=Vec3(0.0, 0.0, 0.0),
        rotation=Euler3(0.0, 0.0, 0.0),
        valid=valid,
    )


def _invalid_frame(timestamp: float, diagnostic: str) -> TrackingFrame:
    return TrackingFrame(
        timestamp=timestamp,
        hmd=_zero_transform(valid=False),
        left_controller=None,
        right_controller=None,
        connected=False,
        source="steamvr",
    )
