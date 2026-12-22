# Trackerless Full-Body Skeleton Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a connected, height-calibrated virtual full-body skeleton from Quest HMD and controller poses only, and expose safe virtual tracker output to VRChat.

**Architecture:** Extend the immutable pose models with optional skeleton landmarks and confidence/provenance, then implement a deterministic kinematic estimator using body-scaled segment lengths, two-bone IK, posture priors, and temporal filtering. Keep legacy hip/feet OSC output as the default safe mode; add opt-in eight-point output and a skeleton preview that clearly labels inferred data.

**Tech Stack:** Python 3.11+, dataclasses, existing geometry/estimator modules, PySide6 preview, pytest. No new runtime dependencies.

**Spec:** `docs/superpowers/specs/2026-12-21-trackerless-full-body-skeleton-design.md`

## Global Constraints

- No physical trackers, cameras, infrared, or external sensors are assumed.
- Keep the existing bed-lock behavior and timestamp-aware smoothing.
- Preserve backwards compatibility for old JSON profiles and existing `EstimatedPose` constructors.
- OSC remains loopback-only and disabled unless explicitly enabled.
- Default OSC output remains legacy hip + feet; full eight-point output is opt-in.
- No heavyweight ML runtime or claims of exact hidden-joint tracking.

## Review Focus

- Missing or invalid HMD/controller transforms must produce finite, low-confidence fallback or invalid output, never NaNs.
- A controller teleport/outlier must not stretch an arm beyond its anatomical segment-length limits.
- A crouch, seated pose, or looking up while bed-supported must not change calibrated body scale or break back-lock.
- A legacy profile missing new proportion/output fields must load with stable defaults.
- Stale controller samples must lose confidence and stop anchoring the inferred wrist/elbow.

---

### Task 1: Extend pose and calibration models

**Files:**
- Modify: `models.py`
- Modify: `config.py`
- Test: `test_models.py`
- Test: `test_config.py`

**Interfaces:**
- Add immutable `SkeletonJoint` with `name: str`, `position: Vec3`, `rotation: Euler3`, `confidence: float`, and `source: str`.
- Add defaulted `skeleton: tuple[SkeletonJoint, ...] = ()` and `tracker_poses: tuple[TrackerPose, ...] = ()` to `EstimatedPose`; keep all existing required fields and constructor order unchanged.
- Extend `BodyProportions` with defaults for torso, shoulder width, upper/lower arm, thigh, shin, and foot length ratios.
- Add `osc_tracker_mode: str = "safe"` to `AppConfig`; valid values are `safe` and `extended`.

- [ ] **Step 1: Write failing model/profile tests** for defaulted new fields, legacy `EstimatedPose` construction, old profile migration, serialization round-trip, and invalid ratio/output-mode validation.
- [ ] **Step 2: Run** `pytest -q test_models.py test_config.py` and confirm the new assertions fail.
- [ ] **Step 3: Implement** the model fields and config validation. Keep `from_dict` tolerant of omitted new keys and reject invalid output modes through `validate_config`.
- [ ] **Step 4: Run** `pytest -q test_models.py test_config.py` and confirm pass.
- [ ] **Step 5: Commit** with message `extend skeleton and calibration models`.

### Task 2: Implement constrained full-body kinematics

**Files:**
- Modify: `estimator.py`
- Modify: `geometry.py` only if a reusable vector helper is needed
- Test: `test_estimator.py`
- Test: `test_geometry.py`

**Interfaces:**
- Add pure helper `solve_two_bone(root: Vec3, target: Vec3, upper_length: float, lower_length: float, bend_direction: Vec3) -> tuple[Vec3, Vec3]` returning a clamped joint and reachable target.
- Add an internal skeleton builder called by `PoseEstimator.update`; return ordered `SkeletonJoint` values and `TrackerPose` values for IDs 1-8.
- Preserve current `PoseEstimator.update(frame) -> EstimatedPose` behavior and all existing bed/posture filters.

