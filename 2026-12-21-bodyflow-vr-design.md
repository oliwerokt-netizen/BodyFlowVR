# BodyFlow VR Design

## Intent

Build a Windows desktop companion for the user's Quest 2 PCVR setup (SteamLink + SteamVR) that estimates body tracking without physical trackers and sends supported tracker poses to VRChat over OSC. The main differentiator is lying-down estimation that understands a raised bed, smooth transitions between postures, and a configurable head-turn-to-side-roll behavior.

## User profile and initial calibration

- Headset: Meta Quest 2 connected to PCVR through SteamLink and SteamVR.
- Body height: default to the explicitly supplied metric value, 173.5 cm. The accompanying "5 ft 9 in" description is approximately 175.3 cm, so the profile must make height editable and must not silently reconcile the two values.
- Body proportions: editable hip-to-head offset, leg-length ratio, and stance width ratio, with conservative defaults scaled from the profile height.
- Bed surface height: 45 cm above the floor.
- Bed width, length, center, and heading: not yet known; editable in the app. No dimensions are assumed.

## Goals

1. Read HMD and controller poses from SteamVR when available.
2. Provide a desktop UI with a dark, polished purple/cyan visual style, live tracking status, an estimated pose preview, calibration settings, bed outline editor, and test controls.
3. Estimate standing, sitting, crouching, lying on the back, lying on either side, and prone/face-down states, with smoothing and explicit confidence/diagnostic indicators.
4. Model the user's bed as an editable top-down rectangle with configurable dimensions, center, heading, and floor-relative height. Default height is 0.45 m.
5. When the user is inside the bed footprint, use the mattress surface as the lying support plane so a 45 cm mattress is not mistaken for a seated/floor-level pose.
6. Support a configurable head-yaw-to-body-roll mapping while lying down, with deadzone, sensitivity, smoothing, and a neutral-heading recalibration action.
7. Estimate a conservative set of virtual trackers (initially hip and two feet) and transmit them to VRChat with OSC over loopback UDP.
8. Allow unlimited preview/testing sessions, start/stop control, calibration profile save/load, and a simulator mode when SteamVR is unavailable.
9. Keep OSC transmission disabled until the user explicitly enables it; never send stale or invalid poses.

## Non-goals and anti-goals

- The app does not create physical trackers or claim sensor-grade accuracy.
- It cannot directly measure legs, hips, or torso using only the HMD and hand controllers. Those positions are estimates inferred from a simplified body model, user height, headset/controller motion, posture, and calibration.
- It will not depend on GoGo Loco. GoGo Loco remains an optional avatar animation system inside VRChat; it is not treated as a tracker input.
- No webcam/computer-vision subsystem in the first version.
- No SteamVR virtual hardware driver or invented tracker hardware in the first version; direct VRChat OSC is the output path.
- No automatic claim of exact body pose from head yaw alone. Head-turn-to-side-roll is a configurable heuristic because head yaw can also mean simply looking around.

## Approaches considered

### A. Headset/controller estimation with direct VRChat OSC (chosen)

Read HMD and controller poses from SteamVR, classify posture, estimate hip/feet using configurable anthropometric proportions and a bed-aware support plane, then send `/tracking/trackers/{id}/position` and `/rotation` messages to VRChat. Start conservatively with hip and feet. This best matches the user's existing PCVR setup and avoids a camera or driver install.

### B. Camera-assisted estimation

Use a webcam alongside the headset to infer additional body points. Potentially better leg information, but it requires a clear camera view and is poorly suited to lying in bed. Deferred.

### C. SteamVR virtual tracker driver

Expose estimated poses as virtual SteamVR devices, then allow VRChat to use the SteamVR tracker pipeline. This adds a native driver installation and maintenance burden without being necessary for VRChat's documented OSC tracker input. Deferred.

## Architecture

