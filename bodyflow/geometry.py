"""Bed-space geometry helpers."""

from __future__ import annotations

import math
from dataclasses import replace

from .models import BedConfig


def wrap_degrees(angle_deg: float) -> float:
    """Normalize an angle to [-180, 180), preserving the shortest turn."""
    if not math.isfinite(angle_deg):
        raise ValueError("angle must be finite")
    return (angle_deg + 180.0) % 360.0 - 180.0


def point_in_bed(
    x_m: float,
    z_m: float,
    bed: BedConfig,
    margin_m: float = 0.0,
) -> bool:
    """Check whether a world X/Z point lies inside the calibrated bed rectangle.

    ``heading_deg`` rotates the bed's local +Z length axis clockwise around +Y.
    A positive margin expands all four edges by that amount.
    """
    if not math.isfinite(x_m) or not math.isfinite(z_m):
        return False
    if not math.isfinite(margin_m) or margin_m < 0.0:
        raise ValueError("bed margin must be a finite non-negative value")
    if (
        not bed.calibrated
        or bed.width_m is None
        or bed.length_m is None
        or bed.width_m <= 0.0
        or bed.length_m <= 0.0
    ):
        return False

    angle = math.radians(bed.heading_deg)
    cosine = math.cos(angle)
    sine = math.sin(angle)
    dx = x_m - bed.center_x_m
    dz = z_m - bed.center_z_m

    # Rotate world displacement by -heading into the rectangle's local axes.
    local_x = dx * cosine - dz * sine
    local_z = dx * sine + dz * cosine
    return (
        abs(local_x) <= bed.width_m / 2.0 + margin_m
        and abs(local_z) <= bed.length_m / 2.0 + margin_m
    )


def place_bed_from_headset(
    bed: BedConfig,
    *,
    hmd_x_m: float,
    hmd_z_m: float,
    heading_deg: float,
    default_width_m: float = 1.0,
    default_length_m: float = 2.0,
) -> BedConfig:
    """Place the bed so the current HMD sits at the center of its head edge.

    The bed's local +Z length axis follows ``heading_deg``. If the profile has
    no dimensions yet, use the supplied editable defaults.
    """
    values = (hmd_x_m, hmd_z_m, heading_deg, default_width_m, default_length_m)
    if not all(math.isfinite(value) for value in values):
        raise ValueError("Headset position, heading, and default bed dimensions must be finite.")

    width = bed.width_m if bed.width_m is not None else default_width_m
    length = bed.length_m if bed.length_m is not None else default_length_m
    if not (0.3 <= width <= 5.0 and 0.3 <= length <= 5.0):
        raise ValueError("Bed width and length must be between 0.3 m and 5 m.")

    heading = wrap_degrees(heading_deg)
    angle = math.radians(heading)
    center_x = hmd_x_m + math.sin(angle) * length / 2.0
    center_z = hmd_z_m + math.cos(angle) * length / 2.0
    return replace(
        bed,
        width_m=width,
        length_m=length,
        center_x_m=center_x,
        center_z_m=center_z,
        heading_deg=heading,
        calibrated=True,
    )
