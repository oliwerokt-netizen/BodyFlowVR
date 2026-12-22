import math
from dataclasses import replace

import pytest

from bodyflow.estimator import PoseEstimator, classify_posture
from bodyflow.models import AppConfig, BedConfig, Euler3, TrackingFrame, Transform, Vec3


def frame(
    *,
    x=0.0,
    y=1.65,
    z=0.0,
    pitch=0.0,
    yaw=0.0,
    roll=0.0,
    controller_yaw=None,
    timestamp=1.0,
    valid=True,
):
    return TrackingFrame(
        timestamp=timestamp,
        hmd=Transform(
            position=Vec3(x, y, z),
            rotation=Euler3(pitch, yaw, roll),
            valid=valid,
        ),
        left_controller=(
            Transform(Vec3(-0.25, 1.0, 0.3), Euler3(0.0, controller_yaw, 0.0), True)
            if controller_yaw is not None else None
        ),
        right_controller=(
            Transform(Vec3(0.25, 1.0, 0.3), Euler3(0.0, controller_yaw, 0.0), True)
            if controller_yaw is not None else None
        ),
        connected=True,
        source="test",
    )


@pytest.fixture
def bed_config():
    return AppConfig(
        bed=BedConfig(
            width_m=1.5,
            length_m=2.0,
            center_x_m=0.0,
            center_z_m=0.0,
            heading_deg=0.0,
            height_m=0.45,
            calibrated=True,
        )
    )


def test_raised_bed_lying_hmd_is_not_misclassified_as_sitting(bed_config):
    lying = frame(y=0.60, pitch=90.0)

    posture, confidence, bed_supported, diagnostic = classify_posture(
        lying, bed_config, standing_hmd_height_m=1.65
    )

    assert posture == "lying_back"
    assert confidence >= 0.5
    assert bed_supported is True
    assert "bed" in diagnostic.lower()


def test_upright_sitting_outside_bed_is_not_bed_supported(bed_config):
    sitting = frame(x=3.0, y=0.95, pitch=0.0)

    posture, _, bed_supported, _ = classify_posture(
        sitting, bed_config, standing_hmd_height_m=1.65
    )

    assert posture == "sitting"
    assert bed_supported is False


def test_intermediate_lower_height_is_classified_as_crouching(bed_config):
    posture, _, bed_supported, _ = classify_posture(
        frame(x=3.0, y=1.10), bed_config, standing_hmd_height_m=1.65
    )

    assert posture == "crouching"
    assert bed_supported is False


def test_hmd_below_sitting_height_selects_laydown_even_when_head_is_upright(bed_config):
    posture, confidence, bed_supported, diagnostic = classify_posture(
        frame(x=3.0, y=0.75, pitch=0.0), bed_config, standing_hmd_height_m=1.65
    )

    assert posture == "lying_back"
    assert confidence >= 0.5
    assert bed_supported is False
    assert "below the sitting" in diagnostic.lower()


def test_laydown_requires_a_sustained_low_hmd_position(bed_config):
    estimator = PoseEstimator(bed_config)
    standing = estimator.update(frame(x=3.0, y=1.65, timestamp=1.0))
    first_low = estimator.update(frame(x=3.0, y=0.75, timestamp=1.03))
    still_low = estimator.update(frame(x=3.0, y=0.75, timestamp=1.20))
    confirmed_low = estimator.update(frame(x=3.0, y=0.75, timestamp=1.50))

    assert standing.posture == "standing"
    assert first_low.posture == "standing"
    assert still_low.posture == "standing"
    assert confirmed_low.posture == "lying_back"


def test_tracking_started_already_below_sitting_still_waits_before_laydown(bed_config):
    estimator = PoseEstimator(bed_config)
    first_low = estimator.update(frame(x=3.0, y=0.75, timestamp=2.00))
    still_low = estimator.update(frame(x=3.0, y=0.75, timestamp=2.20))
    confirmed_low = estimator.update(frame(x=3.0, y=0.75, timestamp=2.50))

    assert first_low.posture == "sitting"
    assert still_low.posture == "sitting"
    assert confirmed_low.posture == "lying_back"


def test_clear_upright_reference_is_classified_as_standing(bed_config):
    standing = frame(y=1.65, pitch=0.0)

    posture, confidence, bed_supported, _ = classify_posture(
        standing, bed_config, standing_hmd_height_m=1.65
    )

    assert posture == "standing"
    assert confidence >= 0.5
    assert bed_supported is False


