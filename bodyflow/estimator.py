"""Conservative headset-only body pose estimation with bed-aware support."""

from __future__ import annotations

import math

from .geometry import point_in_bed, wrap_degrees
from .kinematics import _add as _vec_add, _scale as _vec_scale, solve_two_bone_ik
from .models import (
    AppConfig,
    EstimatedPose,
    Euler3,
    TrackerPose,
    SkeletonJoint,
    TrackingFrame,
    Transform,
    Vec3,
)


# The calibrated HMD point is placed at the pillow/head edge. A small spatial
# grace area prevents normal neck motion from crossing that exact rectangle edge.
BED_FOOTPRINT_GRACE_M = 0.20
# Looking upward moves the headset away from its neck pivot. Once bed mode has
# engaged, allow that motion without immediately dropping into the pitch classifier.
BED_HEIGHT_RELEASE_MARGIN_M = 0.18
# Estimated vertical clearance between the HMD origin and the lying body's support plane.
# It is height-scaled and captured once per lying episode to avoid torso drift.
LYING_HEAD_CLEARANCE_RATIO = 0.085
# The hip anchor eases vertically between upright and avatar-driven lying poses.
LYING_TRANSITION_SECONDS = 0.40
# A low HMD must remain below the sitting boundary before GoGo Loco laydown
# is selected. This prevents a quick crouch/head dip from firing the pose.
LYING_ENTRY_DELAY_SECONDS = 0.42
# Height bands are ratios of the captured standing HMD height.
STANDING_HEIGHT_RATIO = 0.78
CROUCHING_HEIGHT_RATIO = 0.64
SITTING_HEIGHT_RATIO = 0.50


def _low_pass_alpha(cutoff_hz: float, dt: float) -> float:
    """Return the exponential low-pass blend factor for a cutoff and sample interval."""
    tau = 1.0 / (2.0 * math.pi * max(1e-4, cutoff_hz))
    return 1.0 / (1.0 + tau / max(1e-4, dt))


class _OneEuroFilter:
    """Small timestamp-aware 1€ filter for real-time tracker signals."""

    def __init__(
        self,
        *,
        min_cutoff_hz: float,
        beta: float,
        derivative_cutoff_hz: float = 1.0,
        fallback_dt: float = 1.0 / 30.0,
    ) -> None:
        self.min_cutoff_hz = max(1e-3, float(min_cutoff_hz))
        self.beta = max(0.0, float(beta))
        self.derivative_cutoff_hz = max(1e-3, float(derivative_cutoff_hz))
        self.fallback_dt = max(1e-4, float(fallback_dt))
        self.value: float | None = None
        self.derivative = 0.0
        self.timestamp: float | None = None

    def reset(self) -> None:
        self.value = None
        self.derivative = 0.0
        self.timestamp = None

    def filter(self, sample: float, timestamp: float) -> float:
        """Filter one finite sample while adapting cutoff to its filtered speed."""
        if not math.isfinite(sample):
            raise ValueError("filter sample must be finite")
        if self.value is None:
            self.value = sample
            self.timestamp = timestamp if math.isfinite(timestamp) else None
            return sample

        dt = self.fallback_dt
        if (
            math.isfinite(timestamp)
            and self.timestamp is not None
            and timestamp > self.timestamp
            and timestamp - self.timestamp <= 1.0
        ):
            dt = timestamp - self.timestamp

        raw_derivative = (sample - self.value) / dt
        derivative_alpha = _low_pass_alpha(self.derivative_cutoff_hz, dt)
        self.derivative += derivative_alpha * (raw_derivative - self.derivative)
        cutoff_hz = self.min_cutoff_hz + self.beta * abs(self.derivative)
        value_alpha = _low_pass_alpha(cutoff_hz, dt)
        self.value += value_alpha * (sample - self.value)

        if math.isfinite(timestamp):
            if self.timestamp is None or timestamp > self.timestamp:
                self.timestamp = timestamp
        elif self.timestamp is not None:
            self.timestamp += dt
        return self.value


