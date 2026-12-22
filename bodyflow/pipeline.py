"""Pose-source → estimator → guarded OSC pipeline.

When PySide6 is present the polling loop runs on a QThread and publishes Qt
signals. A small callback-signal/thread fallback keeps the estimator pipeline
testable in headless environments where Qt cannot be installed.
"""

from __future__ import annotations

import threading
import time
from dataclasses import replace
from typing import Any, Callable

from .estimator import PoseEstimator
from .models import EstimatedPose, TrackingFrame, Transform, Vec3, Euler3

try:
    from PySide6.QtCore import QObject, QThread, Signal as QtSignal

    _QT_AVAILABLE = True
except ImportError:  # pragma: no cover - used only in dependency-free build envs
    QObject = object  # type: ignore[assignment,misc]
    QThread = None  # type: ignore[assignment,misc]
    QtSignal = None  # type: ignore[assignment,misc]
    _QT_AVAILABLE = False


class _CallbackSignal:
    """Minimal signal stand-in for headless tests without a Qt installation."""

    def __init__(self) -> None:
        self._callbacks: list[Callable[..., Any]] = []
        self._lock = threading.Lock()

    def connect(self, callback: Callable[..., Any]) -> None:
        with self._lock:
            if callback not in self._callbacks:
                self._callbacks.append(callback)

    def disconnect(self, callback: Callable[..., Any]) -> None:
        with self._lock:
            if callback in self._callbacks:
                self._callbacks.remove(callback)

    def emit(self, *args: Any) -> None:
        with self._lock:
            callbacks = tuple(self._callbacks)
        for callback in callbacks:
            try:
                callback(*args)
            except Exception:
                # A UI observer must not stop tracking or OSC safety checks.
                continue


if _QT_AVAILABLE:
    class _TrackingWorker(QThread):
        def __init__(self, process_once: Callable[[], EstimatedPose], interval_s: float, stop_event: threading.Event):
            super().__init__()
            self._process_once = process_once
            self._interval_s = interval_s
            self._stop_event = stop_event

        def run(self) -> None:
            while not self._stop_event.is_set():
                cycle_started = time.monotonic()
                self._process_once()
                remaining = max(0.0, self._interval_s - (time.monotonic() - cycle_started))
                self._stop_event.wait(remaining)