def test_capture_standing_reference_uses_current_hmd_height(bed_config):
    estimator = PoseEstimator(bed_config)
    sample = frame(y=1.72)

    estimator.capture_standing_reference(sample)

    assert estimator.standing_hmd_height_m == pytest.approx(1.72)


def test_yaw_wraparound_does_not_create_a_full_body_roll(bed_config):
    estimator = PoseEstimator(bed_config)
    estimator.capture_neutral_heading(frame(x=3.0, y=0.60, pitch=90.0, yaw=179.0))

    result = estimator.update(
        replace(frame(x=3.0, y=0.60, pitch=90.0, yaw=-179.0), source="simulator")
    )

    assert abs(result.side_roll_deg) < 5.0
    assert result.posture == "lying_back"


def test_head_turn_to_right_maps_to_positive_side_roll(bed_config):
    estimator = PoseEstimator(bed_config)
    estimator.capture_neutral_heading(frame(x=3.0, y=0.60, pitch=90.0, yaw=0.0))

    result = estimator.update(
        replace(frame(x=3.0, y=0.60, pitch=90.0, yaw=75.0), source="simulator")
    )

    assert result.side_roll_deg > 0.0
    assert result.posture == "lying_back"  # one smoothed sample does not snap sides


def test_side_roll_deadzone_holds_neutral_heading(bed_config):
    estimator = PoseEstimator(bed_config)
    estimator.capture_neutral_heading(frame(x=3.0, y=0.60, pitch=90.0, yaw=0.0))

    result = estimator.update(frame(x=3.0, y=0.60, pitch=90.0, yaw=10.0))

    assert result.side_roll_deg == pytest.approx(0.0)


def test_disabling_side_roll_prevents_yaw_driven_body_rotation(bed_config):
    config = AppConfig(
        bed=bed_config.bed,
        side_roll_enabled=False,
    )
    estimator = PoseEstimator(config)
    estimator.capture_neutral_heading(frame(x=3.0, y=0.60, pitch=90.0, yaw=0.0))

    result = estimator.update(
        replace(frame(x=3.0, y=0.60, pitch=90.0, yaw=85.0), source="simulator")
    )

    assert result.side_roll_deg == pytest.approx(0.0)
    assert result.posture == "lying_back"


def test_side_roll_is_bounded_and_smoothed(bed_config):
    estimator = PoseEstimator(bed_config)
    estimator.capture_neutral_heading(frame(x=3.0, y=0.60, pitch=90.0, yaw=0.0))

    first = estimator.update(frame(x=3.0, y=0.60, pitch=90.0, yaw=150.0))
    second = estimator.update(frame(x=3.0, y=0.60, pitch=90.0, yaw=150.0, timestamp=2.0))

    assert 0.0 < first.side_roll_deg < 90.0
    assert first.side_roll_deg < second.side_roll_deg <= 90.0


def test_lying_body_heading_stays_at_neutral_heading_not_head_yaw(bed_config):
    estimator = PoseEstimator(bed_config)
    estimator.capture_neutral_heading(frame(x=3.0, y=0.60, pitch=90.0, yaw=30.0))

    result = estimator.update(frame(x=3.0, y=0.60, pitch=90.0, yaw=70.0))

    assert result.hip.rotation.y == pytest.approx(30.0)


def test_standing_to_lying_transition_smooths_hip_position(bed_config):
    estimator = PoseEstimator(bed_config)
    # Simulator frames are explicit test selections, so they bypass the live
    # low-height dwell and isolate the hip-position easing behavior.
    standing = estimator.update(replace(frame(y=1.65, timestamp=1.0), source="simulator"))
    first_lying = estimator.update(
        replace(frame(y=0.60, pitch=90.0, timestamp=1.03), source="simulator")
    )
    mid_lying = estimator.update(
        replace(frame(y=0.60, pitch=90.0, timestamp=1.18), source="simulator")
    )
    settled_lying = estimator.update(
        replace(frame(y=0.60, pitch=90.0, timestamp=1.50), source="simulator")
    )

    assert first_lying.posture == mid_lying.posture == settled_lying.posture == "lying_back"
    assert standing.hip.position.y > first_lying.hip.position.y
    assert first_lying.hip.position.y > mid_lying.hip.position.y
    assert mid_lying.hip.position.y > settled_lying.hip.position.y
    assert settled_lying.hip.position.y > bed_config.bed.height_m


