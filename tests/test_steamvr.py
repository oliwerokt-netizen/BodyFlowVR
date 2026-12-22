import math

import pytest

from bodyflow.steamvr import OpenVRPoseSource


class FakeMatrix:
    def __init__(self, matrix):
        self.m = matrix


class FakePose:
    def __init__(self, matrix, valid=True):
        self.mDeviceToAbsoluteTracking = FakeMatrix(matrix)
        self.bPoseIsValid = valid


class FakePoseBuffer:
    def __call__(self):
        return self


class FakePoseBufferType:
    def __mul__(self, count):
        return FakePoseBuffer()


class FakeOpenVR:
    VRApplication_Utility = 2
    TrackingUniverseStanding = 1
    TrackedDeviceClass_Invalid = 0
    TrackedDeviceClass_HMD = 1
    TrackedDeviceClass_Controller = 2
    TrackedControllerRole_Invalid = 0
    TrackedControllerRole_LeftHand = 1
    TrackedControllerRole_RightHand = 2
    k_unTrackedDeviceIndex_Hmd = 0
    k_unMaxTrackedDeviceCount = 4
    TrackedDevicePose_t = FakePoseBufferType()

    def __init__(self, *, initialize_error=None, connected=None, poses=None):
        self.initialize_error = initialize_error
        self.connected = connected or [True, True, True, False]
        self.poses = poses or [identity_pose(), identity_pose(), identity_pose(), identity_pose()]
        self.classes = [1, 2, 2, 0]
        self.roles = [0, 1, 2, 0]
        self.initialized_with = None
        self.shutdown_calls = 0
        self.pose_query = None

    def init(self, app_type):
        self.initialized_with = app_type
        if self.initialize_error:
            raise self.initialize_error
        return self

    def shutdown(self):
        self.shutdown_calls += 1

    def isTrackedDeviceConnected(self, index):
        return self.connected[index]

    def getTrackedDeviceClass(self, index):
        return self.classes[index]

    def getControllerRoleForTrackedDeviceIndex(self, index):
        return self.roles[index]

    def getDeviceToAbsoluteTrackingPose(self, origin, prediction, poses):
        self.pose_query = (origin, prediction)
        return self.poses

    def VRChaperone(self):
        return getattr(self, "chaperone", None)


def identity_matrix(x=0.0, y=0.0, z=0.0):
    return [
        [1.0, 0.0, 0.0, x],
        [0.0, 1.0, 0.0, y],
        [0.0, 0.0, 1.0, z],
    ]


def identity_pose(x=0.0, y=0.0, z=0.0, valid=True):
    return FakePose(identity_matrix(x, y, z), valid=valid)


def yaw_matrix(angle_degrees):
    angle = math.radians(angle_degrees)
    cosine = math.cos(angle)
    sine = math.sin(angle)
    return [
        [cosine, 0.0, sine, 0.0],
        [0.0, 1.0, 0.0, 0.0],
        [-sine, 0.0, cosine, 0.0],
    ]


def test_openvr_initializes_utility_runtime_and_reads_hmd_and_controller_roles():
    fake = FakeOpenVR(
        poses=[
            identity_pose(0.1, 1.65, -0.3),
            identity_pose(-0.2, 1.1, -0.1),
            identity_pose(0.2, 1.1, -0.1),
            identity_pose(),
        ]
    )
    source = OpenVRPoseSource(openvr_module=fake)

    source.start()
    result = source.read_frame()

    assert fake.initialized_with == fake.VRApplication_Utility
    assert fake.pose_query == (fake.TrackingUniverseStanding, 0.0)
    assert result.connected is True
    assert result.hmd.position.x == pytest.approx(0.1)
    assert result.hmd.position.y == pytest.approx(1.65)
    assert result.hmd.position.z == pytest.approx(0.3)
    assert result.left_controller.position.x == pytest.approx(-0.2)
    assert result.right_controller.position.x == pytest.approx(0.2)
    source.stop()
    assert fake.shutdown_calls == 1


