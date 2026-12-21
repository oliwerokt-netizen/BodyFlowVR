# BodyFlow VR Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a Windows desktop companion that estimates hip and foot tracking from Quest 2 SteamVR poses, accounts for a raised bed, and sends optional virtual tracker poses to VRChat over OSC.

**Architecture:** Keep pure posture/bed/kinematics logic independent from the SteamVR input adapter, OSC sender, and PySide6 presentation layer. The UI can run against a simulator without a headset; real tracking and OSC transmission are explicit, separately gated modes.

**Tech Stack:** Python 3.11+, PySide6, OpenVR Python bindings (`openvr` package), `python-osc`, pytest, PyInstaller for optional Windows packaging.

**Spec:** `docs/superpowers/specs/2026-12-21-bodyflow-vr-design.md`

## Global Constraints

- Target Windows 10/11 x64 and Python 3.11+.
- Default body height is 1.735 m (173.5 cm); keep it user-editable.
- Default mattress height is 0.45 m above the floor; keep it user-editable.
- Do not assume bed width, length, center, or heading; the bed remains uncalibrated until entered or captured.
- Start with tracker IDs 1 (hip), 3 (left foot), and 4 (right foot) only.
- VRChat OSC target defaults to 127.0.0.1:9000; live output is off until explicitly enabled.
- Tracker position and rotation messages each contain exactly three float arguments.
- OSC coordinates are metres in Unity-style left-handed world space (+Y up); rotations are Euler degrees.
- Never transmit a stale or invalid SteamVR frame.
- Use simulator/dry-run mode when SteamVR or VRChat is unavailable.
- Label all body positions as estimates; never claim sensor-grade accuracy.

## Review Focus

- **Invalid or stale headset pose:** the pipeline must invalidate output immediately and send no more OSC tracker messages; test in Task 4 and Task 5.
- **Raised-bed lying case:** a headset around 0.60 m above floor can be lying on a 0.45 m mattress; classification must use bed-relative height plus orientation/footprint rather than floor height alone; test in Task 2.
- **Bed footprint geometry:** rotated rectangles, edges, unset dimensions, and points outside the bed must not be treated as inside; test in Task 2.
- **Head-yaw wrap and false side roll:** crossing from +179° to -179° must be treated as a small change, the deadzone must hold neutral, and the feature-off setting must disable yaw-driven roll; test in Task 2.
- **Profile corruption or invalid values:** missing/invalid JSON and out-of-range height/bed/OSC settings must safely fall back to defaults or report a visible validation error; test in Task 1.

---

### Task 1: Project foundation, typed models, and profile persistence

**Files:**
- Create: `pyproject.toml`
- Create: `requirements.txt`
- Create: `bodyflow/__init__.py`
- Create: `bodyflow/models.py`
- Create: `bodyflow/config.py`
- Create: `tests/test_config.py`
- Create: `tests/test_models.py`

**Interfaces:**
- `Vec3(x: float, y: float, z: float)` and `Euler3(x: float, y: float, z: float)` immutable value types.
- `Transform(position: Vec3, rotation: Euler3, valid: bool = True)`.
- `TrackingFrame(timestamp: float, hmd: Transform, left_controller: Transform | None, right_controller: Transform | None, connected: bool, source: str)`.
- `BedConfig(width_m: float | None, length_m: float | None, center_x_m: float, center_z_m: float, heading_deg: float, height_m: float = 0.45, calibrated: bool = False)`.
- `BodyProportions(hip_from_head_ratio: float = 0.44, leg_length_ratio: float = 0.50, stance_width_ratio: float = 0.16)`.
- `AppConfig(height_m: float = 1.735, bed: BedConfig, body: BodyProportions, osc_host: str = "127.0.0.1", osc_port: int = 9000, update_hz: int = 30, smoothing: float = 0.25, side_roll_enabled: bool = True, side_roll_deadzone_deg: float = 12.0, side_roll_sensitivity: float = 1.0, osc_enabled: bool = False)`.
- `TrackerPose(tracker_id: int, position: Vec3, rotation: Euler3)` and `EstimatedPose(posture: str, confidence: float, hip: TrackerPose, left_foot: TrackerPose, right_foot: TrackerPose, side_roll_deg: float, bed_supported: bool, valid: bool, diagnostic: str)`.
- `load_config(path) -> AppConfig`, `save_config(path, config) -> None`, and `validate_config(config) -> list[str]`.

