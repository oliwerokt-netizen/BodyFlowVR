import pytest

from bodyflow.geometry import point_in_bed, wrap_degrees
from bodyflow.models import BedConfig


def test_rotated_bed_accepts_its_long_axis_corner_and_respects_margin():
    bed = BedConfig(
        width_m=2.0,
        length_m=4.0,
        center_x_m=2.0,
        center_z_m=-1.0,
        heading_deg=90.0,
        calibrated=True,
    )

    assert point_in_bed(4.0, 0.0, bed)
    assert not point_in_bed(4.08, 0.0, bed)
    assert point_in_bed(4.08, 0.0, bed, margin_m=0.1)


def test_unset_or_uncalibrated_bed_dimensions_never_claim_support():
    assert not point_in_bed(0.0, 0.0, BedConfig())
    assert not point_in_bed(
        0.0,
        0.0,
        BedConfig(width_m=1.4, length_m=2.0, calibrated=False),
    )


def test_wrap_degrees_uses_shortest_signed_angle():
    assert wrap_degrees(181.0) == pytest.approx(-179.0)
    assert wrap_degrees(-181.0) == pytest.approx(179.0)
    assert wrap_degrees(540.0) == pytest.approx(-180.0)


def test_place_bed_from_headset_anchors_hmd_at_head_end_with_defaults():
    from bodyflow.geometry import place_bed_from_headset

    bed = place_bed_from_headset(BedConfig(), hmd_x_m=1.0, hmd_z_m=2.0, heading_deg=0.0)

    assert bed.width_m == pytest.approx(1.0)
    assert bed.length_m == pytest.approx(2.0)
    assert bed.calibrated is True
    assert bed.center_x_m == pytest.approx(1.0)
    assert bed.center_z_m == pytest.approx(3.0)
    assert point_in_bed(1.0, 2.0, bed)
    assert not point_in_bed(1.0, 1.8, bed)


def test_place_bed_from_headset_rotates_length_axis_along_captured_heading():
    from bodyflow.geometry import place_bed_from_headset

    bed = place_bed_from_headset(
        BedConfig(width_m=1.4, length_m=2.2),
        hmd_x_m=1.0,
        hmd_z_m=2.0,
        heading_deg=90.0,
    )

    assert bed.center_x_m == pytest.approx(2.1)
    assert bed.center_z_m == pytest.approx(2.0)
    assert bed.width_m == pytest.approx(1.4)
    assert bed.length_m == pytest.approx(2.2)
    assert point_in_bed(1.0, 2.0, bed)


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -float("inf")])
def test_place_bed_from_headset_rejects_non_finite_pose(value):
    from bodyflow.geometry import place_bed_from_headset

    with pytest.raises(ValueError):
        place_bed_from_headset(BedConfig(), hmd_x_m=value, hmd_z_m=0.0, heading_deg=0.0)
