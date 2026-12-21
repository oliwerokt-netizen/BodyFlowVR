"""Deterministic pose source for testing without a VR headset."""

from __future__ import annotations

import time

from .models import Euler3, TrackingFrame, Transform, Vec3

SCENARIOS = (
    "standing",
    "sitting",
    "crouching",
    "lying_back",
    "lying_left",
    "lying_right",
    "prone",
)

_SCENARIO_POSES = {
    "standing": (1.65, 0.0, 0.0),
    "sitting": (0.95, 0.0, 0.0),
    "crouching": (1.20, 0.0, 0.0),
    "lying_back": (0.60, 90.0, 0.0),
    "lying_left": (0.60, 90.0, -80.0),
    "lying_right": (0.60, 90.0, 80.0),
    "prone": (0.60, -90.0, 0.0),
}


class SimulatorPoseSource:
    """Generate valid headset/controller frames for named test scenarios."""

    def __init__(self, scenario: str = "standing"):
        self.set_scenario(scenario)
        self._running = False

    def start(self) -> None:
        self._running = True

    def set_scenario(self, scenario: str) -> None:
        if scenario not in _SCENARIO_POSES:
            raise ValueError(f"Unknown simulator scenario: {scenario}")
        self.scenario = scenario

    def read_frame(self, timestamp: float | None = None) -> TrackingFrame:
        now = time.monotonic() if timestamp is None else float(timestamp)
        if not self._running:
            return TrackingFrame(
                timestamp=now,
                hmd=Transform(Vec3(0.0, 0.0, 0.0), valid=False),
                connected=False,
                source="simulator",
            )

        hmd_height, pitch, yaw = _SCENARIO_POSES[self.scenario]
        if self.scenario in {"lying_back", "lying_left", "lying_right", "prone"}:
            hmd_position = Vec3(0.0, hmd_height, 0.0)
            hand_height = hmd_height + 0.10
            hand_forward = 0.45
        else:
            hmd_position = Vec3(0.0, hmd_height, 0.0)
            hand_height = min(1.25, hmd_height - 0.35)
            hand_forward = 0.28

        return TrackingFrame(
            timestamp=now,
            hmd=Transform(
                position=hmd_position,
                rotation=Euler3(pitch, yaw, 0.0),
                valid=True,
            ),
            left_controller=Transform(
                position=Vec3(-0.25, hand_height, hand_forward),
                rotation=Euler3(0.0, yaw, 0.0),
                valid=True,
            ),
            right_controller=Transform(
                position=Vec3(0.25, hand_height, hand_forward),
                rotation=Euler3(0.0, yaw, 0.0),
                valid=True,
            ),
            connected=True,
            source="simulator",
        )

    def stop(self) -> None:
        self._running = False
