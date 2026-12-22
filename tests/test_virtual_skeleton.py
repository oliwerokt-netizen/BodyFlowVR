from dataclasses import replace
import math

import pytest

from bodyflow.estimator import PoseEstimator
from bodyflow.models import AppConfig, Euler3, TrackerPose, TrackingFrame, Transform, Vec3
from bodyflow.osc import build_tracker_messages


def _frame(left=True, right=True):
    return TrackingFrame(
        timestamp=1.0,
        hmd=Transform(Vec3(0.0, 1.65, 0.0), Euler3(0.0, 0.0, 0.0)),
        left_controller=Transform(Vec3(-0.25, 1.10, 0.30)) if left else None,
        right_controller=Transform(Vec3(0.25, 1.10, 0.30)) if right else None,
        connected=True,
        source="simulator",
    )


def test_estimator_builds_named_full_body_skeleton_and_eight_virtual_points():
    pose = PoseEstimator(AppConfig()).update(_frame())
    names = {joint.name for joint in pose.skeleton}
    assert {
        "head", "neck", "chest", "pelvis", "left_shoulder", "right_shoulder",
        "left_elbow", "right_elbow", "left_hand", "right_hand", "left_hip",
        "right_hip", "left_knee", "right_knee", "left_ankle", "right_ankle",
        "left_foot", "right_foot",
    }.issubset(names)
    assert {tracker.tracker_id for tracker in pose.tracker_poses} == set(range(1, 9))
    assert all(math.isfinite(value) for joint in pose.skeleton for value in (
        joint.position.x, joint.position.y, joint.position.z, joint.confidence
    ))


def test_controller_anchors_hands_and_missing_controllers_lower_confidence():
    tracked = PoseEstimator(AppConfig()).update(_frame())
    inferred = PoseEstimator(AppConfig()).update(_frame(False, False))
    by_name = {joint.name: joint for joint in tracked.skeleton}
    without = {joint.name: joint for joint in inferred.skeleton}
    assert by_name["left_hand"].source == "controller"
    assert by_name["right_hand"].source == "controller"
    assert without["left_hand"].source == "estimated"
    assert without["right_hand"].source == "estimated"
    assert by_name["left_hand"].confidence > without["left_hand"].confidence


def test_configured_height_scales_skeleton_proportions():
    short = PoseEstimator(AppConfig(height_m=1.55)).update(_frame())
    tall = PoseEstimator(AppConfig(height_m=1.95)).update(_frame())
    a = {joint.name: joint for joint in short.skeleton}
    b = {joint.name: joint for joint in tall.skeleton}
    short_width = abs(a["left_shoulder"].position.x - a["right_shoulder"].position.x)
    tall_width = abs(b["left_shoulder"].position.x - b["right_shoulder"].position.x)
    assert tall_width > short_width


@pytest.mark.parametrize("mode", ["safe", "extended"])
def test_all_osc_modes_send_only_hip_and_both_feet(mode):
    pose = PoseEstimator(AppConfig()).update(_frame())
    messages = build_tracker_messages(pose, mode=mode)
    sent_ids = {int(address.split("/")[3]) for address, _ in messages}
    assert sent_ids == {1, 3, 4}
    assert len(messages) == 6


def test_extended_mode_falls_back_to_safe_for_old_pose_models():
    pose = PoseEstimator(AppConfig()).update(_frame())
    legacy = replace(pose, tracker_poses=())
    assert len(build_tracker_messages(legacy, mode="extended")) == 6

def test_unused_non_finite_virtual_tracker_does_not_affect_hip_feet_output():
    pose = PoseEstimator(AppConfig()).update(_frame())
    bad_tracker = TrackerPose(5, Vec3(float("nan"), 0.0, 0.0), pose.tracker_poses[4].rotation)
    corrupted = replace(
        pose,
        tracker_poses=tuple(bad_tracker if item.tracker_id == 5 else item for item in pose.tracker_poses),
    )
    messages = build_tracker_messages(corrupted, mode="extended")
    sent_ids = {int(address.split("/")[3]) for address, _ in messages}
    assert sent_ids == {1, 3, 4}
    assert len(messages) == 6

def _distance(a, b):
    return math.sqrt((a.x-b.x)**2 + (a.y-b.y)**2 + (a.z-b.z)**2)


def test_limb_ik_preserves_calibrated_arm_and_leg_lengths_when_reachable():
    config = AppConfig()
    pose = PoseEstimator(config).update(_frame())
    joints = {joint.name: joint.position for joint in pose.skeleton}
    height = config.height_m
    assert _distance(joints["left_shoulder"], joints["left_elbow"]) == pytest.approx(
        height * config.body.upper_arm_ratio, abs=1e-5
    )
    assert _distance(joints["left_elbow"], joints["left_hand"]) == pytest.approx(
        height * config.body.forearm_ratio, abs=1e-5
    )
    assert _distance(joints["left_hip"], joints["left_knee"]) == pytest.approx(
        height * config.body.thigh_ratio, abs=1e-5
    )
    assert _distance(joints["left_knee"], joints["left_ankle"]) == pytest.approx(
        height * config.body.shin_ratio, abs=1e-5
    )