def test_openvr_reflects_z_axis_and_converts_rotation_matrix_to_yaw():
    hmd = FakePose(yaw_matrix(30.0), valid=True)
    fake = FakeOpenVR(poses=[hmd, identity_pose(), identity_pose(), identity_pose()])
    source = OpenVRPoseSource(openvr_module=fake)

    source.start()
    result = source.read_frame()

    assert result.hmd.rotation.y == pytest.approx(-30.0)
    assert result.hmd.rotation.x == pytest.approx(0.0)
    assert result.hmd.rotation.z == pytest.approx(0.0)
    source.stop()


def test_invalid_hmd_pose_is_propagated_without_stale_coordinates():
    invalid_hmd = identity_pose(8.0, 8.0, 8.0, valid=False)
    fake = FakeOpenVR(poses=[invalid_hmd, identity_pose(), identity_pose(), identity_pose()])
    source = OpenVRPoseSource(openvr_module=fake)

    source.start()
    result = source.read_frame()

    assert result.connected is False
    assert result.hmd.valid is False
    assert result.hmd.position.x == pytest.approx(0.0)
    source.stop()


def test_disconnected_controller_is_returned_as_none():
    fake = FakeOpenVR(connected=[True, True, False, False])
    source = OpenVRPoseSource(openvr_module=fake)

    source.start()
    result = source.read_frame()

    assert result.left_controller is not None
    assert result.right_controller is None
    source.stop()


def test_runtime_initialization_failure_is_exposed_and_frame_is_invalid():
    fake = FakeOpenVR(initialize_error=RuntimeError("SteamVR is not running"))
    source = OpenVRPoseSource(openvr_module=fake)

    source.start()
    result = source.read_frame()

    assert source.runtime_available is False
    assert "SteamVR is not running" in source.error
    assert result.connected is False
    assert result.hmd.valid is False
    source.stop()


def test_stop_is_safe_when_runtime_never_initialized():
    source = OpenVRPoseSource(openvr_module=FakeOpenVR(initialize_error=RuntimeError("no runtime")))

    source.start()
    source.stop()
    source.stop()


def test_non_finite_hmd_matrix_invalidates_the_whole_frame():
    bad_matrix = identity_matrix(float("nan"), 1.65, 0.0)
    fake = FakeOpenVR(
        poses=[FakePose(bad_matrix), identity_pose(), identity_pose(), identity_pose()]
    )
    source = OpenVRPoseSource(openvr_module=fake)

    source.start()
    result = source.read_frame()

    assert result.connected is False
    assert result.hmd.valid is False
    source.stop()


class FakeVector3:
    def __init__(self, x, y, z):
        self.v = [x, y, z]


class FakeQuad:
    def __init__(self, corners):
        self.vCorners = [FakeVector3(*corner) for corner in corners]


class FakeChaperone:
    def __init__(self, quad):
        self.quad = quad

    def getPlayAreaRect(self):
        return self.quad


def test_openvr_chaperone_bounds_are_reflected_into_bodyflow_z_coordinates():
    chaperone = FakeChaperone(FakeQuad([
        (-1.0, 0.0, -1.5),
        (1.0, 0.0, -1.5),
        (1.0, 0.0, 1.5),
        (-1.0, 0.0, 1.5),
    ]))
    fake = FakeOpenVR()
    fake.chaperone = chaperone
    source = OpenVRPoseSource(openvr_module=fake)

    source.start()
    bounds = source.get_play_area_bounds()

    assert bounds == ((-1.0, 1.5), (1.0, 1.5), (1.0, -1.5), (-1.0, -1.5))
    assert source.runtime_available is True
    source.stop()


def test_openvr_chaperone_bounds_unavailable_or_non_finite_return_empty_without_breaking_tracking():
    fake = FakeOpenVR()
    fake.chaperone = FakeChaperone(FakeQuad([
        (-1.0, 0.0, -1.0),
        (1.0, 0.0, -1.0),
        (float("nan"), 0.0, 1.0),
        (-1.0, 0.0, 1.0),
    ]))
    source = OpenVRPoseSource(openvr_module=fake)

    source.start()
    bounds = source.get_play_area_bounds()
    frame_result = source.read_frame()

    assert bounds == ()
    assert frame_result.connected is True
    assert source.runtime_available is True
    source.stop()
