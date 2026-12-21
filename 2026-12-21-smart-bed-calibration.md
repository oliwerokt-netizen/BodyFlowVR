# Smart Bed Calibration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Add a one-button HMD-anchored bed placement tool, live SteamVR playspace/headset overlay, and configurable head-height lying corridor.

**Architecture:** Extend the immutable bed profile and posture classifier, then add a small bed-placement geometry helper. Extend the existing OpenVR pose source with a read-only Chaperone query and render its boundary/headset marker in the existing Qt BedMapWidget; no additional runtime or tracking driver is introduced.

**Tech Stack:** Python 3.11+, dataclasses, pytest, PySide6, pyopenvr/OpenVR.

**Spec:** `docs/superpowers/specs/2026-12-21-smart-bed-calibration-design.md`

## Global Constraints
- Preserve compatibility with existing profile JSON files.
- Bed height is measured from the SteamVR standing floor in metres.
- Head-height limit is an absolute HMD Y coordinate from that same floor.
- Chaperone and headset overlay coordinates must both reflect OpenVR Z into BodyFlow +Z.
- Do not modify SteamVR Chaperone settings or change OSC safety defaults.

## Review Focus
- Old profiles omit the new height limit and must still load as 0.60 m.
- A headset hovering just above the head-height threshold must not flicker between lying and sitting.
- Leaving the bed footprint must clear the lying latch even when the headset remains below the release height.
- Chaperone data may be unavailable before SteamVR calibration completes; bed editing must remain usable.
- A captured bed must put the current headset at the head/pillow edge, not the bed center.

---

### Task 1: Profile and validation for the bed head-height limit

**Files:**
- Modify: `bodyflow/models.py`
- Modify: `bodyflow/config.py`
- Test: `tests/test_models.py`
- Test: `tests/test_config.py`

**Interfaces:**
- Produces `BedConfig.head_height_limit_m: float = 0.60` (metres above floor).

- [x] Write tests for the 0.60 m default, JSON round-trip, old profile compatibility, valid 0.50 m threshold with 0.45 m mattress, and invalid threshold below mattress / outside 0.20–2.00 m.
- [x] Run focused tests and confirm they fail for the missing field/validation.
- [x] Add field, parsing default, and validation rules.
- [x] Run focused tests and full suite.

### Task 2: Bed corridor posture classification and hysteresis

**Files:**
- Modify: `bodyflow/estimator.py`
- Test: `tests/test_estimator.py`

**Interfaces:**
- `classify_posture(frame, config, standing_hmd_height_m, bed_lie_latched=False)` retains its current return tuple.
- `PoseEstimator` owns and resets the bed-lying latch.

- [x] Test that HMD at 0.47 m inside a 0.45 m bed with a 0.50 m limit is `lying_back` even with a mild upward pitch (e.g. 25°).
- [x] Test that an HMD above the limit is not bed-supported on first entry.
- [x] Test that a latched bed-lying pose releases only above limit + 0.04 m, while remaining in the bed footprint.
- [x] Test that leaving the expanded bed movement zone clears the latch immediately.
- [x] Run focused tests and confirm RED.
- [x] Implement corridor classification and release hysteresis in the estimator.
- [x] Run focused tests and full suite.

### Task 3: Head-end anchored bed placement geometry

**Files:**
- Modify: `bodyflow/geometry.py`
- Test: `tests/test_geometry.py`

**Interfaces:**
- Add `place_bed_from_headset(bed, hmd_x_m, hmd_z_m, heading_deg, default_width_m=1.0, default_length_m=2.0) -> BedConfig`.

- [x] Test that current HMD X/Z is on the bed's head-edge midpoint after placement.
- [x] Test heading 0° and 90° offsets and default dimensions when width/length are unset.
- [x] Test that existing dimensions are retained and invalid/non-finite inputs are rejected.
- [x] Run focused tests and confirm RED.
- [x] Implement the pure geometry helper.
- [x] Run focused tests and full suite.

### Task 4: SteamVR Chaperone boundary source

**Files:**
- Modify: `bodyflow/steamvr.py`
- Test: `tests/test_steamvr.py`

**Interfaces:**
- Add `OpenVRPoseSource.get_play_area_bounds() -> tuple[tuple[float, float], ...]` in BodyFlow X/Z coordinates.

- [x] Test extraction of four HmdQuad_t-style corners and Z reflection.
- [x] Test unavailable/malformed Chaperone data returns an empty tuple without marking HMD tracking disconnected.
- [x] Run focused tests and confirm RED.
- [x] Add a read-only `VRChaperone().getPlayAreaRect()` accessor with defensive validation.
- [x] Run focused tests and full suite.

### Task 5: Bed map overlay and simplified controls

**Files:**
- Modify: `bodyflow/ui/widgets.py`
- Modify: `bodyflow/ui/main_window.py`
- Test: `tests/test_ui_layout_structure.py`

**Interfaces:**
- `BedMapWidget.set_play_area_bounds(points)` and `set_headset_position(position, heading_deg)` update the overlay.
- Add `head_height_limit_input`, a cm-based spin control.
- Add `set_bed_here_button` connected to `_place_bed_here`.

- [x] Test UI source has the head-height limit input, bed placement action, Chaperone boundary label, and live headset overlay wiring.
- [x] Run focused tests and confirm RED.
- [x] Draw boundary and live headset marker in the bed map; add a rotation handle while preserving drag-to-move and corner resizing.
- [x] Add "Set bed here" using `place_bed_from_headset`; update controls and estimator; show helpful status when no valid HMD sample exists.
- [x] Add head-height limit load/save/apply wiring and update the bed setup instructions.
- [x] Run focused tests and full suite. If Qt is available, run offscreen widget smoke tests; otherwise record the Qt runtime check as unavailable.

### Task 6: Documentation and package

**Files:**
- Modify: `README.md`
- Create: `SMART_BED_SETUP.txt`

- [x] Document quick setup, the 45 cm mattress / 50 cm head-limit example, boundary overlay behavior, and fallback when Chaperone bounds are unavailable.
- [x] Run full pytest suite, `python -m compileall -q bodyflow main.py`, and `git diff --check` when a Git worktree exists (the supplied ZIP extraction may not contain Git metadata).
- [x] Produce a new ZIP preserving existing launcher/dependencies and tests.


## Execution Notes
- Implementation completed in the extracted BodyFlow VR UI-fix project supplied in this conversation. The extracted project has no Git metadata, and the connected GitHub account exposes no accessible repository, so the change is delivered as a local ZIP rather than a GitHub branch or PR.
- Final headless verification: 96 tests passed, 1 Qt window test skipped because PySide6 is not installed in the build container. Python source compilation and whitespace checks passed.
- Final review: self-review (no subagent dispatch tool available). Real SteamVR/Quest UI interaction still requires confirmation on the user's Windows PC.
