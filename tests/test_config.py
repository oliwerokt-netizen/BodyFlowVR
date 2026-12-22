import json

import pytest

from bodyflow.config import load_config, save_config, validate_config
from bodyflow.models import AppConfig, BedConfig, BodyProportions


def test_missing_profile_loads_documented_defaults(tmp_path):
    config = load_config(tmp_path / "missing.json")

    assert config.height_m == pytest.approx(1.735)
    assert config.bed.height_m == pytest.approx(0.45)
    assert config.osc_host == "127.0.0.1"
    assert config.osc_port == 9000
    assert config.osc_enabled is False
    assert config.osc_tracker_mode == "safe"


def test_gogo_loco_options_default_off_and_round_trip(tmp_path):
    defaults = AppConfig()
    assert defaults.gogo_loco_auto_laydown is False
    assert defaults.gogo_loco_laydown_value == 237

    selected = AppConfig(gogo_loco_auto_laydown=True, gogo_loco_laydown_value=235)
    path = tmp_path / "gogo-loco-profile.json"
    save_config(path, selected)
    assert load_config(path) == selected


@pytest.mark.parametrize("value", [0, 234, 236, 256, True])
def test_config_rejects_unsupported_gogo_loco_preset(value):
    config = AppConfig(gogo_loco_laydown_value=value)
    assert any("GoGo Loco" in error for error in validate_config(config))


def test_profile_round_trip_preserves_nested_settings(tmp_path):
    original = AppConfig(
        height_m=1.81,
        bed=BedConfig(
            width_m=1.4,
            length_m=2.1,
            center_x_m=0.2,
            center_z_m=-0.3,
            heading_deg=37.0,
            height_m=0.52,
            calibrated=True,
        ),
        body=BodyProportions(0.46, 0.49, 0.17),
        smoothing=0.4,
        side_roll_enabled=False,
    )
    path = tmp_path / "profile.json"

    save_config(path, original)
    loaded = load_config(path)

    assert loaded == original
    assert json.loads(path.read_text(encoding="utf-8"))["height_m"] == pytest.approx(1.81)


def test_malformed_profile_falls_back_to_defaults(tmp_path):
    path = tmp_path / "broken.json"
    path.write_text("{not valid json", encoding="utf-8")

    assert load_config(path) == AppConfig()


def test_invalid_profile_values_fall_back_to_defaults(tmp_path):
    path = tmp_path / "invalid.json"
    path.write_text(
        json.dumps({"height_m": -1, "bed": {"height_m": 0.45}}),
        encoding="utf-8",
    )

    assert load_config(path) == AppConfig()


@pytest.mark.parametrize(
    "config, expected_fragment",
    [
        (AppConfig(height_m=0), "height"),
        (AppConfig(body=BodyProportions(hip_from_head_ratio=0.0)), "hip"),
        (AppConfig(body=BodyProportions(leg_length_ratio=0.0)), "leg"),
        (AppConfig(body=BodyProportions(stance_width_ratio=0.0)), "stance"),
        (AppConfig(osc_host="8.8.8.8"), "loopback"),
        (AppConfig(osc_port=65536), "port"),
        (AppConfig(bed=BedConfig(height_m=-0.01)), "bed"),
        (AppConfig(update_hz=4), "update"),
        (AppConfig(update_hz=121), "update"),
        (AppConfig(smoothing=0), "smoothing"),
        (AppConfig(osc_tracker_mode="all"), "osc tracker mode"),
        (AppConfig(body=BodyProportions(upper_arm_ratio=0.0)), "upper arm"),
    ],
)
def test_config_validation_rejects_impossible_values(config, expected_fragment):
    errors = validate_config(config)

    assert errors
    assert any(expected_fragment in error.lower() for error in errors)


def test_config_validation_accepts_loopback_hostnames():
    assert validate_config(AppConfig(osc_host="localhost")) == []


def test_partial_profile_inherits_missing_defaults(tmp_path):
    path = tmp_path / "partial.json"
    path.write_text(json.dumps({"bed": {"height_m": 0.5}}), encoding="utf-8")

    config = load_config(path)

    assert config.height_m == pytest.approx(1.735)
    assert config.bed.height_m == pytest.approx(0.5)
    assert config.bed.width_m is None
    assert config.osc_host == "127.0.0.1"
    assert config.osc_port == 9000


def test_bed_head_height_limit_round_trips_and_old_profiles_get_default(tmp_path):
    original = AppConfig(bed=BedConfig(height_m=0.45, head_height_limit_m=0.50))
    path = tmp_path / "bed-height.json"

    save_config(path, original)
    loaded = load_config(path)
    assert loaded.bed.head_height_limit_m == pytest.approx(0.50)

    old_path = tmp_path / "old-profile.json"
    old_path.write_text(json.dumps({"bed": {"height_m": 0.45}}), encoding="utf-8")
    assert load_config(old_path).bed.head_height_limit_m == pytest.approx(0.60)

    tall_old_path = tmp_path / "old-tall-bed-profile.json"
    tall_old_path.write_text(json.dumps({"bed": {"height_m": 0.80}}), encoding="utf-8")
    assert load_config(tall_old_path).bed.height_m == pytest.approx(0.80)
    assert load_config(tall_old_path).bed.head_height_limit_m == pytest.approx(0.80)


def test_config_rejects_bed_head_limit_below_mattress_or_out_of_range():
    below_mattress = AppConfig(bed=BedConfig(height_m=0.45, head_height_limit_m=0.44))
    too_low = AppConfig(bed=BedConfig(head_height_limit_m=0.19))
    too_high = AppConfig(bed=BedConfig(head_height_limit_m=2.01))

    assert any("head height" in error.lower() for error in validate_config(below_mattress))
    assert any("head height" in error.lower() for error in validate_config(too_low))
    assert any("head height" in error.lower() for error in validate_config(too_high))