- [ ] **Step 1: Write failing model and profile tests**

Test default values (1.735 m and 0.45 m), default body proportions, uncalibrated/unknown bed dimensions, JSON round-trip, missing-file defaults, malformed JSON fallback, and validation of impossible values (height <= 0, invalid proportion ratios, non-loopback OSC host, port outside 1..65535, negative bed height, update rate outside 5..120 Hz).

- [ ] **Step 2: Run tests and verify they fail**

Run: `python -m pytest tests/test_models.py tests/test_config.py -q`
Expected: FAIL because the package/modules are not implemented.

- [ ] **Step 3: Implement data models and validated JSON profile persistence**

Use dataclasses and explicit `to_dict`/`from_dict` conversion. Save with a temporary file followed by atomic replacement. Do not persist motion history.

- [ ] **Step 4: Run tests and verify they pass**

Run: `python -m pytest tests/test_models.py tests/test_config.py -q`
Expected: PASS with all model and profile tests green.

- [ ] **Step 5: Commit**

```bash
git add pyproject.toml requirements.txt bodyflow/__init__.py bodyflow/models.py bodyflow/config.py tests/test_models.py tests/test_config.py
git commit -m "add BodyFlow VR models and profile configuration"
```

### Task 2: Bed geometry, posture classification, smoothing, and body estimation

**Files:**
- Create: `bodyflow/geometry.py`
- Create: `bodyflow/estimator.py`
- Create: `tests/test_geometry.py`
- Create: `tests/test_estimator.py`

**Interfaces:**
- `point_in_bed(x_m: float, z_m: float, bed: BedConfig, margin_m: float = 0.0) -> bool`.
- `wrap_degrees(angle_deg: float) -> float` returns an angle in [-180, 180).
- `classify_posture(frame: TrackingFrame, config: AppConfig, standing_hmd_height_m: float) -> tuple[str, float, bool, str]` returns posture, confidence, bed-supported flag, diagnostic.
- `PoseEstimator(config: AppConfig)` with `reset() -> None`, `capture_standing_reference(frame: TrackingFrame) -> None`, `capture_neutral_heading(frame: TrackingFrame) -> None`, and `update(frame: TrackingFrame) -> EstimatedPose`.

- [ ] **Step 1: Write failing geometry and estimator tests**

Tests cover rotated bed corners and edge margin; unset bed dimensions; the 0.60 m HMD / 0.45 m mattress lying case; sitting outside the bed; a clear standing reference; head yaw +179° to -179°; deadzone; disabled side-roll; bounded/smoothed side-roll; stable neutral/bed heading while lying; smoothed standing-to-lying transitions; and finite hip/foot coordinates for every posture.

- [ ] **Step 2: Run tests and verify they fail**

Run: `python -m pytest tests/test_geometry.py tests/test_estimator.py -q`
Expected: FAIL because geometry and estimator modules are absent.

- [ ] **Step 3: Implement bed-space transforms and conservative posture estimator**

Use the bed's configured center/heading to rotate world X/Z into bed-local coordinates. Lying requires both a lying-compatible HMD orientation and a plausible height/position relative to the configured bed or floor. Bed support shifts the estimated hip/feet base to the mattress plane (0.45 m by default). Preserve captured neutral/bed heading as the longitudinal body axis while lying; map wrapped HMD yaw delta to roll only, with configurable deadzone/sensitivity. Apply exponential smoothing to body positions and posture transitions. Generate only hip + two feet; keep outputs finite and clamp confidence to [0, 1].

- [ ] **Step 4: Run tests and verify they pass**

Run: `python -m pytest tests/test_geometry.py tests/test_estimator.py -q`
Expected: PASS; in particular, the raised-bed case classifies as lying rather than sitting.

- [ ] **Step 5: Commit**

```bash
git add bodyflow/geometry.py bodyflow/estimator.py tests/test_geometry.py tests/test_estimator.py
git commit -m "add bed-aware body pose estimation"
```

### Task 3: SteamVR pose source and simulator

**Files:**
- Create: `bodyflow/steamvr.py`
- Create: `bodyflow/simulator.py`
- Create: `tests/test_steamvr.py`
- Create: `tests/test_simulator.py`