class TrackingPipeline(QObject):
    """Continuously process source frames and send every valid pose when live OSC is enabled."""

    if _QT_AVAILABLE:
        frame_ready = QtSignal(object, object)
        status_changed = QtSignal(str)

    def __init__(self, source: Any, estimator: PoseEstimator, sender: Any, update_hz: int | None = None):
        if _QT_AVAILABLE:
            super().__init__()
        self.source = source
        self.estimator = estimator
        self.sender = sender
        self.update_hz = update_hz or estimator.config.update_hz
        if not 5 <= self.update_hz <= 120:
            raise ValueError("Pipeline update rate must be between 5 and 120 Hz.")

        if not _QT_AVAILABLE:
            self.frame_ready = _CallbackSignal()
            self.status_changed = _CallbackSignal()

        self._interval_s = 1.0 / float(self.update_hz)
        self._stop_event = threading.Event()
        self._worker: Any | None = None
        self._running = False
        self._osc_enabled = False
        self._process_lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._gogo_loco_active: int | None = None
        self._gogo_button_release_at: float | None = None
        self.last_frame: TrackingFrame | None = None
        self.last_pose: EstimatedPose | None = None
        self.last_messages: list[tuple[str, list[float]]] = []

    @property
    def is_running(self) -> bool:
        worker = self._worker
        if worker is None:
            return False
        if _QT_AVAILABLE:
            return bool(worker.isRunning())
        return bool(worker.is_alive())

    @property
    def osc_enabled(self) -> bool:
        return self._osc_enabled

    def start(self) -> None:
        """Start the pose source and background polling loop."""
        if self.is_running:
            return
        self._stop_event.clear()
        try:
            self.source.start()
        except Exception as exc:
            self.status_changed.emit(f"Could not start pose source: {exc}")
            return

        if _QT_AVAILABLE:
            self._worker = _TrackingWorker(self.process_once, self._interval_s, self._stop_event)
        else:
            self._worker = threading.Thread(
                target=self._run_headless,
                name="BodyFlowTracking",
                daemon=True,
            )
        self._worker.start()
        self.status_changed.emit("Tracking loop started.")

    def _run_headless(self) -> None:
        while not self._stop_event.is_set():
            cycle_started = time.monotonic()
            self.process_once()
            remaining = max(0.0, self._interval_s - (time.monotonic() - cycle_started))
            self._stop_event.wait(remaining)

    def stop(self) -> None:
        """Stop polling, release an active GoGo Loco pose, and stop the source."""
        self.set_osc_enabled(False)
        self._stop_event.set()
        worker = self._worker
        if worker is not None:
            if _QT_AVAILABLE:
                worker.wait(2000)
            elif worker.is_alive():
                worker.join(timeout=2.0)
        try:
            self.source.stop()
        except Exception as exc:
            self.status_changed.emit(f"Pose source stop warning: {exc}")
        self._worker = None
        self.status_changed.emit("Tracking stopped. Live OSC is off.")

    def close(self) -> None:
        """Stop tracking and close the sender during application shutdown."""
        self.stop()
        close = getattr(self.sender, "close", None)
        if callable(close):
            close()

    def process_once(self) -> EstimatedPose:
        """Read and estimate a single frame; useful for simulator and unit tests."""
        with self._process_lock:
            try:
                frame = self.source.read_frame()
            except Exception as exc:
                self.status_changed.emit(f"Pose source read error: {exc}")
                frame = _invalid_frame(time.monotonic(), str(exc))

            frame = self._invalidate_stale_steamvr_frame(frame)
            pose = self.estimator.update(frame)
            enabled = self._osc_enabled and pose.valid
            try:
                messages = self.sender.send_pose(pose, enabled=enabled, head=frame.hmd)
            except Exception as exc:
                messages = []
                self.status_changed.emit(f"OSC output error: {exc}")

            self._update_gogo_loco(frame, pose)

            with self._state_lock:
                self.last_frame = frame
                self.last_pose = pose
                self.last_messages = messages

            if pose.valid:
                self.status_changed.emit(
                    f"{frame.source.title()} tracking · {pose.posture.replace('_', ' ').title()} · "
                    f"confidence {pose.confidence:.0%}"
                )
            elif frame.source == "steamvr" and getattr(self.source, "error", ""):
                self.status_changed.emit(f"SteamVR unavailable: {self.source.error}")
            else:
                self.status_changed.emit(pose.diagnostic)
            self.frame_ready.emit(frame, pose)
            return pose

    def set_osc_enabled(self, enabled: bool) -> None:
        """Enable/disable OSC; leaving a GoGo Loco pose sends its exit button."""
        with self._process_lock:
            enabled = bool(enabled)
            if not enabled:
                reset_reference = getattr(self.sender, "reset_head_reference", None)
                if callable(reset_reference):
                    reset_reference()
            if not enabled and self._osc_enabled and self._gogo_loco_active:
                now = time.monotonic()
                self._send_gogo_button(255, now)
                # Give VRChat time to observe the menu-style button pulse before
                # releasing VRCEmote. This happens only when turning live OSC off.
                if not getattr(self.sender, "dry_run", True):
                    time.sleep(0.22)
                    self._release_gogo_button(force=True)
                self._gogo_loco_active = None
            self._osc_enabled = enabled
        self.status_changed.emit("Live OSC enabled." if self._osc_enabled else "Live OSC disabled.")

    def _send_gogo_button(self, value: int, timestamp: float) -> None:
        """Pulse a GoGo Loco VRCEmote button and release it after 220 ms."""
        release = self._gogo_button_release_at
        if release is not None:
            # Release a previous button press before selecting a new menu action.
            self._release_gogo_button(force=True)
        sender = getattr(self.sender, "send_avatar_parameter", None)
        if not callable(sender):
            self.status_changed.emit("GoGo Loco control is unavailable in this OSC sender.")
            return
        try:
            sender("VRCEmote", value, enabled=True)
        except Exception as exc:
            self.status_changed.emit(f"GoGo Loco OSC action failed: {exc}")
            return
        self._gogo_button_release_at = timestamp + 0.22

    def _release_gogo_button(self, *, force: bool = False, timestamp: float | None = None) -> None:
        release_at = self._gogo_button_release_at
        if release_at is None:
            return
        now = time.monotonic() if timestamp is None else timestamp
        if not force and now < release_at:
            return
        sender = getattr(self.sender, "send_avatar_parameter", None)
        if callable(sender):
            try:
                sender("VRCEmote", 0, enabled=True)
            except Exception as exc:
                self.status_changed.emit(f"GoGo Loco OSC release failed: {exc}")
        self._gogo_button_release_at = None

    def _update_gogo_loco(self, frame: TrackingFrame, pose: EstimatedPose) -> None:
        """Select verified GoGo Loco sit/lay poses; native Upright handles crouching."""
        timestamp = frame.timestamp if frame.timestamp > 0 else time.monotonic()
        self._release_gogo_button(timestamp=timestamp)
        config = self.estimator.config
        enabled = (
            self._osc_enabled
            and pose.valid
            and bool(getattr(config, "gogo_loco_auto_laydown", False))
        )
        if not enabled:
            if self._gogo_loco_active not in (None, 0):
                self._send_gogo_button(255, timestamp)
                self._gogo_loco_active = 0
            elif not self._osc_enabled or not getattr(config, "gogo_loco_auto_laydown", False):
                self._gogo_loco_active = None
            return

        target_action: int | None = None
        if pose.posture == "sitting":
            # Current GoGo Loco GoMenuPoseChair exposes this direct VRCEmote button.
            target_action = 253
        elif pose.posture.startswith("lying_") or pose.posture == "prone":
            target_action = int(config.gogo_loco_laydown_value)
        # GoGo Loco's Base controller already responds to VRChat's built-in
        # Upright parameter for crouching. Upright is read-only over OSC, so
        # do not invent a fake Go/Crouch or Go/Float OSC command here.

        if self._gogo_loco_active is None:
            if target_action is not None:
                self._send_gogo_button(target_action, timestamp)
            self._gogo_loco_active = target_action or 0
        elif target_action != self._gogo_loco_active:
            if target_action is None:
                if self._gogo_loco_active != 0:
                    self._send_gogo_button(255, timestamp)
            else:
                self._send_gogo_button(target_action, timestamp)
            self._gogo_loco_active = target_action or 0

    def set_simulator_scenario(self, name: str) -> None:
        """Change the active simulator scenario without restarting the source."""
        setter = getattr(self.source, "set_scenario", None)
        if not callable(setter):
            raise RuntimeError("The active pose source does not support simulator scenarios.")
        setter(name)

    def _invalidate_stale_steamvr_frame(self, frame: TrackingFrame) -> TrackingFrame:
        if frame.source != "steamvr" or not frame.connected or not frame.hmd.valid:
            return frame
        age_s = time.monotonic() - frame.timestamp
        maximum_age_s = max(0.25, 3.0 / float(self.update_hz))
        if age_s < -0.5 or age_s > maximum_age_s:
            return replace(
                frame,
                connected=False,
                hmd=replace(frame.hmd, valid=False),
            )
        return frame


def _invalid_frame(timestamp: float, diagnostic: str) -> TrackingFrame:
    return TrackingFrame(
        timestamp=timestamp,
        hmd=Transform(
            position=Vec3(0.0, 0.0, 0.0),
            rotation=Euler3(0.0, 0.0, 0.0),
            valid=False,
        ),
        connected=False,
        source="pipeline",
    )