def _filter_angle(filter_: _OneEuroFilter, angle_deg: float, timestamp: float) -> float:
    """Filter an angle along its shortest wrapped path (including ±180°)."""
    if filter_.value is None:
        unwrapped = angle_deg
    else:
        previous_wrapped = wrap_degrees(filter_.value)
        unwrapped = filter_.value + wrap_degrees(angle_deg - previous_wrapped)
    return wrap_degrees(filter_.filter(unwrapped, timestamp))


def classify_posture(
    frame: TrackingFrame,
    config: AppConfig,
    standing_hmd_height_m: float,
    bed_lie_latched: bool = False,
) -> tuple[str, float, bool, str]:
    """Classify posture from HMD height/orientation and calibrated bed support.

    This is a heuristic, not measured full-body tracking. The raised mattress
    is treated as a local support plane only when the bed rectangle is calibrated.
    """
    if not frame.connected or not frame.hmd.valid:
        return "invalid", 0.0, False, "Headset tracking is disconnected or invalid."

    position = frame.hmd.position
    rotation = frame.hmd.rotation
    if not all(math.isfinite(value) for value in (
        position.x, position.y, position.z,
        rotation.x, rotation.y, rotation.z,
    )):
        return "invalid", 0.0, False, "Headset pose contains non-finite values."

    reference_height = standing_hmd_height_m
    if not math.isfinite(reference_height) or reference_height <= 0.0:
        reference_height = max(1.0, config.height_m * 0.95)

    pitch = wrap_degrees(rotation.x)
    roll = wrap_degrees(rotation.z)
    lying_orientation = abs(pitch) >= 55.0 or abs(roll) >= 55.0

    # The user controls the maximum HMD height above the SteamVR floor.
    # On initial entry, the user-configured limit is the maximum HMD height.
    # While latched, the extra vertical allowance absorbs ordinary head pivot.
    upper_corridor = config.bed.head_height_limit_m + (
        BED_HEIGHT_RELEASE_MARGIN_M if bed_lie_latched else 0.0
    )
    bed_candidate = point_in_bed(
        position.x, position.z, config.bed, margin_m=BED_FOOTPRINT_GRACE_M
    )
    bed_supported = bed_candidate and 0.04 <= position.y <= upper_corridor
    floor_supported = 0.04 <= position.y <= 0.82 and lying_orientation

    if bed_supported:
        # The calibrated bed corridor is an explicit user intent signal. The
        # virtual body stays supine regardless of where the user looks.
        height_note = (
            "within the configured entry height"
            if position.y <= config.bed.head_height_limit_m
            else "within the latched head-movement height buffer"
        )
        diagnostic = (
            f"Bed height corridor back-lock active: headset is inside the expanded bed movement zone and "
            f"{height_note}; head orientation is ignored."
        )
        return "lying_back", 0.96, True, diagnostic

    # If the user is still inside the calibrated bed footprint but above the
    # configured head-height limit, do not infer a floor-lying pose just from
    # the low absolute headset height. The bed calibration is the stronger
    # reference in this area.
    above_bed_entry_limit = bed_candidate and position.y > upper_corridor

    if floor_supported:
        posture = "prone" if pitch <= -55.0 else "lying_back"
        return posture, 0.88, False, "Lying estimate supported by floor-level headset height."

    height_ratio = position.y / reference_height
    upright = abs(pitch) < 35.0 and abs(roll) < 35.0
    if upright and height_ratio >= STANDING_HEIGHT_RATIO:
        return "standing", 0.90, False, "Upright headset near standing reference height."
    if height_ratio >= CROUCHING_HEIGHT_RATIO:
        return "crouching", 0.76, False, "Headset is in the GoGo Loco crouch height band."
    if height_ratio >= SITTING_HEIGHT_RATIO or above_bed_entry_limit:
        return "sitting", 0.80, False, "Headset is in the GoGo Loco sitting height band or above the calibrated bed entry limit."
    return (
        "lying_back",
        0.84,
        False,
        "Headset is below the sitting height band; GoGo Loco laydown will take over after a short hold.",
    )