**Interfaces:**
- `PoseSource` protocol with `start() -> None`, `read_frame() -> TrackingFrame`, and `stop() -> None`.
- `OpenVRPoseSource` implements `PoseSource`; initializes OpenVR in `VRApplication_Utility`, reads all poses with `getDeviceToAbsoluteTrackingPose(TrackingUniverseStanding, 0, poses)`, identifies the HMD and left/right controllers by device class/role, exposes runtime/validity status, and converts position plus the full 3x3 rotation matrix from SteamVR's -Z-forward convention to the estimator's +Z-forward convention.
- `SimulatorPoseSource` implements `PoseSource`, supports named scenarios `standing`, `sitting`, `crouching`, `lying_back`, `lying_left`, `lying_right`, `prone`, and produces deterministic frames for tests/demo.

- [ ] **Step 1: Write failing adapter and simulator tests**

Use a fake OpenVR module to verify HMD/controller role handling, invalid pose propagation, translation extraction from the 3x4 matrix, rotation-matrix conversion and Z-forward reflection, controller disconnection, runtime initialization failure handling, and safe shutdown. Test every simulator scenario for valid deterministic output and controllable timestamps.

- [ ] **Step 2: Run tests and verify they fail**

Run: `python -m pytest tests/test_steamvr.py tests/test_simulator.py -q`
Expected: FAIL because the adapters are not implemented.

- [ ] **Step 3: Implement OpenVR adapter and simulator**

Keep the OpenVR import optional/lazy so simulator mode can launch without SteamVR installed. Use a single owning reader thread in the UI/pipeline; do not initialize or shut down OpenVR repeatedly per frame. If HMD validity is false, return a disconnected/invalid frame.

- [ ] **Step 4: Run tests and verify they pass**

Run: `python -m pytest tests/test_steamvr.py tests/test_simulator.py -q`
Expected: PASS without requiring a physical headset.

- [ ] **Step 5: Commit**

```bash
git add bodyflow/steamvr.py bodyflow/simulator.py tests/test_steamvr.py tests/test_simulator.py
git commit -m "add SteamVR and simulator pose sources"
```

### Task 4: VRChat OSC message builder and guarded sender

**Files:**
- Create: `bodyflow/osc.py`
- Create: `tests/test_osc.py`

**Interfaces:**
- `build_tracker_messages(pose: EstimatedPose) -> list[tuple[str, list[float]]]` returns six messages: position and rotation for IDs 1, 3, and 4.
- `OscSender(host: str, port: int, dry_run: bool = True)` with `send_pose(pose: EstimatedPose, enabled: bool) -> list[tuple[str, list[float]]]` and `close() -> None`.

- [ ] **Step 1: Write failing OSC contract and safety tests**

Assert exact paths `/tracking/trackers/1/position`, `/rotation`, `/3/position`, `/3/rotation`, `/4/position`, `/4/rotation`; each payload is exactly three finite floats; invalid poses produce no messages; disabled sending produces no UDP call; dry-run returns inspectable messages; live mode invokes `SimpleUDPClient.send_message` with exact payloads; invalid host/port is rejected.

- [ ] **Step 2: Run tests and verify they fail**

Run: `python -m pytest tests/test_osc.py -q`
Expected: FAIL because the OSC module is absent.

- [ ] **Step 3: Implement message construction and explicit send gating**

Use `python-osc` `SimpleUDPClient`. Keep dry-run as the default. Do not send head-alignment messages or extra tracker IDs in the first version.

- [ ] **Step 4: Run tests and verify they pass**

Run: `python -m pytest tests/test_osc.py -q`
Expected: PASS, with zero calls to UDP when disabled or when pose validity is false.

- [ ] **Step 5: Commit**

```bash
git add bodyflow/osc.py tests/test_osc.py
git commit -m "add guarded VRChat OSC tracker output"
```

### Task 5: PySide6 desktop interface and live pipeline

**Files:**
- Create: `bodyflow/ui/__init__.py`
- Create: `bodyflow/ui/widgets.py`
- Create: `bodyflow/ui/main_window.py`
- Create: `bodyflow/pipeline.py`
- Create: `main.py`
- Create: `tests/test_pipeline.py`

