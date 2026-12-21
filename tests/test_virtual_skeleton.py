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


def test_safe_and_extended_modes_select_three_or_eight_tracker_points():
    pose = PoseEstimator(AppConfig()).update(_frame())
    safe = build_tracker_messages(pose, mode="safe")
    extended = build_tracker_messages(pose, mode="extended")
    assert len(safe) == 6
    assert {int(address.split("/")[3]) for address, _ in extended} == set(range(1, 9))
    assert len(extended) == 16


def test_extended_mode_falls_back_to_safe_for_old_pose_models():
    pose = PoseEstimator(AppConfig()).update(_frame())
    legacy = replace(pose, tracker_poses=())
    assert len(build_tracker_messages(legacy, mode="extended")) == 6

def test_extended_mode_skips_only_a_non_finite_virtual_tracker():
    pose = PoseEstimator(AppConfig()).update(_frame())
    bad_tracker = TrackerPose(5, Vec3(float("nan"), 0.0, 0.0), pose.tracker_poses[4].rotation)
    corrupted = replace(
        pose,
        tracker_poses=tuple(bad_tracker if item.tracker_id == 5 else item for item in pose.tracker_poses),
    )
    messages = build_tracker_messages(corrupted, mode="extended")
    sent_ids = {int(address.split("/")[3]) for address, _ in messages}
    assert sent_ids == {1, 2, 3, 4, 6, 7, 8}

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