- **Desktop UI:** Python + PySide6. Main window uses a dark custom theme and sections for Dashboard, Calibration, Bed Setup, and Testing.
- **SteamVR input:** `openvr` Python bindings, polled in a worker thread. HMD and left/right controller transforms are normalized into a single internal coordinate representation. If the runtime is unavailable, the UI remains usable in simulator mode.
- **Pose estimation:** pure Python module with deterministic functions for posture classification, bed-volume checks, smoothing, side-roll mapping, and approximate hip/foot positions. Keep the estimator independent of OpenVR and OSC for unit testing.
- **VRChat output:** `python-osc` UDP client targeting 127.0.0.1:9000 by default. OSC tracker positions are metres in Unity-style, left-handed world space (+Y up); each position and euler rotation is three floats. Initial tracker IDs: 1 hip, 3 left foot, 4 right foot. Send only these initially, because VRChat's OSC tracker documentation warns that fewer accurate trackers can behave better than more inaccurate trackers.
- **Configuration:** JSON profile containing height, body proportions, bed geometry, thresholds, smoothing, side-roll mapping, and OSC settings. Default profile is seeded with 1.735 m height and 0.45 m bed height.
- **Testing:** pytest unit tests for geometry, posture classification, pose generation, OSC packet/address construction, profile persistence, and simulator behavior. Hardware smoke tests are documented separately because SteamVR/Quest hardware is not available in a generic build environment.

## Coordinate and behavior constraints

- VRChat OSC tracker endpoint paths are `/tracking/trackers/1/position`, `/rotation`, etc. Each endpoint accepts three float values. Position is world-space in metres; +Y is up. Angles are Euler degrees. Tracker numbers map to hip, chest, feet, knees, and elbows as defined by VRChat.
- OpenVR/SteamVR coordinates must be transformed into VRChat's left-handed coordinate convention and verified with tests plus an in-app alignment calibration before live output.
- Bed height is measured from the floor. If the headset is inside the configured bed rectangle and the pose indicates lying, the estimator uses `bed.height_m` as the base surface, not y=0.
- The user can set bed center from the current HMD position, set bed heading from current headset yaw, and refine width/length/center/heading numerically or with drag controls.
- Side roll is driven by relative HMD yaw from a captured neutral heading while in a lying state, gated by configurable thresholds and smoothed over time. Do not apply it while standing/sitting. While lying, preserve the calibrated neutral/bed heading as the body’s longitudinal direction rather than deriving body direction from a near-vertical head-forward vector.
- Output positions should be rate-limited to a configurable update rate (default 30 Hz), and invalid/inactive SteamVR samples should stop output rather than reuse stale poses.

## UI outline

- **Dashboard:** SteamVR status, Quest/HMD/controller status, VRChat OSC destination, connection/test status, current posture, confidence, and a live top/front body visualization.
- **Calibration:** height in cm; standing reference capture; neutral-heading capture; body proportions (hip-to-head offset, leg-length ratio, stance width); smoothing controls.
- **Bed Setup:** top-down rectangle; width/length; floor-to-mattress height; center X/Z; heading; buttons to set center and heading from the current headset pose.
- **Lying:** enable head-turn-to-side-roll; deadzone; sensitivity; smoothing; side-roll preview.
- **Testing:** simulator scenarios for stand/sit/crouch/supine/left side/right side/prone; start/stop live estimator; unlimited test duration; optional OSC dry-run vs send-live.

## Security, privacy, and safety

- All OSC output is restricted to loopback (127.0.0.1/localhost) and defaults to 127.0.0.1:9000. Do not send poses to other machines or internet services.
- Clearly show when live OSC is enabled and provide a stop button that immediately disables sending.
- Do not persist live motion history; save only calibration/profile settings.
- The preview must label estimates as estimates and show when SteamVR tracking is invalid.

## Acceptance criteria

1. App launches on Windows with no headset and simulator mode available.
2. User profile defaults to 173.5 cm and 45 cm bed height, both editable.
3. Bed rectangle and geometry persist after restart.
4. Unit tests cover the raised-bed case, including a lying HMD at approximately 0.60 m above floor being classified as lying when orientation/bed footprint support it, not automatically sitting solely because its height is above floor.
5. Turning the head while lying smoothly changes the side-roll estimate; disabling the feature prevents yaw-driven body roll.
6. Standing and lying transitions are smoothed, with no sudden pose jumps from single-sample noise.
7. OSC dry-run produces the correct documented address paths and exactly three float arguments per tracker position/rotation message.
8. Live output defaults off, can be explicitly started/stopped, and stops when the SteamVR pose becomes invalid.
9. User can run repeated tests without a fixed duration limit.
10. README includes setup, VRChat OSC enablement, SteamVR connection, calibration steps, known limitations, and troubleshooting.