**Interfaces:**
- `TrackingPipeline(source: PoseSource, estimator: PoseEstimator, sender: OscSender)` with `start()`, `stop()`, `set_osc_enabled(enabled: bool)`, `set_simulator_scenario(name: str)`, and Qt signals `frame_ready(TrackingFrame, EstimatedPose)` and `status_changed(str)`.
- `BodyPreviewWidget` paints a stylized estimated skeleton and posture/confidence indicator.
- `BedMapWidget` paints the top-down bed rectangle and supports dragging the rectangle to move it and dragging a corner to resize it; numeric controls provide width/length/center/heading; buttons capture center and heading from the current HMD pose.
- `MainWindow` provides Dashboard, Calibration, Bed Setup, Lying, and Testing sections with live statuses, default height 173.5 cm, editable body proportions (hip-to-head offset, leg-length ratio, stance width), bed height 45 cm, start/stop, save profile, simulator scenarios, dry-run preview, and explicit OSC enable switch.

- [ ] **Step 1: Write failing pipeline tests**

Verify the pipeline emits estimated frames, selecting simulator scenarios changes posture, invalid frames disable outgoing sends, stop ends the polling loop, and toggling OSC only enables transmission after explicit action. Use fake sources/senders; no Qt display required for the pure pipeline tests.

- [ ] **Step 2: Run tests and verify they fail**

Run: `python -m pytest tests/test_pipeline.py -q`
Expected: FAIL because pipeline module is absent.

- [ ] **Step 3: Implement pipeline, GUI widgets, and theme**

Use PySide6 `QThread`/signals for pose polling and `QTimer` for UI refresh; never mutate widgets from a worker thread. Draw the body preview and bed map with `QPainter`. Keep all live OSC actions user-triggered, with the button clearly reflecting ON/OFF state. When SteamVR is unavailable, show an actionable status and leave simulator mode usable.

- [ ] **Step 4: Run tests and launch the app in offscreen/simulator mode**

Run: `python -m pytest tests/test_pipeline.py -q`
Run: `QT_QPA_PLATFORM=offscreen python main.py --demo --smoke-test` (add a smoke-test exit path that constructs the window, loads the default profile, and exits cleanly).
Expected: PASS and a zero exit code without SteamVR hardware.

- [ ] **Step 5: Commit**

```bash
git add bodyflow/ui bodyflow/pipeline.py main.py tests/test_pipeline.py
git commit -m "add BodyFlow VR desktop interface"
```

### Task 6: User setup guide, Windows launchers, and packaging

**Files:**
- Create: `README.md`
- Create: `run_bodyflow.bat`
- Create: `build_windows.bat`
- Create: `tests/test_readme_config.py`

**Interfaces:**
- `run_bodyflow.bat` creates/uses `.venv`, installs requirements, and launches `main.py`.
- `build_windows.bat` installs build requirements and invokes PyInstaller to produce a Windows folder build.
- README documents SteamVR setup, Quest 2 + SteamLink prerequisites, VRChat OSC enablement, bed calibration, posture testing, live-output precautions, and known accuracy limitations.

- [ ] **Step 1: Write failing documentation/config smoke tests**

Check that README covers all user setup topics, the Windows launcher references the correct entry point, the packaging script declares `main.py`, and profile defaults remain 173.5 cm / 45 cm.

- [ ] **Step 2: Run tests and verify they fail**

Run: `python -m pytest tests/test_readme_config.py -q`
Expected: FAIL because documentation and launchers are absent.

- [ ] **Step 3: Add setup guide and launch/package scripts**

Give copyable commands for `python -m pip install -r requirements.txt` and `python main.py`. Document that SteamVR/OpenVR support must be tested on the user's actual Quest PCVR machine and that webcam/physical-tracker accuracy is not available in this trackerless version.

- [ ] **Step 4: Run full verification**

Run: `python -m pytest -q`
Run: `python -m compileall -q bodyflow main.py`
Run: `QT_QPA_PLATFORM=offscreen python main.py --demo --smoke-test`
Expected: all tests pass, compilation is clean, and simulator-mode GUI smoke test exits 0.

- [ ] **Step 5: Commit**

```bash
git add README.md run_bodyflow.bat build_windows.bat tests/test_readme_config.py
 git commit -m "document and package BodyFlow VR"
```

---
