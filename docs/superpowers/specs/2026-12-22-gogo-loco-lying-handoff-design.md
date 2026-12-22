# GoGo Loco lying handoff — design

**Date:** 2026-12-22

## Intent

When BodyFlow detects a lying posture, stop synthesizing lower-body joint positions and stop asking VRChat to solve against invented leg trackers. Keep a single smooth hip anchor; let the user's GoGo Loco Laydown animation provide the final body pose.

## Goals

- Preserve normal standing, sitting and crouching estimation and OSC output.
- In every lying posture (back, left, right and prone), create no estimated hip-side, knee, ankle, foot or toe joints.
- Emit only VRChat tracker ID 1 (hip) in both Safe and Extended modes while lying.
- Ease the hip's vertical coordinate between upright and lying targets over 0.40 seconds; keep horizontal coordinates responsive to the current HMD-derived position.
- Keep existing pose-model foot fields as inert compatibility placeholders that mirror the hip; never send them while lying.
- Keep GoGo Loco under user control: the user selects Laydown through the avatar's Action Menu.

## Non-goals and constraints

- No camera, IR input, external trackers, avatar menu automation, or new dependency.
- Do not change sitting/crouching algorithms or upright tracker modes.
- Do not claim that one hip-only OSC tracker replaces true full-body tracking. The animation supplies the visual lower-body pose.
- Keep changes on `feature/trackerless-full-body-skeleton`; do not merge or modify `main`.

## Approaches considered

1. **Continue full lying IK:** rejected because estimated knees/feet can fight the authored avatar animation and create stretching.
2. **Hip plus estimated feet:** rejected because the feet remain guessed positions and can still compete with the avatar's laydown pose.
3. **Hip-only smooth handoff (chosen):** BodyFlow keeps its torso-derived hip anchor, eases its vertical height over 0.40 seconds, suppresses lying lower-body joints and trackers, and lets GoGo Loco own the final laydown. This directly matches the user's request and removes the uncertain lower-body targets.

## Behavior

- Lying estimation uses configured hip-from-head torso proportion and existing support-plane/bed-height logic only.
- Lying `EstimatedPose.tracker_poses` contains only ID 1. The legacy `left_foot` and `right_foot` fields mirror the hip solely for API compatibility.
- Lying skeleton preview keeps head, torso, shoulders and arms, but omits left/right hip joints, knees, ankles, feet and toes.
- Lying hip tracker rotation preserves heading but sends no inferred side-roll component, so the authored animation is not opposed by a guessed roll.
- On transitions between upright and lying posture families, the horizontal hip anchor re-seeds from current HMD geometry and the vertical coordinate follows a 0.40-second smoothstep transition. Existing adaptive smoothing remains in use for ordinary motion.
- OSC Safe and Extended modes both emit only ID 1 while lying. Existing upright behavior is unchanged.
- The user manually selects GoGo Loco Laydown from the avatar Action Menu.

## Verification

Regression tests cover omission of lower-body joints, inert compatibility foot fields, hip-only OSC in both modes, independence from leg-length settings, preservation of bed torso positioning, and monotonic smooth hip-height transition. Run the full pytest suite and compileall in GitHub Actions. A physical Quest 2/SteamVR/VRChat session remains necessary to validate the avatar-specific handoff.