def test_every_posture_emits_finite_tracker_coordinates(bed_config):
    estimator = PoseEstimator(bed_config)
    samples = [
        frame(y=1.65, timestamp=1.0),
        frame(y=1.2, timestamp=2.0),
        frame(y=0.95, timestamp=3.0),
        frame(y=0.60, pitch=90.0, timestamp=4.0),
        frame(y=0.60, pitch=-90.0, timestamp=5.0),
    ]

    for sample in samples:
        result = estimator.update(sample)
        for tracker in (result.hip, result.left_foot, result.right_foot):
            for value in (
                tracker.position.x,
                tracker.position.y,
                tracker.position.z,
                tracker.rotation.x,
                tracker.rotation.y,
                tracker.rotation.z,
            ):
                assert math.isfinite(value)


@pytest.mark.parametrize(
    "yaw, expected_posture",
    [(80.0, "lying_right"), (-80.0, "lying_left")],
)
def test_held_head_turn_gradually_reaches_requested_side(yaw, expected_posture, bed_config):
    estimator = PoseEstimator(bed_config)
    estimator.capture_neutral_heading(frame(y=0.60, pitch=90.0, yaw=0.0))

    result = None
    for sample_index in range(1, 16):
        result = estimator.update(
            frame(x=3.0, y=0.60, pitch=90.0, yaw=yaw, timestamp=float(sample_index))
        )

    assert result is not None
    assert result.posture == expected_posture


def test_raised_bed_tracker_feet_use_mattress_support_height(bed_config):
    estimator = PoseEstimator(bed_config)
    result = estimator.update(frame(y=0.60, pitch=90.0))

    assert result.bed_supported is True
    assert result.hip.position.y > bed_config.bed.height_m
    assert result.left_foot.position.y == pytest.approx(bed_config.bed.height_m + 0.07)
    assert result.right_foot.position.y == pytest.approx(bed_config.bed.height_m + 0.07)
    assert {tracker.tracker_id for tracker in result.tracker_poses} == {1, 3, 4}


def test_lying_feet_follow_configured_reach_but_stay_within_leg_length(bed_config):
    short_config = replace(bed_config, body=replace(bed_config.body, leg_length_ratio=0.35))
    long_config = replace(bed_config, body=replace(bed_config.body, leg_length_ratio=0.65))
    short_pose = PoseEstimator(short_config).update(frame(y=0.60, pitch=90.0))
    long_pose = PoseEstimator(long_config).update(frame(y=0.60, pitch=90.0))

    short_reach = math.dist(
        (short_pose.hip.position.x, short_pose.hip.position.y, short_pose.hip.position.z),
        (short_pose.left_foot.position.x, short_pose.left_foot.position.y, short_pose.left_foot.position.z),
    )
    long_reach = math.dist(
        (long_pose.hip.position.x, long_pose.hip.position.y, long_pose.hip.position.z),
        (long_pose.left_foot.position.x, long_pose.left_foot.position.y, long_pose.left_foot.position.z),
    )
    maximum_reach = bed_config.height_m * (
        bed_config.body.thigh_ratio + bed_config.body.shin_ratio
    )

    assert long_reach > short_reach
    assert long_reach <= maximum_reach
    assert {tracker.tracker_id for tracker in long_pose.tracker_poses} == {1, 3, 4}


def test_tracked_controllers_refine_upright_body_heading(bed_config):
    estimator = PoseEstimator(bed_config)

    hmd_only = estimator.update(frame(y=1.65, yaw=0.0))
    estimator.reset()
    controller_guided = estimator.update(frame(y=1.65, yaw=0.0, controller_yaw=90.0))

    assert controller_guided.left_foot.position.x > hmd_only.left_foot.position.x
    assert controller_guided.right_foot.position.x > hmd_only.right_foot.position.x


def test_disagreeing_controller_headings_are_ignored(bed_config):
    estimator = PoseEstimator(bed_config)
    sample = frame(y=1.65, yaw=0.0, controller_yaw=90.0)
    sample = replace(
        sample,
        right_controller=replace(
            sample.right_controller,
            rotation=Euler3(0.0, -90.0, 0.0),
        ),
    )

    result = estimator.update(sample)

    assert result.left_foot.position.x == pytest.approx(-0.1388)
    assert result.right_foot.position.x == pytest.approx(0.1388)


def test_bed_head_height_corridor_detects_lying_even_when_looking_slightly_up(bed_config):
    bed = replace(bed_config.bed, head_height_limit_m=0.50)
    config = replace(bed_config, bed=bed)

    posture, confidence, bed_supported, diagnostic = classify_posture(
        frame(y=0.47, pitch=25.0), config, standing_hmd_height_m=1.65
    )

    assert posture == "lying_back"
    assert confidence >= 0.5
    assert bed_supported is True
    assert "height" in diagnostic.lower() or "corridor" in diagnostic.lower()