class PoseEstimator:
    """Stateful posture estimator with filtered positions and body orientation."""

    def __init__(self, config: AppConfig):
        self.config = config
        self.standing_hmd_height_m = config.height_m * 0.95
        self._neutral_heading_deg: float | None = None
        self._position_filters: dict[int, tuple[_OneEuroFilter, _OneEuroFilter, _OneEuroFilter]] = {}
        self._heading_filter = self._make_angle_filter()
        self._side_roll_filter = self._make_angle_filter()
        self._side_roll_deg = 0.0
        self._stable_posture: str | None = None
        self._candidate_posture: str | None = None
        self._candidate_posture_frames = 0
        self._candidate_posture_since: float | None = None
        self._bed_lie_latched = False
        self._lying_support_y_m: float | None = None
        self._last_output_lying: bool | None = None
        self._last_hip_position: Vec3 | None = None
        self._last_update_timestamp: float | None = None
        self._hip_transition_start_y: float | None = None
        self._hip_transition_started_at: float | None = None

    def reset(self) -> None:
        """Clear captured references and smoothing state."""
        self.standing_hmd_height_m = self.config.height_m * 0.95
        self._neutral_heading_deg = None
        self._position_filters.clear()
        self._heading_filter = self._make_angle_filter()
        self._side_roll_filter = self._make_angle_filter()
        self._side_roll_deg = 0.0
        self._stable_posture = None
        self._candidate_posture = None
        self._candidate_posture_frames = 0
        self._candidate_posture_since: float | None = None
        self._bed_lie_latched = False
        self._lying_support_y_m = None
        self._last_output_lying = None
        self._last_hip_position = None
        self._last_update_timestamp = None
        self._hip_transition_start_y = None
        self._hip_transition_started_at = None

    def capture_standing_reference(self, frame: TrackingFrame) -> None:
        """Capture the current valid HMD height as the user's standing reference."""
        if frame.connected and frame.hmd.valid and frame.hmd.position.y > 0.5:
            self.standing_hmd_height_m = frame.hmd.position.y

    def capture_neutral_heading(self, frame: TrackingFrame) -> None:
        """Capture the current HMD yaw as the neutral lying/body heading."""
        if frame.connected and frame.hmd.valid:
            self._neutral_heading_deg = _estimate_body_heading(frame)
            self._side_roll_filter = self._make_angle_filter()
            self._side_roll_filter.filter(0.0, frame.timestamp)
            self._side_roll_deg = 0.0

    def update(self, frame: TrackingFrame) -> EstimatedPose:
        """Estimate hip/feet from a frame; invalid samples never reuse old poses."""
        posture, confidence, bed_supported, diagnostic = classify_posture(
            frame, self.config, self.standing_hmd_height_m, self._bed_lie_latched
        )
        # The height release margin applies only while inside the expanded bed
        # head-movement envelope; leaving that envelope clears support immediately.
        self._bed_lie_latched = bed_supported
        if posture == "invalid":
            self._position_filters.clear()
            self._heading_filter = self._make_angle_filter()
            self._side_roll_filter = self._make_angle_filter()
            self._side_roll_deg = 0.0
            self._stable_posture = None
            self._candidate_posture = None
            self._candidate_posture_frames = 0
            self._candidate_posture_since = None
            self._lying_support_y_m = None
            self._last_output_lying = None
            self._last_hip_position = None
            self._last_update_timestamp = None
            self._hip_transition_start_y = None
            self._hip_transition_started_at = None
            return self._invalid_pose(diagnostic)

        hmd = frame.hmd
        is_lying = posture in {"lying_back", "prone"}
        if self._neutral_heading_deg is None:
            if self.config.bed.calibrated:
                self._neutral_heading_deg = wrap_degrees(self.config.bed.heading_deg)
            else:
                self._neutral_heading_deg = _estimate_body_heading(frame)

        if bed_supported:
            # Head movement is not evidence of torso roll while bed lock is active.
            target_roll = 0.0
        elif is_lying and self.config.side_roll_enabled:
            yaw_delta = wrap_degrees(hmd.rotation.y - self._neutral_heading_deg)
            deadzone = self.config.side_roll_deadzone_deg
            if abs(yaw_delta) <= deadzone:
                target_roll = 0.0
            else:
                magnitude = (abs(yaw_delta) - deadzone) * self.config.side_roll_sensitivity
                target_roll = math.copysign(min(90.0, magnitude), yaw_delta)
        else:
            target_roll = 0.0

        self._side_roll_deg = max(
            -90.0,
            min(90.0, _filter_angle(self._side_roll_filter, target_roll, frame.timestamp)),
        )
        if bed_supported:
            posture = "lying_back"
        elif is_lying:
            if self._side_roll_deg >= 35.0:
                posture = "lying_right"
            elif self._side_roll_deg <= -35.0:
                posture = "lying_left"
            elif posture != "prone":
                posture = "lying_back"

        heading_target = (
            wrap_degrees(self.config.bed.heading_deg)
            if bed_supported
            else self._neutral_heading_deg
            if is_lying and self._neutral_heading_deg is not None
            else _estimate_body_heading(frame)
        )
        heading = _filter_angle(self._heading_filter, heading_target, frame.timestamp)
        if frame.source == "simulator" and not bed_supported:
            # Simulator scenarios are explicit test selections, not noisy live
            # classifications, so they should update on the very next frame.
            self._stable_posture = posture
            self._candidate_posture = None
            self._candidate_posture_frames = 0
            self._candidate_posture_since = None
        else:
            posture = self._stabilize_posture(posture, bed_supported, frame.timestamp)

        output_is_lying = posture.startswith("lying_") or posture == "prone"
        if self._last_output_lying is not None and output_is_lying != self._last_output_lying:
            # Drop filters from the previous posture so horizontal hip position
            # immediately follows the current HMD-derived body anchor. Only the
            # vertical hip coordinate is eased to avoid a sudden "drop" into laydown.
            self._position_filters.clear()
            self._hip_transition_start_y = (
                self._last_hip_position.y if self._last_hip_position is not None else None
            )
            self._hip_transition_started_at = (
                self._last_update_timestamp
                if self._last_update_timestamp is not None
                else frame.timestamp
            )
        self._last_output_lying = output_is_lying

        if posture.startswith("lying_") or posture == "prone":
            if bed_supported:
                # The calibrated bed plane is authoritative while bed lock is active.
                self._lying_support_y_m = self.config.bed.height_m
            elif self._lying_support_y_m is None:
                # Without a calibrated bed, infer the support plane from the HMD
                # once on entry. Keeping it fixed stops head motion from dragging
                # the entire virtual torso and leg chain through world space.
                clearance = self.config.height_m * LYING_HEAD_CLEARANCE_RATIO
                self._lying_support_y_m = max(0.0, hmd.position.y - clearance)
            support_y_m = self._lying_support_y_m
        else:
            self._lying_support_y_m = None
            support_y_m = 0.0

        raw_hip, raw_left_foot, raw_right_foot = self._raw_tracker_positions(
            posture=posture,
            frame=frame,
            heading_deg=heading,
            side_roll_deg=self._side_roll_deg,
            support_y_m=support_y_m,
        )
        filtered_hip = self._smooth_position(1, raw_hip, frame.timestamp)
        hip_y = filtered_hip.y
        if (
            self._hip_transition_start_y is not None
            and self._hip_transition_started_at is not None
        ):
            transition_timestamp = (
                frame.timestamp
                if math.isfinite(frame.timestamp)
                else self._hip_transition_started_at + LYING_TRANSITION_SECONDS
            )
            elapsed = max(0.0, transition_timestamp - self._hip_transition_started_at)
            progress = min(1.0, elapsed / LYING_TRANSITION_SECONDS)
            eased = progress * progress * (3.0 - 2.0 * progress)
            hip_y = self._hip_transition_start_y + (
                raw_hip.y - self._hip_transition_start_y
            ) * eased
            if progress >= 1.0:
                self._hip_transition_start_y = None
                self._hip_transition_started_at = None
        hip = Vec3(filtered_hip.x, hip_y, filtered_hip.z)

        # Keep the user's preferred hip + feet support while lying. Knees and
        # intermediate leg joints remain omitted, so VRChat solves only from
        # the two foot targets and the hip rather than fighting estimated knees.
        left_foot = self._smooth_position(3, raw_left_foot, frame.timestamp)
        right_foot = self._smooth_position(4, raw_right_foot, frame.timestamp)

        self._last_hip_position = hip
        self._last_update_timestamp = (
            frame.timestamp if math.isfinite(frame.timestamp) else None
        )

        # Keep the inferred roll for the preview, but do not send it as a hip
        # rotation while lying: the avatar animation supplies the final pose.
        side_roll = self._side_roll_deg
        skeleton, tracker_poses = self._build_skeleton(
            frame, posture, hip, left_foot, right_foot, heading, side_roll, support_y_m
        )
        hip_tracker = tracker_poses[0]
        return EstimatedPose(
            posture=posture,
            confidence=max(0.0, min(1.0, confidence)),
            hip=hip_tracker,
            left_foot=TrackerPose(3, left_foot, hip_tracker.rotation),
            right_foot=TrackerPose(4, right_foot, hip_tracker.rotation),
            side_roll_deg=side_roll,
            bed_supported=bed_supported,
            valid=True,
            diagnostic=diagnostic,
            skeleton=skeleton,
            tracker_poses=tracker_poses,
        )


    def _build_skeleton(
        self,
        frame: TrackingFrame,
        posture: str,
        hip: Vec3,
        left_foot: Vec3,
        right_foot: Vec3,
        heading_deg: float,
        side_roll_deg: float,
        support_y_m: float,
    ) -> tuple[tuple[SkeletonJoint, ...], tuple[TrackerPose, ...]]:
        """Build a height-scaled virtual rig; no hidden joint is treated as measured."""
        height = self.config.height_m
        angle = math.radians(heading_deg)
        forward = Vec3(math.sin(angle), 0.0, math.cos(angle))
        right = Vec3(math.cos(angle), 0.0, -math.sin(angle))
        rotation = Euler3(0.0, heading_deg, side_roll_deg)
        head = frame.hmd.position
        lying = posture.startswith("lying_") or posture == "prone"

        if lying:
            support_y = support_y_m
            neck = _vec_add(head, _vec_scale(forward, height * 0.055))
            shoulder_center = Vec3(
                head.x + forward.x * height * 0.13,
                support_y + 0.17,
                head.z + forward.z * height * 0.13,
            )
            chest = Vec3(
                head.x + forward.x * height * 0.17,
                support_y + 0.16,
                head.z + forward.z * height * 0.17,
            )
        else:
            neck = Vec3(head.x, head.y - height * 0.055, head.z)
            chest = Vec3((neck.x + hip.x) * 0.5, (neck.y + hip.y) * 0.5, (neck.z + hip.z) * 0.5)
            shoulder_center = Vec3(chest.x, chest.y + height * 0.035, chest.z)

        half_shoulder = height * self.config.body.shoulder_width_ratio * 0.5
        left_shoulder = _vec_add(shoulder_center, _vec_scale(right, -half_shoulder))
        right_shoulder = _vec_add(shoulder_center, _vec_scale(right, half_shoulder))
        if not lying:
            half_hip = height * self.config.body.stance_width_ratio * 0.25
            left_hip = _vec_add(hip, _vec_scale(right, -half_hip))
            right_hip = _vec_add(hip, _vec_scale(right, half_hip))
            left_ankle = Vec3(left_foot.x, left_foot.y + 0.045, left_foot.z)
            right_ankle = Vec3(right_foot.x, right_foot.y + 0.045, right_foot.z)
            foot_length = height * self.config.body.foot_length_ratio
            left_toe = _vec_add(left_foot, _vec_scale(forward, foot_length))
            right_toe = _vec_add(right_foot, _vec_scale(forward, foot_length))
            thigh = height * self.config.body.thigh_ratio
            shin = height * self.config.body.shin_ratio
            left_knee, _ = solve_two_bone_ik(left_hip, left_ankle, thigh, shin, forward)
            right_knee, _ = solve_two_bone_ik(right_hip, right_ankle, thigh, shin, forward)

        def controller_valid(value: Transform | None) -> bool:
            if value is None or not value.valid:
                return False
            coordinates = (value.position.x, value.position.y, value.position.z,
                           value.rotation.x, value.rotation.y, value.rotation.z)
            return all(math.isfinite(item) for item in coordinates)

        def arm(shoulder: Vec3, controller: Transform | None, sign: float, key: int):
            tracked = controller_valid(controller)
            if tracked and controller is not None:
                target = controller.position
                hand_rotation = controller.rotation
                source = "controller"
            elif lying:
                target = _vec_add(shoulder, _vec_scale(right, sign * height * 0.30))
                hand_rotation = rotation
                source = "estimated"
            else:
                target = _vec_add(
                    shoulder,
                    _vec_add(_vec_scale(right, sign * height * 0.12),
                             Vec3(forward.x * height * 0.06, -height * 0.25, forward.z * height * 0.06)),
                )
                hand_rotation = rotation
                source = "estimated"
            target = self._smooth_position(key, target, frame.timestamp)
            elbow, hand = solve_two_bone_ik(
                shoulder, target,
                height * self.config.body.upper_arm_ratio,
                height * self.config.body.forearm_ratio,
                _vec_add(_vec_scale(right, sign), _vec_scale(forward, 0.25)),
            )
            clipped = math.sqrt((hand.x-target.x)**2+(hand.y-target.y)**2+(hand.z-target.z)**2)
            hand_confidence = (0.90 if clipped < 0.035 else 0.55) if tracked else 0.30
            elbow_confidence = 0.64 if tracked and clipped < 0.035 else 0.40
            return elbow, hand, hand_confidence, elbow_confidence, source, hand_rotation

        left_elbow, left_hand, left_hand_conf, left_elbow_conf, left_source, left_hand_rotation = arm(
            left_shoulder, frame.left_controller, -1.0, 20
        )
        right_elbow, right_hand, right_hand_conf, right_elbow_conf, right_source, right_hand_rotation = arm(
            right_shoulder, frame.right_controller, 1.0, 21
        )

        def joint(name, position, confidence=0.56, source="estimated", joint_rotation=None):
            return SkeletonJoint(
                name=name, position=position,
                rotation=joint_rotation or rotation,
                confidence=max(0.0, min(1.0, confidence)),
                source=source,
            )

        skeleton_parts = [
            joint("head", head, 0.99, "hmd", frame.hmd.rotation),
            joint("neck", neck, 0.72),
            joint("chest", chest, 0.58),
            joint("pelvis", hip, 0.62),
            joint("left_shoulder", left_shoulder, 0.58),
            joint("right_shoulder", right_shoulder, 0.58),
            joint("left_elbow", left_elbow, left_elbow_conf),
            joint("right_elbow", right_elbow, right_elbow_conf),
            joint("left_hand", left_hand, left_hand_conf, left_source, left_hand_rotation),
            joint("right_hand", right_hand, right_hand_conf, right_source, right_hand_rotation),
        ]
        if lying:
            # Hip and feet are the only lower-body anchors. Do not invent knees,
            # ankles or hip-side joints; keep the two supported foot landmarks.
            skeleton_parts.extend((
                joint("left_foot", left_foot, 0.52),
                joint("right_foot", right_foot, 0.52),
            ))
        else:
            skeleton_parts.extend((
                joint("left_hip", left_hip, 0.58),
                joint("right_hip", right_hip, 0.58),
                joint("left_knee", left_knee, 0.52),
                joint("right_knee", right_knee, 0.52),
                joint("left_ankle", left_ankle, 0.52),
                joint("right_ankle", right_ankle, 0.52),
                joint("left_foot", left_foot, 0.52),
                joint("right_foot", right_foot, 0.52),
                joint("left_toe", left_toe, 0.46),
                joint("right_toe", right_toe, 0.46),
            ))
        skeleton = tuple(skeleton_parts)
        if lying:
            # Preserve avatar heading and side support from the two feet.
            tracker_rotation = Euler3(0.0, heading_deg, 0.0)
            trackers = (
                TrackerPose(1, hip, tracker_rotation),
                TrackerPose(3, left_foot, tracker_rotation),
                TrackerPose(4, right_foot, tracker_rotation),
            )
        else:
            trackers = (
                TrackerPose(1, hip, rotation), TrackerPose(2, chest, rotation),
                TrackerPose(3, left_foot, rotation), TrackerPose(4, right_foot, rotation),
                TrackerPose(5, left_knee, rotation), TrackerPose(6, right_knee, rotation),
                TrackerPose(7, left_elbow, rotation), TrackerPose(8, right_elbow, rotation),
            )
        return skeleton, trackers

    def _raw_tracker_positions(
        self,
        *,
        posture: str,
        frame: TrackingFrame,
        heading_deg: float,
        side_roll_deg: float,
        support_y_m: float,
    ) -> tuple[Vec3, Vec3, Vec3]:
        head = frame.hmd.position
        height = self.config.height_m
        stance_width = height * self.config.body.stance_width_ratio

        if posture.startswith("lying_") or posture == "prone":
            support_y = support_y_m
            angle = math.radians(heading_deg)
            forward_x, forward_z = math.sin(angle), math.cos(angle)
            across_x, across_z = math.cos(angle), -math.sin(angle)
            hip_distance = height * self.config.body.hip_from_head_ratio
            hip = Vec3(
                head.x + forward_x * hip_distance,
                support_y + 0.14,
                head.z + forward_z * hip_distance,
            )

            # Clamp foot reach to the calibrated thigh + shin length after
            # accounting for stance half-width and the hip-to-foot height gap.
            # This keeps only hip/feet targets without exceeding plausible leg reach.
            max_leg_reach = height * (
                self.config.body.thigh_ratio + self.config.body.shin_ratio
            )
            hip_side_offset = stance_width * 0.5
            vertical_leg_offset = 0.07
            max_forward_reach = math.sqrt(max(
                0.0,
                max_leg_reach * max_leg_reach
                - hip_side_offset * hip_side_offset
                - vertical_leg_offset * vertical_leg_offset,
            ))
            forward_leg_reach = min(
                height * self.config.body.leg_length_ratio,
                max_forward_reach,
            )
            foot_distance = hip_distance + forward_leg_reach
            foot_center_x = head.x + forward_x * foot_distance
            foot_center_z = head.z + forward_z * foot_distance
            left = Vec3(
                foot_center_x - across_x * stance_width / 2.0,
                support_y + 0.07,
                foot_center_z - across_z * stance_width / 2.0,
            )
            right = Vec3(
                foot_center_x + across_x * stance_width / 2.0,
                support_y + 0.07,
                foot_center_z + across_z * stance_width / 2.0,
            )
            return hip, left, right

        if posture == "standing":
            hip_y = max(0.0, head.y - height * self.config.body.hip_from_head_ratio)
            foot_forward = 0.20
        elif posture == "crouching":
            hip_y = max(0.20, head.y - height * 0.36)
            foot_forward = 0.18
        else:  # sitting
            hip_y = max(0.15, head.y - height * 0.38)
            foot_forward = 0.38

        hip = Vec3(head.x, hip_y, head.z)
        angle = math.radians(heading_deg)
        forward_x, forward_z = math.sin(angle), math.cos(angle)
        across_x, across_z = math.cos(angle), -math.sin(angle)
        foot_center_x = head.x + forward_x * foot_forward
        foot_center_z = head.z + forward_z * foot_forward
        left = Vec3(
            foot_center_x - across_x * stance_width / 2.0,
            0.06,
            foot_center_z - across_z * stance_width / 2.0,
        )
        right = Vec3(
            foot_center_x + across_x * stance_width / 2.0,
            0.06,
            foot_center_z + across_z * stance_width / 2.0,
        )
        return hip, left, right

    def _filter_min_cutoff_hz(self) -> float:
        # The existing slider has always used lower values for more smoothing.
        # Map it to the 1€ minimum cutoff without changing saved profile semantics.
        return 0.65 + 1.20 * self.config.smoothing

    def _make_angle_filter(self) -> _OneEuroFilter:
        return _OneEuroFilter(
            min_cutoff_hz=self._filter_min_cutoff_hz(),
            beta=0.001,
            fallback_dt=1.0 / float(self.config.update_hz),
        )

    def _make_position_filter(self) -> tuple[_OneEuroFilter, _OneEuroFilter, _OneEuroFilter]:
        return tuple(
            _OneEuroFilter(
                min_cutoff_hz=self._filter_min_cutoff_hz(),
                beta=3.0,
                fallback_dt=1.0 / float(self.config.update_hz),
            )
            for _ in range(3)
        )  # type: ignore[return-value]

    def _smooth_position(self, tracker_id: int, target: Vec3, timestamp: float) -> Vec3:
        """Apply a speed-adaptive 1€ filter to all three tracker coordinates."""
        filters = self._position_filters.get(tracker_id)
        if filters is None:
            filters = self._make_position_filter()
            self._position_filters[tracker_id] = filters
        return Vec3(
            filters[0].filter(target.x, timestamp),
            filters[1].filter(target.y, timestamp),
            filters[2].filter(target.z, timestamp),
        )

    def _stabilize_posture(
        self, posture: str, bed_supported: bool, timestamp: float
    ) -> str:
        """Debounce posture flicker and require a sustained low HMD before laydown."""
        if bed_supported:
            self._stable_posture = "lying_back"
            self._candidate_posture = None
            self._candidate_posture_frames = 0
            self._candidate_posture_since = None
            return "lying_back"

        if self._stable_posture is None:
            is_lying_candidate = posture.startswith("lying_") or posture == "prone"
            if is_lying_candidate:
                # When tracking starts while already below the sitting band,
                # treat the initial state as sitting and still require the same
                # low-height dwell before selecting a GoGo Loco laydown pose.
                self._stable_posture = "sitting"
                self._candidate_posture = posture
                self._candidate_posture_frames = 1
                self._candidate_posture_since = timestamp if math.isfinite(timestamp) else None
                return self._stable_posture
            self._stable_posture = posture
            return posture
        if posture == self._stable_posture:
            self._candidate_posture = None
            self._candidate_posture_frames = 0
            self._candidate_posture_since = None
            return self._stable_posture

        if posture == self._candidate_posture:
            self._candidate_posture_frames += 1
        else:
            self._candidate_posture = posture
            self._candidate_posture_frames = 1
            self._candidate_posture_since = timestamp if math.isfinite(timestamp) else None

        is_lying_candidate = posture.startswith("lying_") or posture == "prone"
        stable_is_lying = (
            self._stable_posture.startswith("lying_") or self._stable_posture == "prone"
        )
        if is_lying_candidate and not stable_is_lying:
            started_at = self._candidate_posture_since
            elapsed = (
                max(0.0, timestamp - started_at)
                if started_at is not None and math.isfinite(timestamp) and timestamp >= started_at
                else 0.0
            )
            if elapsed < LYING_ENTRY_DELAY_SECONDS:
                return self._stable_posture

        if self._candidate_posture_frames >= 2:
            self._stable_posture = posture
            self._candidate_posture = None
            self._candidate_posture_frames = 0
            self._candidate_posture_since = None
        return self._stable_posture

    @staticmethod
    def _invalid_pose(diagnostic: str) -> EstimatedPose:
        zero_position = Vec3(0.0, 0.0, 0.0)
        zero_rotation = Euler3(0.0, 0.0, 0.0)
        return EstimatedPose(
            posture="invalid",
            confidence=0.0,
            hip=TrackerPose(1, zero_position, zero_rotation),
            left_foot=TrackerPose(3, zero_position, zero_rotation),
            right_foot=TrackerPose(4, zero_position, zero_rotation),
            side_roll_deg=0.0,
            bed_supported=False,
            valid=False,
            diagnostic=diagnostic,
        )


def _estimate_body_heading(frame: TrackingFrame) -> float:
    """Use a conservative controller-yaw blend to refine body heading.

    Both controllers must be valid and broadly agree. Their circular mean is
    blended 25% with HMD yaw so unusual grip angles cannot dominate the body
    direction. Head yaw remains the primary side-roll signal outside the bed-locked mode.
    """
    hmd_yaw = wrap_degrees(frame.hmd.rotation.y)
    controllers = (frame.left_controller, frame.right_controller)
    if any(
        controller is None
        or not controller.valid
        or not math.isfinite(controller.rotation.y)
        for controller in controllers
    ):
        return hmd_yaw

    left_yaw = wrap_degrees(frame.left_controller.rotation.y)
    right_yaw = wrap_degrees(frame.right_controller.rotation.y)
    controller_delta = wrap_degrees(right_yaw - left_yaw)
    if abs(controller_delta) > 70.0:
        return hmd_yaw

    controller_heading = wrap_degrees(left_yaw + controller_delta / 2.0)
    heading_delta = wrap_degrees(controller_heading - hmd_yaw)
    return wrap_degrees(hmd_yaw + heading_delta * 0.25)
