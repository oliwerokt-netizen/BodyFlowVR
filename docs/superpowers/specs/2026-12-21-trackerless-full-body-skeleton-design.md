# Trackerless Full-Body Skeleton Design

**Date:** 2026-12-21  
**Status:** Proposed for review  
**Target branch:** `feature/trackerless-full-body-skeleton`

## Goal

Upgrade BodyFlow VR from three estimated OSC points to a connected, anatomically constrained virtual skeleton driven only by Quest/SteamVR headset and controller poses. No physical trackers, cameras, infrared sensors, or external body sensors are assumed.

## Product promise and limits

BodyFlow creates *virtual trackers*, not physical measurements. The HMD and controllers are observed inputs; pelvis, chest, knees, elbows, feet, and other hidden joints are inferred. Their exact positions are not observable from three tracked devices, so the app must expose confidence/diagnostics and avoid describing estimates as real tracking. Do not invent motion when inputs are missing or stale.

## Inputs and outputs

- Inputs: timestamped HMD transform; optional left/right controller transforms; configured height and body proportions; existing bed calibration and posture logic.
- Virtual skeleton: head/neck, shoulders, chest, pelvis, elbows, wrists/hands, hips, knees, ankles, and feet. Keep the eight VRChat OSC body landmarks: 1 hip/waist, 2 chest, 3/4 feet, 5/6 knees, 7/8 elbows.
- Each landmark carries position, rotation, confidence, and provenance (HMD/controller anchored or inferred).
- Preserve the existing `EstimatedPose` fields and constructor compatibility by adding optional/defaulted fields.
- OSC output supports a safe mode (legacy hip + feet) and extended mode (up to all eight landmarks). Default to safe mode until calibration is complete; preview can show the full skeleton regardless. Never send non-finite or invalid points.

## Estimation approach

1. Scale segment lengths from a stable standing height calibration, not from every live HMD height sample. Use configurable ratios for pelvis offset, torso, shoulder width, upper/lower arms, thigh, shin, and foot.
2. Derive body root translation and yaw from the HMD and stable body-frame assumptions. HMD pitch/roll should influence head/torso pose but must not independently collapse the pelvis or alter body scale.
3. Use controller positions as hard/strong hand anchors when valid. Solve connected arm segments with two-bone inverse kinematics and bend-plane preferences. Infer elbow positions rather than placing them at arbitrary midpoints.
4. Infer pelvis/chest/legs from posture, calibrated proportions, controller reach, and temporal continuity. Use constrained two-bone leg geometry and a stable stance prior. Bed support/back-lock behavior remains authoritative for supported lying-back posture.
5. Apply timestamp-aware smoothing and confidence decay. On missing/stale controllers, reduce confidence and use a conservative anatomical prior; do not keep stale anchors indefinitely.
6. Apply joint-angle, segment-length, floor, and self-intersection sanity constraints where the current pose representation supports them. Avoid adding heavyweight ML dependencies or claiming learned/perfect anatomy.

## Calibration and user control

- Existing height field remains authoritative; standing capture updates it only from a stable standing sample.
- Provide body proportion defaults and allow safe overrides; validate all ratios.
- Height must not change during crouching, sitting, looking up, or lying down.
- Calibration status and confidence should be visible in the preview/diagnostics.

## UI and simulator

- Extend the body preview to draw connected bones and all virtual tracker landmarks, visually distinguishing tracked anchors from inferred joints.
- Show a clear "estimated / virtual" label and confidence.
- Extend simulator scenarios to exercise standing, crouching, sitting, lying back/side, prone, missing controller, and moving controller inputs.
- Keep existing bed setup, bed lock, and smoothing behavior.

## Compatibility and safety

- Existing saved JSON profiles must load with defaults for newly added fields.
- Existing code constructing `EstimatedPose` must continue to work.
- OSC remains loopback-only and explicitly opt-in. Safe mode remains the default; extended output is a user-selected option after calibration.
- No real tracker discovery or tracker-role configuration is needed because the target setup has no physical trackers.

## Acceptance criteria

- A valid HMD frame yields a complete, connected virtual skeleton with finite coordinates.
- Controller anchors move corresponding hands and elbows smoothly and preserve plausible arm segment lengths.
- Changing configured height scales body segments proportionally; live crouching/looking/lying does not rescale the skeleton.
- Joint constraints keep limb lengths within configured tolerances and prevent impossible geometry.
- Confidence decreases when controllers disappear or samples become stale.
- Legacy OSC mode still emits IDs 1, 3, and 4; extended mode can emit IDs 1 through 8, with invalid points omitted safely.
- Preview distinguishes observed inputs from inferred points.
- Existing bed-lock, configuration, pipeline, and OSC tests remain passing; new tests cover IK, scale, confidence, simulator, and output modes.