- [ ] **Step 1: Write failing tests** for two-bone segment lengths, unreachable-target clamping, mirrored left/right arm geometry, calibrated limb proportions, controller-anchored wrists, and finite full skeleton output.
- [ ] **Step 2: Run** `pytest -q test_estimator.py test_geometry.py` and confirm new tests fail.
- [ ] **Step 3: Implement** deterministic vector-based two-bone IK; clamp targets to reachable annuli, select stable bend planes, and scale segment lengths from configured height/proportions. Build head/neck/torso/pelvis/arms/legs/feet; use controllers as wrist anchors only when valid.
- [ ] **Step 4: Add confidence/provenance**: HMD/controller anchors receive stronger confidence; inferred joints receive posture-prior confidence; missing/stale controllers decay confidence and fall back to bounded rest/reach poses.
- [ ] **Step 5: Run** focused estimator/geometry tests and all pre-existing bed-lock and smoothing tests.
- [ ] **Step 6: Commit** with message `estimate constrained virtual full body`.

### Task 3: Add safe and extended OSC tracker modes

**Files:**
- Modify: `osc.py`
- Modify: `pipeline.py` only if mode must be passed explicitly
- Test: `test_osc.py`
- Test: `test_pipeline.py`

**Interfaces:**
- Keep `build_tracker_messages(pose: EstimatedPose)` callable with its existing one-argument signature; select output from `pose.tracker_poses` and a mode carried by the pose or use a backwards-compatible optional mode parameter `mode: str = "safe"`.
- Map tracker IDs exactly: 1 hip, 2 chest, 3/4 feet, 5/6 knees, 7/8 elbows.

- [ ] **Step 1: Write failing OSC tests** proving safe mode emits only IDs 1, 3, 4 and extended mode emits available IDs 1-8, while invalid/non-finite landmarks are omitted without invalidating unrelated valid points.
- [ ] **Step 2: Run** `pytest -q test_osc.py test_pipeline.py` and confirm new assertions fail.
- [ ] **Step 3: Implement** mode-aware serialization and preserve localhost/explicit-enable safeguards.
- [ ] **Step 4: Run** OSC and pipeline tests, including no output when disabled or pose invalid.
- [ ] **Step 5: Commit** with message `add opt-in extended virtual tracker output`.

### Task 4: Upgrade preview and simulator

**Files:**
- Modify: `widgets.py`
- Modify: `main_window.py`
- Modify: `simulator.py`
- Test: `test_simulator.py`
- Test: `test_ui_layout_structure.py`

**Interfaces:**
- `BodyPreviewWidget.set_pose(frame, pose)` remains unchanged.
- Add a preview renderer for named skeleton joints and bone links; render inferred joints distinctly from HMD/controller-anchored joints.
- Keep current simulator scenario names and add missing-controller/moving-controller test helpers without changing the existing public scenario API.

- [ ] **Step 1: Write failing simulator/UI structure tests** for complete skeleton preview data, missing-controller confidence reduction, and explicit estimated/virtual labeling.
- [ ] **Step 2: Run** `pytest -q test_simulator.py test_ui_layout_structure.py` and confirm new assertions fail.
- [ ] **Step 3: Implement** connected skeleton drawing, anchor/inference legend, confidence indicator, and simulator input variants.
- [ ] **Step 4: Run** focused simulator/UI tests; verify UI module compiles even when Qt tests are skipped due to missing PySide6.
- [ ] **Step 5: Commit** with message `show virtual skeleton and estimation confidence`.

### Task 5: Documentation and full verification

**Files:**
- Modify: `README.md`
- Modify: `vr-full-body-pose-estimation.md`
- Test: all existing root `test_*.py` tests

- [ ] **Step 1: Document** no-sensor limitations, height calibration, virtual landmark mapping, safe versus extended OSC modes, confidence meaning, and troubleshooting.
- [ ] **Step 2: Run** `pytest -q`.
- [ ] **Step 3: Run** `python -m compileall -q .`.
- [ ] **Step 4: Inspect** the final diff for bed-lock regressions, backwards compatibility, inaccurate "real tracking" wording, and accidental OSC mode default changes.
- [ ] **Step 5: Commit** with message `document trackerless full body estimation`.

## Execution Notes

- Work on `feature/trackerless-full-body-skeleton`; do not commit directly to `main`.
- Use test-first development for each behavior.
- Do not claim real-device accuracy without a Quest/SteamVR/VRChat hardware test.
- After verification, open a pull request against `main` and report test results and limitations.
