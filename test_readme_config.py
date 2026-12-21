from pathlib import Path

from bodyflow.config import load_config
from bodyflow.models import AppConfig

ROOT = Path(__file__).resolve().parents[1]


def test_readme_covers_setup_calibration_and_accuracy_limitations():
    readme = (ROOT / "README.md").read_text(encoding="utf-8").lower()

    for topic in (
        "quest 2",
        "steamlink",
        "steamvr",
        "vrchat osc",
        "bed calibration",
        "posture testing",
        "live output",
        "estimated",
        "physical trackers",
        "python -m pip install -r requirements.txt",
        "python main.py",
    ):
        assert topic in readme


def test_windows_launcher_uses_venv_installs_requirements_and_runs_main():
    launcher = (ROOT / "run_bodyflow.bat").read_text(encoding="utf-8").lower()

    assert "python -m venv .venv" in launcher
    assert ".venv\\scripts\\python.exe" in launcher
    assert "pip install -r requirements.txt" in launcher
    assert "main.py" in launcher


def test_windows_packaging_script_builds_main_py_with_pyinstaller():
    builder = (ROOT / "build_windows.bat").read_text(encoding="utf-8").lower()

    assert "pyinstaller" in builder
    assert "main.py" in builder
    assert "--onedir" in builder


def test_profile_defaults_remain_user_supplied_height_and_bed_height(tmp_path):
    assert AppConfig().height_m == 1.735
    assert AppConfig().bed.height_m == 0.45
    assert load_config(tmp_path / "not-created.json") == AppConfig()