def test_un_calibrated_lying_keeps_torso_connected_and_support_plane_stable():
    estimator = PoseEstimator(AppConfig())
    frame = TrackingFrame(
        timestamp=1.0,
        hmd=Transform(Vec3(0.0, 0.60, 0.0), Euler3(90.0, 0.0, 0.0)),
        left_controller=Transform(Vec3(-0.25, 0.70, 0.45)),
        right_controller=Transform(Vec3(0.25, 0.70, 0.45)),
        connected=True,
        source="simulator",
    )

    first_pose = estimator.update(frame)
    first = {joint.name: joint.position for joint in first_pose.skeleton}

    assert first_pose.posture == "lying_back"
    assert abs(first["head"].y - first["chest"].y) <= 0.12
    assert abs(first["left_shoulder"].y - first["head"].y) <= 0.12
    assert _distance(first["left_shoulder"], first["left_elbow"]) == pytest.approx(
        estimator.config.height_m * estimator.config.body.upper_arm_ratio, abs=1e-5
    )
    assert _distance(first["left_elbow"], first["left_hand"]) == pytest.approx(
        estimator.config.height_m * estimator.config.body.forearm_ratio, abs=1e-5
    )

    # Raising the headset slightly while staying in the same lying pose must
    # not drag the inferred torso/support plane upward with it.
    moved_frame = replace(
        frame,
        timestamp=1.02,
        hmd=replace(frame.hmd, position=Vec3(0.0, 0.72, 0.0)),
    )
    second_pose = estimator.update(moved_frame)
    second = {joint.name: joint.position for joint in second_pose.skeleton}
    assert second["chest"].y == pytest.approx(first["chest"].y, abs=1e-6)

def test_lying_pose_tracks_hip_and_feet_without_inventing_knees():
    config = AppConfig()
    frame = TrackingFrame(
        timestamp=1.0,
        hmd=Transform(Vec3(0.0, 0.60, 0.0), Euler3(90.0, 0.0, 0.0)),
        left_controller=Transform(Vec3(-0.25, 0.70, 0.45)),
        right_controller=Transform(Vec3(0.25, 0.70, 0.45)),
        connected=True,
        source="simulator",
    )
    pose = PoseEstimator(config).update(frame)
    joints = {joint.name: joint.position for joint in pose.skeleton}
    fabricated_leg_joints = {
        "left_hip", "right_hip", "left_knee", "right_knee",
        "left_ankle", "right_ankle", "left_toe", "right_toe",
    }

    assert fabricated_leg_joints.isdisjoint(joints)
    assert {"left_foot", "right_foot"}.issubset(joints)
    assert {tracker.tracker_id for tracker in pose.tracker_poses} == {1, 3, 4}
    assert pose.left_foot.position != pose.hip.position
    assert pose.right_foot.position != pose.hip.position


def test_entering_lying_resets_old_upright_position_smoothing():
    config = AppConfig()
    estimator = PoseEstimator(config)
    upright = _frame()
    upright_pose = estimator.update(upright)
    lying = TrackingFrame(
        timestamp=1.02,
        hmd=Transform(Vec3(1.0, 0.60, 2.0), Euler3(90.0, 0.0, 0.0)),
        left_controller=Transform(Vec3(0.75, 0.70, 2.45)),
        right_controller=Transform(Vec3(1.25, 0.70, 2.45)),
        connected=True,
        source="simulator",
    )
    pose = estimator.update(lying)
    expected_support = max(
        0.0, lying.hmd.position.y - config.height_m * 0.085
    )
    joints = {joint.name: joint.position for joint in pose.skeleton}
    expected_hip_x = lying.hmd.position.x
    expected_hip_z = lying.hmd.position.z + config.height_m * config.body.hip_from_head_ratio
    assert pose.posture == "lying_back"
    assert joints["pelvis"].x == pytest.approx(expected_hip_x, abs=1e-6)
    assert joints["pelvis"].z == pytest.approx(expected_hip_z, abs=1e-6)
    target_hip_y = expected_support + 0.14
    assert target_hip_y < joints["pelvis"].y < upright_pose.hip.position.y

    # In a lying pose, the already-filtered HMD/controller anchors must not
    # receive a second layer of independent smoothing that makes the rig lag.
    moved = replace(
        lying,
        timestamp=1.04,
        hmd=replace(lying.hmd, position=Vec3(1.20, 0.60, 2.0)),
        left_controller=replace(lying.left_controller, position=Vec3(0.95, 0.70, 2.45)),
        right_controller=replace(lying.right_controller, position=Vec3(1.45, 0.70, 2.45)),
    )
    moved_pose = estimator.update(moved)
    moved_joints = {joint.name: joint.position for joint in moved_pose.skeleton}
    assert 1.0 < moved_joints["pelvis"].x < 1.20



def test_lying_preview_projection_preserves_full_lateral_body_width():
    from bodyflow.ui.widgets import BodyPreviewWidget

    forward = (0.0, 1.0)
    right = (1.0, 0.0)
    center = BodyPreviewWidget._project_skeleton_point(
        Vec3(0.0, 0.0, 0.0), forward, right, True
    )
    lateral = BodyPreviewWidget._project_skeleton_point(
        Vec3(0.20, 0.0, 0.0), forward, right, True
    )
    assert lateral[0] == pytest.approx(center[0], abs=1e-6)
    assert abs(lateral[1] - center[1]) == pytest.approx(0.20, abs=1e-6)


@pytest.mark.parametrize("mode", ["safe", "extended"])
def test_lying_osc_keeps_hip_and_feet_targets_live(mode):
    frame = TrackingFrame(
        timestamp=1.0,
        hmd=Transform(Vec3(0.0, 0.60, 0.0), Euler3(90.0, 0.0, 0.0)),
        left_controller=Transform(Vec3(-0.25, 0.70, 0.45)),
        right_controller=Transform(Vec3(0.25, 0.70, 0.45)),
        connected=True,
        source="simulator",
    )
    pose = PoseEstimator(AppConfig()).update(frame)

    messages = build_tracker_messages(pose, mode=mode)
    assert {tracker.tracker_id for tracker in pose.tracker_poses} == {1, 3, 4}
    assert len(messages) == 6
    assert {address.split("/")[3] for address, _ in messages} == {"1", "3", "4"}
