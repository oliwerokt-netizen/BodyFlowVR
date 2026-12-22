from dataclasses import FrozenInstanceError

import pytest

from bodyflow.models import (
    AppConfig,
    BedConfig,
    BodyProportions,
    Euler3,
    EstimatedPose,
    TrackerPose,
    TrackingFrame,
    Transform,
    Vec3,
)


def test_default_profile_uses_supplied_height_and_bed_height():
    config = AppConfig()

    assert config.height_m == pytest.approx(1.735)
    assert config.bed.height_m == pytest.approx(0.45)
    assert config.bed.width_m is None
    assert config.bed.length_m is None
    assert config.bed.calibrated is False
    assert config.osc_tracker_mode == "safe"
    assert config.update_hz == 72


def test_default_body_proportions_are_conservative():
    assert BodyProportions() == BodyProportions(
        hip_from_head_ratio=0.44,
        leg_length_ratio=0.50,
        stance_width_ratio=0.16,
    )


def test_value_models_are_immutable():
    vector = Vec3(1.0, 2.0, 3.0)

    with pytest.raises(FrozenInstanceError):
        vector.x = 2.0


def test_app_config_has_independent_default_bed_instances():
    first = AppConfig()
    second = AppConfig()

    assert first.bed == second.bed
    assert first.bed is not second.bed


def test_tracking_frame_and_estimated_pose_models_hold_pose_data():
    hmd = Transform(position=Vec3(0.0, 1.65, 0.0), rotation=Euler3(0, 90, 0))
    frame = TrackingFrame(
        timestamp=123.0,
        hmd=hmd,
        left_controller=None,
        right_controller=None,
        connected=True,
        source="simulator",
    )
    hip = TrackerPose(1, Vec3(0.0, 1.0, 0.0), Euler3(0.0, 0.0, 0.0))
    left = TrackerPose(3, Vec3(-0.1, 0.1, 0.0), Euler3(0.0, 0.0, 0.0))
    right = TrackerPose(4, Vec3(0.1, 0.1, 0.0), Euler3(0.0, 0.0, 0.0))
    estimated = EstimatedPose(
        posture="standing",
        confidence=0.9,
        hip=hip,
        left_foot=left,
        right_foot=right,
        side_roll_deg=0.0,
        bed_supported=False,
        valid=True,
        diagnostic="test frame",
    )

    assert frame.hmd.position.y == pytest.approx(1.65)
    assert estimated.hip.tracker_id == 1
    assert estimated.left_foot.tracker_id == 3
    assert estimated.right_foot.tracker_id == 4
    assert estimated.skeleton == ()
    assert estimated.tracker_poses == ()


def test_bed_config_has_default_head_height_limit_above_floor():
    assert AppConfig().bed.head_height_limit_m == pytest.approx(0.60)
