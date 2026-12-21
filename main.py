"""Launch BodyFlow VR on Windows or in simulator mode."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from bodyflow.config import load_config


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="BodyFlow VR trackerless body-pose estimator")
    parser.add_argument("--demo", action="store_true", help="Start in simulator mode with OSC dry-run only")
    parser.add_argument("--smoke-test", action="store_true", help="Construct the GUI and verify demo startup")
    parser.add_argument("--profile", type=Path, default=None, help="Path to a BodyFlow VR JSON calibration profile")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        from PySide6.QtWidgets import QApplication
        from bodyflow.ui.main_window import MainWindow, default_profile_path
    except ImportError:
        print(
            "PySide6 is not installed. Run run_bodyflow.bat on Windows or "
            "'python -m pip install -r requirements.txt' first.",
            file=sys.stderr,
        )
        return 2

    profile_path = args.profile or default_profile_path()
    config = load_config(profile_path)
    app = QApplication(sys.argv[:1])
    app.setApplicationName("BodyFlow VR")
    window = MainWindow(config=config, profile_path=profile_path, demo=args.demo)
    window.show()

    if args.smoke_test:
        app.processEvents()
        if args.demo:
            window.pipeline.source.start()
            pose = window.pipeline.process_once()
            if not pose.valid:
                window.close()
                return 1
        window.close()
        app.processEvents()
        return 0

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