def test_bed_head_above_configured_height_limit_is_not_lying_on_entry(bed_config):
    bed = replace(bed_config.bed, head_height_limit_m=0.50)
    config = replace(bed_config, bed=bed)

    posture, _, bed_supported, _ = classify_posture(
        frame(y=0.53, pitch=25.0), config, standing_hmd_height_m=1.65
    )

    assert posture != "lying_back"
    assert bed_supported is False

def test_low_head_above_bed_limit_remains_non_laying_until_outside_bed_zone(bed_config):
    bed = replace(bed_config.bed, head_height_limit_m=0.50)
    config = replace(bed_config, bed=bed)

    inside, _, supported_inside, _ = classify_posture(
        frame(x=0.0, y=0.53), config, standing_hmd_height_m=1.65
    )
    outside, _, supported_outside, _ = classify_posture(
        frame(x=3.0, y=0.53), config, standing_hmd_height_m=1.65
    )

    assert inside == "sitting"
    assert supported_inside is False
    assert outside == "lying_back"
    assert supported_outside is False


def test_bed_height_corridor_has_head_movement_release_buffer(bed_config):
    bed = replace(bed_config.bed, head_height_limit_m=0.50)
    config = replace(bed_config, bed=bed)
    estimator = PoseEstimator(config)

    entering = estimator.update(frame(x=0.0, y=0.49, pitch=20.0))
    held = estimator.update(frame(x=0.0, y=0.64, pitch=85.0, timestamp=1.03))
    still_held = estimator.update(frame(x=0.0, y=0.67, pitch=-85.0, timestamp=1.06))
    released = estimator.update(frame(x=0.0, y=0.70, pitch=0.0, timestamp=1.09))

    assert entering.posture == "lying_back"
    assert held.posture == "lying_back"
    assert still_held.posture == "lying_back"
    assert released.bed_supported is False



@pytest.mark.parametrize(
    "pitch,yaw,roll",
    [(0.0, 0.0, 0.0), (35.0, 110.0, 20.0), (-90.0, -160.0, -45.0)],
)
def test_bed_corridor_always_locks_back_pose_independent_of_head_orientation(
    pitch, yaw, roll, bed_config
):
    bed = replace(bed_config.bed, heading_deg=37.0, head_height_limit_m=0.50)
    config = replace(bed_config, bed=bed)
    estimator = PoseEstimator(config)

    result = estimator.update(frame(y=0.47, pitch=pitch, yaw=yaw, roll=roll))

    assert result.posture == "lying_back"
    assert result.bed_supported is True
    assert result.side_roll_deg == pytest.approx(0.0)
    assert result.hip.rotation.y == pytest.approx(37.0)
    assert result.hip.rotation.x == pytest.approx(0.0)
    assert result.hip.rotation.z == pytest.approx(0.0)


def test_bed_lying_pose_uses_torso_proportion_and_hip_feet_only(bed_config):
    estimator = PoseEstimator(bed_config)

    result = estimator.update(frame(y=0.47, pitch=0.0))

    expected_hip_distance = bed_config.height_m * bed_config.body.hip_from_head_ratio
    assert result.hip.position.z == pytest.approx(expected_hip_distance)
    assert result.left_foot.position.y == pytest.approx(bed_config.bed.height_m + 0.07)
    assert result.right_foot.position.y == pytest.approx(bed_config.bed.height_m + 0.07)
    assert result.left_foot.position != result.hip.position
    assert result.right_foot.position != result.hip.position
    assert {tracker.tracker_id for tracker in result.tracker_poses} == {1, 3, 4}


def test_bed_lying_pose_uses_calibrated_heading_instead_of_head_yaw(bed_config):
    bed = replace(bed_config.bed, heading_deg=-42.0)
    estimator = PoseEstimator(replace(bed_config, bed=bed))

    result = estimator.update(frame(y=0.47, pitch=0.0, yaw=130.0))

    assert result.posture == "lying_back"
    assert result.hip.rotation.y == pytest.approx(-42.0)


def test_fast_tracker_motion_gets_a_higher_filter_response_than_slow_motion(bed_config):
    fast = PoseEstimator(bed_config)
    slow = PoseEstimator(bed_config)
    fast.update(frame(x=0.0, y=0.47, timestamp=1.0))
    slow.update(frame(x=0.0, y=0.47, timestamp=1.0))

    fast_result = fast.update(frame(x=0.20, y=0.47, timestamp=1.03))
    slow_result = slow.update(frame(x=0.02, y=0.47, timestamp=1.03))
    fast_fraction = fast_result.hip.position.x / 0.20
    slow_fraction = slow_result.hip.position.x / 0.02

    assert fast_fraction > slow_fraction
    assert fast_fraction > 0.30

