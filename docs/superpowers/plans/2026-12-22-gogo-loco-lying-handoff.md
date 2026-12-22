# GoGo Loco lying handoff — implementation plan

> **For agentic workers:** execute tasks in order using the existing feature branch. Tests already landed in the preceding test-only commit and their expected failures were observed in GitHub Actions.

**Goal:** Replace BodyFlow's lying full-body estimates with a smooth hip-only handoff to GoGo Loco.

**Architecture:** Keep the existing HMD posture classifier and support-plane logic. For lying poses, the estimator emits a torso-derived hip only, omits estimated leg joints, and smoothly interpolates hip height over 0.40 seconds. OSC sends only tracker ID 1 while lying in both modes.

**Tech Stack:** Python 3.11+, pytest, GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-12-22-gogo-loco-lying-handoff-design.md`

## Global Constraints

- Do not add hardware requirements or dependencies.
- Preserve sitting/crouching and upright tracker behavior.
- Do not invent lower-body joints or tracker targets while lying.
- Keep `main` untouched; use `feature/trackerless-full-body-skeleton`.

## Review Focus

- Transition across standing/lying boundary: horizontal hip anchor must follow current HMD coordinates while vertical height eases; covered by `test_standing_to_lying_transition_smooths_hip_position` and `test_entering_lying_resets_old_upright_position_smoothing`.
- Bed-supported lying and configured leg-proportion variation: covered by `test_raised_bed_tracker_feet_use_mattress_support_height`, `test_lying_pose_does_not_estimate_foot_reach_from_leg_proportions`, and `test_bed_lying_pose_uses_torso_proportion_without_estimating_legs`.
- Preview code must tolerate absent leg joints: full UI/test suite.
- Safe and Extended OSC while lying: `test_lying_osc_only_emits_hip`.
- Upright and sitting/crouching behavior must remain stable: existing estimator and OSC tests.

## Task 1: Estimator and OSC handoff

**Files:**
- Modify: `bodyflow/estimator.py`
- Modify: `bodyflow/osc.py`
- Test: `tests/test_estimator.py`
- Test: `tests/test_virtual_skeleton.py`

**Interfaces:**
- Input remains `TrackingFrame` built from HMD/controllers.
- Output remains `EstimatedPose`; its compatibility foot fields mirror hip while lying, and its `tracker_poses` contains only `TrackerPose(1, ...)`.
- OSC output remains `/tracking/trackers/{id}/{position|rotation}`; lying emits ID 1 only.

- [x] **Step 1: Write the failing tests.** Already committed in `2d14badfeb5e995f109509c885199a90fdac91b8`.
- [x] **Step 2: Verify RED.** GitHub Actions run `50942374033` showed 7 expected failures and 123 passes, including missing lower-body omission, extra foot tracker IDs, and missing hip easing.
- [ ] **Step 3: Implement hip-only lying estimator.** Use the torso ratio/support plane for hip; mirror compatibility foot fields to hip; do not calculate lower-body IK/joints while lying.
- [ ] **Step 4: Add 0.40-second vertical smoothstep transition.** Keep horizontal coordinates seeded from current HMD geometry; keep the existing adaptive filter for subsequent movement.
- [ ] **Step 5: Make Safe and Extended OSC emit only hip while lying.**
- [ ] **Step 6: Run full pytest and compileall.** Expected: all tests pass, package compiles.
- [ ] **Step 7: Commit the implementation on the feature branch.**

## Task 2: User-facing documentation

**Files:**
- Modify: `README.md`

- [ ] Clarify upright estimation vs. GoGo Loco-owned lower-body pose while lying.
- [ ] Explain that the user selects Laydown from the avatar Action Menu.
- [ ] Document hip-only OSC for both Safe and Extended modes while lying; clarify that sitting/crouching remains unchanged.
