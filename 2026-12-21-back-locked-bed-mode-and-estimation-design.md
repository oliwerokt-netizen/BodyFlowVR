# Back-Locked Bed Mode and Research-Informed Estimation

## Intent

When the headset is inside the calibrated bed footprint and below the configured head-height limit, BodyFlow must always emit a lying-on-the-back estimate. Head pitch, roll, and yaw must not turn this bed-supported mode into prone or side-lying. The avatar's estimated body direction must follow the calibrated bed direction.

The general trackerless estimator should also produce more plausible hip and foot locations using the user's measured body proportions and should trade filtering smoothness for responsiveness as movement speed changes.

## Goals

- Make the bed head-height corridor an orientation-independent back-lying lock.
- Add a 20 cm spatial movement allowance around the calibrated bed rectangle and an 18 cm release-height buffer after the bed lock engages, so natural pillow/neck movement cannot switch posture.
- Place hip and feet using calibrated torso/leg proportions and the bed's saved heading.
- Reduce low-speed jitter without excessive lag during fast movement.
- Preserve the current Quest 2 + SteamVR + VRChat OSC workflow, profile compatibility, and three-point output.
- Document what current full-body estimation research supports and what extra sensing would be required for a materially more accurate estimator.

## Non-goals

- Claim measured full-body tracking from only the HMD and controllers.
- Add a large neural-network runtime or downloadable motion-capture/body-model assets to this lightweight app.
- Fabricate knee, chest, or elbow trackers and send them to VRChat when their absolute positions are not observed accurately.
- Change the current OSC security restrictions or enable live OSC by default.

## Approaches considered

1. **Bed lock plus deterministic kinematic improvements (chosen).** Reuse the calibrated bed geometry, body proportions, existing HMD/controllers, and small temporal filter changes. This is lightweight, testable, and directly solves the requested bed behavior.
2. **Integrate a learned sparse-input poser immediately.** AvatarPoser, HMD-Poser, and related systems require pretrained weights, compatible body-model assets, dataset/model licensing review, tensor runtimes, and a matching input representation. The current app has no model inference layer or packaged weights, so a rushed integration would be fragile and would not guarantee gains on this user's hardware.
3. **Add camera/IMU/body-tracker fusion.** This has the highest potential accuracy because it observes more of the body, but it requires extra hardware, calibration, and a new sensor pipeline. Keep this as a future optional extension.

## Design

The calibrated bed corridor takes priority over all head-orientation heuristics. Entry uses the configured maximum HMD height and a 20 cm expanded rectangle. Once active, a further 18 cm vertical release margin allows normal upward pillow/head pivot. While active, posture is `lying_back`, the roll target is zero, and the body yaw target is the bed heading. Head movement can continue to move the head anchor but cannot rotate the body into prone or side-lying. Leaving the expanded rectangle or exceeding the release height clears the latch.

For bed-supported tracker placement, use the calibrated HMD location as the head anchor. Place the hip at `height_m * hip_from_head_ratio` along the bed's head-to-foot axis. Place the feet at `(hip_from_head_ratio + leg_length_ratio) * height_m` along that same axis. Use the mattress top as the support plane with conservative offsets above it.

Use a timestamp-aware One Euro filter for each tracker position axis and body yaw/roll. The derivative is low-pass filtered; its magnitude increases the signal cutoff during faster motion. The existing smoothing slider maps to the minimum cutoff, preserving saved-profile meaning. Use shortest-path angular filtering across ±180 degrees. Non-finite or non-increasing timestamps use a safe update-rate fallback. Require two consistent non-bed posture samples before changing the displayed posture; the bed lock remains immediate.

Continue sending only hip and feet to VRChat. The VRChat OSC tracker documentation warns that more trackers are not always better and that additional points should only be sent when their absolute positions are accurate.

## Acceptance criteria

- Any valid HMD pose inside the expanded bed movement zone and head-height corridor becomes `lying_back`, including looking forward, down, up, or turning the head.
- Bed-supported body rotation remains aligned with the calibrated bed heading and has no head-driven side roll.
- Normal HMD movement within 20 cm of the bed outline and up to 18 cm above the entry height does not release the bed lock; moving beyond that expanded zone clears it.
- Hip-to-head and foot-to-head distances respond correctly to the calibrated body proportions.
- Fast HMD movement is followed more quickly than slow movement, while repeated stationary samples remain smoothed; body yaw and roll also transition smoothly, and angular wraparound never takes the long path.
- One-frame posture changes do not flicker the output; the bed lock remains immediate.
- Existing profiles continue loading and saving without schema changes.
- Full suite passes; simulator and OSC safety behavior remains unchanged.
