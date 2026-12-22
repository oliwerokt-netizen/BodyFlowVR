"""Immutable domain models shared by the estimator, adapters, and UI."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True, slots=True)
class Vec3:
    x: float
    y: float
    z: float


@dataclass(frozen=True, slots=True)
class Euler3:
    x: float
    y: float
    z: float


@dataclass(frozen=True, slots=True)
class Transform:
    position: Vec3
    rotation: Euler3 = field(default_factory=lambda: Euler3(0.0, 0.0, 0.0))
    valid: bool = True


@dataclass(frozen=True, slots=True)
class TrackingFrame:
    timestamp: float
    hmd: Transform
    left_controller: Transform | None = None
    right_controller: Transform | None = None
    connected: bool = True
    source: str = "unknown"


@dataclass(frozen=True, slots=True)
class BedConfig:
    width_m: float | None = None
    length_m: float | None = None
    center_x_m: float = 0.0
    center_z_m: float = 0.0
    heading_deg: float = 0.0
    height_m: float = 0.45
    calibrated: bool = False
    head_height_limit_m: float = 0.60


@dataclass(frozen=True, slots=True)
class BodyProportions:
    hip_from_head_ratio: float = 0.44
    leg_length_ratio: float = 0.50
    stance_width_ratio: float = 0.16
    shoulder_width_ratio: float = 0.23
    upper_arm_ratio: float = 0.186
    forearm_ratio: float = 0.146
    thigh_ratio: float = 0.245
    shin_ratio: float = 0.246
    foot_length_ratio: float = 0.15


@dataclass(frozen=True, slots=True)
class AppConfig:
    height_m: float = 1.735
    bed: BedConfig = field(default_factory=BedConfig)
    body: BodyProportions = field(default_factory=BodyProportions)
    osc_host: str = "127.0.0.1"
    osc_port: int = 9000
    update_hz: int = 72
    smoothing: float = 0.25
    side_roll_enabled: bool = True
    side_roll_deadzone_deg: float = 12.0
    side_roll_sensitivity: float = 1.0
    osc_enabled: bool = False
    osc_tracker_mode: str = "safe"
    gogo_loco_auto_laydown: bool = False
    gogo_loco_laydown_value: int = 237

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible dictionary of profile settings."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AppConfig:
        """Build a profile from a partial dictionary, filling omitted defaults."""
        bed_data = data.get("bed", {})
        body_data = data.get("body", {})
        if not isinstance(bed_data, dict) or not isinstance(body_data, dict):
            raise TypeError("bed and body settings must be JSON objects")
        bed_values = _known_fields(BedConfig, bed_data)
        if "head_height_limit_m" not in bed_values:
            # Migrate older profiles without invalidating beds taller than the
            # new 0.60 m default. A user-specified value always takes priority.
            old_mattress_height = float(bed_values.get("height_m", 0.45))
            bed_values["head_height_limit_m"] = max(0.60, old_mattress_height)
        return cls(
            height_m=float(data.get("height_m", 1.735)),
            bed=BedConfig(**bed_values),
            body=BodyProportions(**_known_fields(BodyProportions, body_data)),
            osc_host=str(data.get("osc_host", "127.0.0.1")),
            osc_port=int(data.get("osc_port", 9000)),
            update_hz=int(data.get("update_hz", 30)),
            smoothing=float(data.get("smoothing", 0.25)),
            side_roll_enabled=bool(data.get("side_roll_enabled", True)),
            side_roll_deadzone_deg=float(data.get("side_roll_deadzone_deg", 12.0)),
            side_roll_sensitivity=float(data.get("side_roll_sensitivity", 1.0)),
            osc_enabled=bool(data.get("osc_enabled", False)),
            osc_tracker_mode=str(data.get("osc_tracker_mode", "safe")),
            gogo_loco_auto_laydown=bool(data.get("gogo_loco_auto_laydown", False)),
            gogo_loco_laydown_value=int(data.get("gogo_loco_laydown_value", 237)),
        )


def _known_fields(model: type, values: dict[str, Any]) -> dict[str, Any]:
    """Ignore future/unknown profile keys while constructing a dataclass."""
    names = model.__dataclass_fields__.keys()
    return {name: values[name] for name in names if name in values}


@dataclass(frozen=True, slots=True)
class TrackerPose:
    tracker_id: int
    position: Vec3
    rotation: Euler3


@dataclass(frozen=True, slots=True)
class SkeletonJoint:
    """Named virtual joint with confidence and input provenance."""

    name: str
    position: Vec3
    rotation: Euler3
    confidence: float
    source: str = "estimated"


@dataclass(frozen=True, slots=True)
class EstimatedPose:
    posture: str
    confidence: float
    hip: TrackerPose
    left_foot: TrackerPose
    right_foot: TrackerPose
    side_roll_deg: float
    bed_supported: bool
    valid: bool
    diagnostic: str
    skeleton: tuple[SkeletonJoint, ...] = ()
    tracker_poses: tuple[TrackerPose, ...] = ()
