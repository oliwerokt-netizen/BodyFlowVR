"""Validation and atomic persistence for BodyFlow VR profiles."""

from __future__ import annotations

import ipaddress
import json
import math
import os
import tempfile
from pathlib import Path
from typing import Any

from .models import AppConfig


def validate_config(config: AppConfig) -> list[str]:
    """Return human-readable validation errors for an application profile."""
    errors: list[str] = []

    if not _finite_between(config.height_m, 0.8, 2.5):
        errors.append("Body height must be between 0.8 m and 2.5 m.")

    proportions = config.body
    if not _finite_between(proportions.hip_from_head_ratio, 0.1, 0.8):
        errors.append("Hip proportion must be between 0.1 and 0.8.")
    if not _finite_between(proportions.leg_length_ratio, 0.25, 0.7):
        errors.append("Leg proportion must be between 0.25 and 0.7.")
    if not _finite_between(proportions.stance_width_ratio, 0.05, 0.35):
        errors.append("Stance proportion must be between 0.05 and 0.35.")
    for name, value, lower, upper in (
        ("shoulder width", proportions.shoulder_width_ratio, 0.15, 0.32),
        ("upper arm", proportions.upper_arm_ratio, 0.12, 0.25),
        ("forearm", proportions.forearm_ratio, 0.10, 0.22),
        ("thigh", proportions.thigh_ratio, 0.18, 0.32),
        ("shin", proportions.shin_ratio, 0.18, 0.32),
        ("foot length", proportions.foot_length_ratio, 0.10, 0.20),
    ):
        if not _finite_between(value, lower, upper):
            errors.append(f"Body {name} ratio must be between {lower} and {upper}.")
    if config.osc_tracker_mode not in {"safe", "extended"}:
        errors.append("OSC tracker mode must be 'safe' or 'extended'.")
    if not isinstance(config.gogo_loco_auto_laydown, bool):
        errors.append("GoGo Loco auto laydown must be enabled or disabled.")
    if (
        isinstance(config.gogo_loco_laydown_value, bool)
        or not isinstance(config.gogo_loco_laydown_value, int)
        or config.gogo_loco_laydown_value not in {235, 237}
    ):
        errors.append("GoGo Loco laydown preset must be 235 (side legs forward) or 237 (long relax).")

    bed = config.bed
    if not _finite_between(bed.height_m, 0.0, 1.5):
        errors.append("Bed height must be between 0 m and 1.5 m above the floor.")
    if not _finite_between(bed.head_height_limit_m, 0.2, 2.0):
        errors.append("Bed head height limit must be between 20 cm and 200 cm above the floor.")
    elif bed.head_height_limit_m < bed.height_m:
        errors.append("Bed head height limit must be at or above the mattress height.")
    for name, value in (("width", bed.width_m), ("length", bed.length_m)):
        if value is not None and not _finite_between(value, 0.3, 5.0):
            errors.append(f"Bed {name} must be between 0.3 m and 5 m when set.")
    if not math.isfinite(bed.center_x_m) or not math.isfinite(bed.center_z_m):
        errors.append("Bed center coordinates must be finite numbers.")
    if not math.isfinite(bed.heading_deg):
        errors.append("Bed heading must be a finite number.")
    if bed.calibrated and (bed.width_m is None or bed.length_m is None):
        errors.append("A calibrated bed requires both width and length.")

    if not _is_loopback(config.osc_host):
        errors.append("OSC host must be localhost or a loopback IP address.")
    if isinstance(config.osc_port, bool) or not 1 <= config.osc_port <= 65535:
        errors.append("OSC port must be between 1 and 65535.")
    if isinstance(config.update_hz, bool) or not 5 <= config.update_hz <= 120:
        errors.append("Update rate must be between 5 and 120 Hz.")
    if not _finite_between(config.smoothing, 0.01, 1.0):
        errors.append("Smoothing must be between 0.01 and 1.0.")
    if not _finite_between(config.side_roll_deadzone_deg, 0.0, 90.0):
        errors.append("Side-roll deadzone must be between 0 and 90 degrees.")
    if not _finite_between(config.side_roll_sensitivity, 0.05, 4.0):
        errors.append("Side-roll sensitivity must be between 0.05 and 4.0.")

    return errors


def load_config(path: str | os.PathLike[str]) -> AppConfig:
    """Load a profile, returning safe defaults for missing or invalid files."""
    profile_path = Path(path)
    if not profile_path.exists():
        return AppConfig()
    try:
        data = json.loads(profile_path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return AppConfig()
        config = AppConfig.from_dict(data)
        return config if not validate_config(config) else AppConfig()
    except (OSError, UnicodeError, json.JSONDecodeError, TypeError, ValueError, OverflowError):
        return AppConfig()


def save_config(path: str | os.PathLike[str], config: AppConfig) -> None:
    """Atomically save a validated profile without persisting motion history."""
    errors = validate_config(config)
    if errors:
        raise ValueError("Invalid BodyFlow VR profile: " + " ".join(errors))

    profile_path = Path(path)
    profile_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_name: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=profile_path.parent,
            prefix=f".{profile_path.name}.",
            suffix=".tmp",
            delete=False,
        ) as temporary:
            temporary_name = temporary.name
            json.dump(config.to_dict(), temporary, indent=2, sort_keys=True)
            temporary.write("\n")
            temporary.flush()
            os.fsync(temporary.fileno())
        os.replace(temporary_name, profile_path)
        temporary_name = None
    finally:
        if temporary_name is not None:
            try:
                os.unlink(temporary_name)
            except FileNotFoundError:
                pass


def _finite_between(value: float, lower: float, upper: float) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and lower <= value <= upper


def _is_loopback(host: str) -> bool:
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False