def test_leaving_bed_footprint_clears_height_corridor_latch_immediately(bed_config):
    bed = replace(bed_config.bed, head_height_limit_m=0.50)
    config = replace(bed_config, bed=bed)
    estimator = PoseEstimator(config)

    assert estimator.update(frame(x=0.0, y=0.49, pitch=20.0)).bed_supported
    outside = estimator.update(frame(x=2.0, y=0.53, pitch=20.0))
    back_inside = estimator.update(frame(x=0.0, y=0.53, pitch=20.0))

    assert outside.bed_supported is False
    assert back_inside.bed_supported is False


def test_bed_lock_survives_head_translation_beyond_pillow_edge_and_looking_up(bed_config):
    bed = replace(bed_config.bed, head_height_limit_m=0.50)
    estimator = PoseEstimator(replace(bed_config, bed=bed))

    # The calibrated HMD location is at the head edge (local Z = -1.0 m).
    # Normal neck rotation can move it slightly beyond that edge and above
    # the configured entry height, without meaning the user left the bed.
    entered = estimator.update(frame(z=-1.12, y=0.49, pitch=0.0, timestamp=1.0))
    looked_up = estimator.update(
        frame(z=-1.17, y=0.64, pitch=82.0, timestamp=1.03)
    )

    assert entered.bed_supported is True
    assert looked_up.bed_supported is True
    assert looked_up.posture == "lying_back"
    assert looked_up.side_roll_deg == pytest.approx(0.0)


def test_tracker_heading_is_smoothed_instead_of_snapping(bed_config):
    estimator = PoseEstimator(bed_config)
    first = estimator.update(frame(y=1.65, yaw=0.0, timestamp=1.0))
    turned = estimator.update(frame(y=1.65, yaw=90.0, timestamp=1.03))

    assert first.hip.rotation.y == pytest.approx(0.0)
    assert 0.0 < turned.hip.rotation.y < 90.0


def test_small_tracker_jitter_is_filtered_more_than_fast_motion(bed_config):
    quiet = PoseEstimator(bed_config)
    quiet.update(frame(x=0.0, y=0.47, timestamp=1.0))
    quiet.update(frame(x=0.01, y=0.47, timestamp=1.03))
    quiet_jitter = abs(quiet.update(frame(x=-0.01, y=0.47, timestamp=1.06)).hip.position.x)

    moving = PoseEstimator(bed_config)
    moving.update(frame(x=0.0, y=0.47, timestamp=1.0))
    moved = moving.update(frame(x=0.20, y=0.47, timestamp=1.03))
    moving_fraction = moved.hip.position.x / 0.20

    assert quiet_jitter < 0.01
    assert moving_fraction > 0.10


def test_posture_change_requires_a_second_consistent_frame_outside_bed(bed_config):
    estimator = PoseEstimator(bed_config)
    standing = estimator.update(frame(x=3.0, y=1.65, timestamp=1.0))
    one_crouch_frame = estimator.update(frame(x=3.0, y=1.10, timestamp=1.03))
    confirmed_crouch = estimator.update(frame(x=3.0, y=1.10, timestamp=1.06))

    assert standing.posture == "standing"
    assert one_crouch_frame.posture == "standing"
    assert confirmed_crouch.posture == "crouching"


def test_heading_smoothing_uses_shortest_path_across_180_degrees(bed_config):
    estimator = PoseEstimator(bed_config)
    estimator.update(frame(x=3.0, y=1.65, yaw=179.0, timestamp=1.0))
    turned = estimator.update(frame(x=3.0, y=1.65, yaw=-179.0, timestamp=1.03))

    assert abs(abs(turned.hip.rotation.y) - 180.0) < 5.0


def test_previous_side_roll_eases_to_back_when_bed_lock_engages(bed_config):
    estimator = PoseEstimator(bed_config)
    estimator.capture_neutral_heading(
        frame(x=3.0, y=0.60, pitch=90.0, yaw=0.0, timestamp=1.0)
    )
    for index in range(1, 10):
        previous = estimator.update(
            frame(x=3.0, y=0.60, pitch=90.0, yaw=75.0, timestamp=1.0 + index * 0.03)
        )

    locked = estimator.update(
        frame(x=0.0, y=0.47, pitch=85.0, yaw=120.0, timestamp=1.31)
    )

    assert previous.side_roll_deg > 30.0
    assert locked.posture == "lying_back"
    assert locked.bed_supported is True
    assert 0.0 < locked.side_roll_deg < previous.side_roll_deg
