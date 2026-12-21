# Implementation Plan: Back-Locked Bed Mode and Estimation

## Task 1 — Bed mode regression tests

- [x] Add parameterized regression tests for head pitch/yaw/roll variation inside the bed corridor. Assert `lying_back`, zero side roll, and bed-aligned yaw.
- [x] Move generic head-turn-to-side-roll tests outside the bed footprint so they continue testing non-bed floor lying rather than the new bed lock.
- [x] Add bed body-length tests for torso/leg proportions and a fast-versus-slow position-filter test.
- [x] Run the focused estimator tests and confirm they fail for the expected behavior gaps.

## Task 2 — Bed-supported back lock

- [x] Make bed corridor classification return `lying_back` before any pitch-based prone/floor-lie decision.
- [x] While bed support is active, clear side roll immediately and use the calibrated bed heading regardless of current HMD yaw/pitch/roll.
- [x] Preserve the current hysteresis and immediate expanded-zone exit.
- [x] Run focused tests and then the full suite.

## Task 3 — Kinematic proportions and adaptive smoothing

- [x] Place the lying hip using `hip_from_head_ratio` and feet using `hip_from_head_ratio + leg_length_ratio`.
- [x] Keep mattress-support offsets and heading transforms finite and consistent.
- [x] Add timestamp-aware 1€ filtering for tracker positions and body yaw/roll, clearing filter state on invalid input.
- [x] Add two-frame posture stabilization while keeping bed back-lock immediate.
- [x] Add bed-edge movement tolerance and larger post-engagement height hysteresis.
- [x] Run estimator, pipeline, geometry, and OSC tests.

## Task 4 — Research and delivery

- [x] Add a research note comparing sparse-input neural pose models, RGB-D/camera fusion, and extra IMU/body tracker inputs.
- [x] Update README with the new bed-lock behavior and honest accuracy/limitations guidance.
- [x] Run the complete test suite and compile check.
- [x] Package the updated source ZIP and verify archive integrity.
