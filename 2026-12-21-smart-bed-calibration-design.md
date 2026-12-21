# Smart Bed Calibration Design

## Intent
Make bed calibration easier for the Quest 2/SteamVR user: place the bed at the real pillow/head position with one button, see the real SteamVR playspace boundary and live headset marker, and specify a head-height ceiling that makes the bed region classify as lying.

## Goals
- Preserve all existing profile fields and defaults when loading older profiles.
- Add a configurable absolute headset-height limit above the SteamVR floor. Example: mattress 0.45 m, limit 0.50 m means the headset inside the bed footprint and within the mattress-to-limit corridor is treated as lying even when the headset is looking slightly upward.
- Use a 0.04 m release hysteresis after entering the corridor to reduce posture flicker; the head must still be over the bed footprint.
- Add a single "Set bed here" action using the current valid HMD X/Z and yaw. Treat the HMD position as the head/pillow end; offset the bed center by half its length along captured heading. When dimensions are unset, use editable defaults of 1.00 m width and 2.00 m length.
- Show the SteamVR Chaperone play-area outline and live HMD position in the same standing-universe X/Z coordinates as the bed.
- Allow dragging, resizing, and rotating the bed rectangle; retain editable numerical fields.

## Non-goals
- Do not modify the SteamVR chaperone boundary or room setup.
- Do not claim that headset-only estimates are measured full-body tracking.
- Do not require a GitHub repository or upload/publish code to GitHub.

## Approaches
- **Manual coordinates only:** rejected because the user reports the current bed setup is too complex.
- **Webcam/vision room scan:** rejected because it adds hardware and is unnecessary for the user's Quest 2 playspace.
- **SteamVR Chaperone overlay + HMD anchor (chosen):** use the play-area rectangle exposed by OpenVR, draw it beside the current headset marker, and anchor the bed from the live HMD pose. This reuses the already-running SteamVR coordinate space and keeps manual adjustment available.

## Height-corridor behavior
`BedConfig.head_height_limit_m` is an absolute maximum HMD Y height above the standing-space floor, default 0.60 m. Initial bed-supported entry requires the HMD to be inside the bed rectangle expanded by 0.20 m on every edge and between floor-level tracking (0.04 m) and this configured entry limit. Once active, an 0.18 m upper release margin allows normal head pivot while looking up; leaving the expanded bed zone immediately clears the latch. The profile validator requires the limit to be at least as high as the mattress surface. A corridor hit always locks the virtual body to `lying_back`, regardless of head pitch, yaw, or roll.

## UI behavior
Bed Setup displays the playspace boundary, a live headset marker, and the bed rectangle. "Set bed here" captures the current valid headset X/Z/yaw, initializes unset dimensions to 1.00 × 2.00 m, places the headset at the head end, updates the form/map, and asks the user to save. A drag handle rotates the bed, corners resize it, and its body moves it.

## Constraints and safety
- SteamVR coordinates are metres, standing-universe +Y is up and OpenVR's forward axis is -Z; BodyFlow mirrors Z to its +Z-forward convention consistently for boundary and headset coordinates.
- If Chaperone data is unavailable, show an unavailable hint and keep the bed editor usable.
- Never mutate the SteamVR room boundary.
- OSC behavior and defaults remain unchanged.
