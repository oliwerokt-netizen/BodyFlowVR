# BodyFlow VR

**Trackerless body-pose estimation for VRChat · Windows 10/11 · Quest 2 PCVR**

BodyFlow VR builds a virtual body preview from the headset and hand-controller poses available through SteamVR. It estimates body proportions and joints for visual feedback. While live OSC is enabled, it continuously sends three tracker points (hip and both feet) through every detected posture. It sends VRChat's optional HMD reference once when the live stream starts, then keeps the source-space offset fixed so moving the headset does not repeatedly re-anchor the entire tracker space. When enabled, BodyFlow can select a GoGo Loco chair-sit pose or a Laydown+ pose automatically. It is designed for Quest 2 connected to PCVR with SteamLink and does not create physical trackers, require cameras or use IR sensors.

> **Accuracy note:** a headset and two controllers do not measure your legs, hips, or torso. BodyFlow VR infers those positions from headset/controller poses, body proportions, posture rules, bed geometry, and temporal filtering. Treat every inferred body position as an estimate, not sensor-grade full-body tracking. Outside the bed zone, head-turn-to-side-roll remains a configurable heuristic and cannot always distinguish rolling over from simply looking around. Inside the calibrated bed head-height zone, BodyFlow deliberately locks the avatar to lying on its back and ignores head pitch/yaw/roll for body posture.

## Features

- Dashboard with a live estimated-body preview and connection status.
- Body height and body-proportion calibration. The starting height is **173.5 cm**.
- Smart bed calibration with one-button placement at the pillow/head end, a live headset marker, the SteamVR Chaperone play-area outline, and a bed outline that can be moved, rotated, and resized. Unset dimensions start at 1.00 m × 2.00 m and remain editable.
- Raised-bed back-lock corridor with independent mattress height and maximum headset height above the floor. While the headset is in the bed zone and below the configured entry limit, the avatar stays lying on its back regardless of head direction. A 20 cm edge allowance and an 18 cm height-release buffer prevent normal pillow/neck movement from dropping the lock. The default mattress height is **45 cm** and the default head-height limit is **60 cm**; for a 45 cm mattress and a pillow/headset position around 47 cm, try a 50 cm limit.
- Standing, sitting, crouching, lying on the back, left-side, right-side, and prone simulator scenarios.
- Configurable head-yaw-to-side-roll deadzone, sensitivity, and smoothing.
- 72 Hz default pose-processing loop with lightweight deterministic inverse kinematics; actual timing follows SteamVR sample availability and PC scheduling.
- Live connected virtual-skeleton preview with HMD/controller inputs distinguished from inferred joints; lying preview shows the hip and both feet without invented knees or intermediate joints.
- VRChat OSC preview and live output continuously send hip and both feet (tracker IDs 1, 3, 4) in standing, crouching, sitting and lying states. HMD position/yaw alignment is sent once per live-output session. No chest, knee or elbow trackers are sent.
- Optional GoGo Loco automation: chair-sit is selected when sitting is detected, GoGo Loco's built-in Upright logic handles crouching, and a selected Laydown+ preset is triggered after the HMD stays below the sitting-height band. This is disabled by default and requires live OSC.
- Repeatable testing with no fixed session duration; calibration settings are saved as JSON.

## Requirements

- Windows 10 or Windows 11, 64-bit.
- Python 3.11 or newer.
- Meta Quest 2 connected to your PC with SteamLink.
- Steam and SteamVR installed on the PC. SteamVR must be running for hardware tracking.
- VRChat installed on the PC for live OSC output.

The simulator can be used without a headset or SteamVR. The real SteamVR adapter is loaded only when the hardware tracking source starts.

## Install and launch

1. Install Python 3.11+ and make sure the Python launcher (`py`) or `python` command is available.
2. Start Steam and SteamVR, then connect your Quest 2 to the PC using SteamLink.
3. Extract the BodyFlow VR folder somewhere writable.
4. Double-click `run_bodyflow.bat`. It creates `.venv` if needed, installs the dependencies from `requirements.txt`, and launches the app.

You can also launch from PowerShell or Command Prompt:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python main.py
```

Start in simulator mode, with OSC permanently restricted to dry-run preview:

```powershell
python main.py --demo
```

Run the GUI startup smoke check on a machine with PySide6 installed:

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
python main.py --demo --smoke-test
```

## Finding the settings

The Dashboard now has three **Quick Setup** buttons: **Edit body profile**, **Calibrate bed**, and **Tune lying behavior**. The same sections are also available from the left-hand navigation. Dashboard is primarily the live preview and tracking control page; detailed measurements live in their dedicated setup pages.

### 1. Connect the Quest 2 and SteamVR

Open SteamVR and confirm that the headset and both controllers are tracked. Launch BodyFlow VR and press **Start tracking**. If the hardware source is unavailable, the dashboard displays a SteamVR status message; use **Switch to simulator** on the Testing page to continue exploring the app without a headset.

### 2. Calibrate your body height

Open **Calibration** and set your height. The profile starts at 173.5 cm because that is the metric height supplied for this setup. The separately supplied 5 ft 9 in value converts to about 175.3 cm, so adjust the setting if you prefer that value. You can also tune hip-from-head, leg-length, and stance-width ratios. Stand naturally and select **Capture standing height** to set a standing reference from the current HMD pose.

### 3. Calibrate your bed

Open **Bed setup** and calibrate the bed:

- Start tracking and wait for the yellow headset marker and teal SteamVR play-area outline.
- Lie on your pillow, face toward your feet, then press **Set bed here**. BodyFlow places the current headset position at the pillow/head edge and uses its current heading for the bed direction. Unset dimensions start at 1.00 m × 2.00 m.
- Drag the bed body to move it, the purple **R** handle to rotate it, and its corner handles to resize it until it matches your real bed in the playspace.
- Set **Mattress height from floor** to the floor-to-mattress-top distance (45 cm for the stated bed). Set **Head height limit from floor** to the maximum HMD height for initial entry into the bed movement zone. For a headset position around 47 cm, try 50 cm; 60 cm gives a larger vertical corridor.
- Press **Apply bed measurements**, then **Save bed setup**.

The head-height limit is measured from the SteamVR standing-space floor. On entry, the headset must be within the bed zone and at or below this limit. The bed zone includes a 20 cm movement allowance around the calibrated outline because the headset moves slightly as your head pivots on the pillow. Once engaged, the lock stays active until the headset rises more than 18 cm above the configured limit or leaves that expanded zone. While locked, head pitch, yaw, and roll cannot change the posture: the avatar remains `lying_back` and follows the saved bed heading. The SteamVR play-area overlay is read-only and optional; it does not change your room setup. The bed mode controls the virtual avatar only; it does not move your physical body.

### 4. Tune lying behavior

Open **Lying behavior** to tune head-turn-to-side-roll outside the bed zone. Capture a neutral heading and adjust the deadzone and sensitivity. Holding a turn progressively increases estimated side roll; brief movements are smoothed. This option is intentionally bypassed while the bed back-lock is active, so looking around on your pillow keeps the avatar on its back.

### 5. Posture testing with the simulator

Open **Testing**, switch to simulator mode if needed, and choose standing, sitting, crouching, lying-back, lying-left, lying-right, or prone. Run tests repeatedly for as long as needed. Review the body preview and **Preview OSC now** output before enabling live output.

## Research-informed estimator and limitations

The lying bed mode keeps the hip at the configured torso proportion from the HMD and uses the calibrated bed/support plane for its vertical anchor. On entry or exit, the hip height eases over 0.4 seconds with a smoothstep curve while its horizontal coordinates follow the live HMD-derived target. Lying foot positions extend from the hip using the configured leg ratio, clamped to the available thigh + shin reach with lateral stance width and support-plane offset included. The lying skeleton omits knees, ankles and hip-side joints; estimated hip/feet remain available to the local preview, and the same hip/feet anchors are streamed through OSC in all postures. Standing/crouching/sitting transitions use a two-frame debounce; entering laydown outside the calibrated bed zone additionally requires the HMD to remain below 50% of the captured standing height for 0.42 seconds. A configured bed-height back-lock takes effect immediately, while being above the bed's configured entry height prevents a low-height false laydown. Upright hip/foot position axes and body yaw/roll use a timestamp-aware One Euro filter. It removes more low-speed jitter and raises its cutoff as movement speeds up. Angle filtering takes the shortest path across ±180°. The movement-smoothing control tunes the filter's low-speed cutoff (lower values are smoother; higher values are more responsive). This is based on the [1€ Filter research](https://dl.acm.org/doi/10.1145/2207676.2208639) and [reference implementation](https://github.com/casiez/oneeurofilter). These changes improve temporal stability, but do not turn untracked body parts into measured sensors.

The current research note is in [`docs/research/vr-full-body-pose-estimation.md`](docs/research/vr-full-body-pose-estimation.md). It reviews AvatarPoser (ECCV 2022), HMD-Poser (CVPR 2024), EgoPoser (2025), EgoPoseVR (2026), and FlowAvatar (2026). The main finding is that learned temporal pose priors and kinematic constraints can improve sparse-input estimates, while lower-body IMUs or camera/depth observations add real evidence that an HMD-only setup cannot provide. VRChat also cautions that sending more tracker points can be worse when their absolute positions are inaccurate, so BodyFlow sends only hip + feet. VRChat's OSC tracker protocol does not document a runtime clear/disable message for a tracker once input has been received; simply stopping packets can leave the last positions active. BodyFlow therefore keeps those three positions updated through posture transitions instead of freezing VRChat on an old pose.

For future higher accuracy, the most meaningful upgrades are optional lower-leg/pelvis IMUs, real SteamVR body trackers, or a supported camera/depth input. A neural model should only be added after verifying the model weights, body-model assets, license, Windows runtime, and measured performance on the target PC.

## Enable VRChat OSC

1. Launch VRChat on the same PC.
2. Open VRChat's OSC settings and enable OSC.
3. Return to BodyFlow VR. The default destination is `127.0.0.1:9000` (local PC only).
4. Start hardware tracking and check the estimated positions in the dashboard and OSC preview.
5. Only when the estimates look reasonable, check **Enable live OSC output**. Unchecking it or pressing **Stop** disables further output. Live output is off by default.
6. In VRChat, open the Action Menu and enable **OSC** and **OSC Trackers** (where shown). BodyFlow sends `/tracking/trackers/head/position` and `/tracking/trackers/head/rotation` once when live output starts so VRChat can align the SteamVR tracking space to your avatar's head without continuously shifting that reference. Open the Quick Menu and complete **Calibrate FBT** when available. Use a compatible avatar and check the OSC Debug view to confirm six tracker messages are updating each frame (hip and both feet position/rotation); the two head-reference messages appear once when the stream starts.
7. Optional: check **Auto GoGo Loco posture control** and choose **Long relax** or **Side legs forward** for lying. With live OSC enabled, sitting sends the verified GoGo Loco chair button (`VRCEmote=253`), crouching is left to GoGo Loco's native `Upright` locomotion logic, and staying below the sitting-height band for 0.42 seconds triggers the chosen Laydown+ pose. Standing sends the GoGo Loco exit value (`255`). The option is off by default. Tracker IK remains active while OSC is on and may interact with these avatar animations.

While live OSC is enabled, BodyFlow continuously sends **tracker ID 1 (hip), ID 3 (left foot), and ID 4 (right foot)** in all postures. It sends the VRChat head-reference position and yaw messages once at the beginning of each live-output session. This performs an initial source-space alignment without re-anchoring the full tracking space on every frame. Tracker data remains active during crouch, sit and lie so VRChat does not hold stale positions; this can interact with GoGo Loco animations. The Extended mode has been removed from the dashboard, and older profiles that previously selected it are automatically restricted to the same hip-and-feet set. No torso/chest, knee, ankle or elbow tracker messages are sent.

When **Auto GoGo Loco posture control** is enabled, BodyFlow sends the GoGo Loco `VRCEmote` Int parameter through VRChat's `/avatar/parameters/VRCEmote` OSC route. The current public GoGo Loco menus expose a direct chair pose button (**253**) and Laydown+ buttons: **Long relax (237)** and **Side legs forward (235)**. BodyFlow sends the selected action as a short button pulse, then releases it to zero; when returning to standing/crouching it sends the relevant pose exit value (**255**). Crouching itself is handled by GoGo Loco's existing Base controller and VRChat's built-in `Upright` state; BodyFlow does not try to write that read-only built-in parameter, nor does it misuse the `Go/Float` height/fly feature as a posture control. The control is off by default, and live OSC must be enabled.

If the automatic option is off or your avatar uses a different GoGo Loco version/menu, select Laydown manually from its Action Menu. Because VRChat exposes no documented OSC command for clearing already received tracker inputs, BodyFlow cannot guarantee a clean handoff from live FBT to animation-only GoGo Loco just by pausing packets. For a fully animation-only session, disable OSC Trackers in VRChat before using the GoGo Loco poses (a VRChat restart may be needed after a tracker session). CrystalVR's public tutorial shows its OSC-based tracking setup; it does not document a separate Gogo-specific API. BodyFlow uses VRChat's documented avatar-parameter OSC route directly.

The live tracker set is:

| VRChat tracker ID | Estimated point |
|---:|---|
| 1 | Hip |
| 3 | Left foot |
| 4 | Right foot |

Each position and rotation message contains three floats. The one-time head reference aligns the source frame and yaw at stream startup. The avatar receives no torso/chest or elbow tracker data from BodyFlow. VRChat's documented OSC tracker addresses do not include a per-tracker clear command, so live updates are maintained instead of stopping and leaving stale tracker positions. OSC traffic is restricted to loopback; the app does not send tracking data to an external server. Simulator mode is always dry-run and cannot transmit live tracker data.

## Profiles and files

Calibration is saved locally as JSON:

- Windows: `%USERPROFILE%\AppData\Local\BodyFlowVR\profile.json`
- Other platforms (for development): `~/.config/bodyflow-vr/profile.json`

Only calibration settings are stored. Body-motion history is not persisted. A missing, malformed, or invalid profile loads the safe defaults (173.5 cm body height, 45 cm bed height, OSC disabled).

## Build a Windows folder package

On Windows, run:

```bat
build_windows.bat
```

The script installs the project and PyInstaller build dependencies into `.venv`, then creates a folder build under `dist\BodyFlowVR`. Keep the SteamVR runtime installed on the target PC; packaging the Python application does not replace SteamVR.

## Troubleshooting

**SteamVR is unavailable**

Start SteamVR before BodyFlow VR, ensure SteamLink has connected the Quest 2 to the PC, and check that SteamVR shows a valid HMD pose. The simulator remains available when the runtime is not installed or running.

**The body is estimated as sitting on the bed**

Confirm that bed width and length are set, the bed outline is calibrated and positioned over the correct playspace area, and the mattress height is measured from the floor to its top surface. Verify that the HMD orientation is clearly lying rather than upright. Re-capture the bed center and heading if the playspace moved.

**The avatar does not follow the trackers**

Confirm that VRChat OSC and OSC Trackers are enabled, the local receiver is using port 9000, live output is checked, and BodyFlow VR shows a valid HMD pose plus six hip/feet tracker messages updating each frame, with two HMD alignment messages at stream start. Open VRChat's OSC Debug view to verify incoming `/tracking/trackers/...` addresses, then run Calibrate FBT. If messages appear in OSC Debug but the avatar does not move, check avatar compatibility and the FBT calibration state.

**GoGo Loco does not automatically change posture**

Confirm VRChat OSC is enabled, **Enable live OSC output** is checked, and **Auto GoGo Loco posture control** is enabled. The avatar must include a compatible GoGo Loco controller with the `VRCEmote` parameter. Sitting uses the public chair button value 253; lying uses the selected Laydown+ preset. Crouching is controlled by GoGo Loco's normal VRChat Upright locomotion state rather than a separate OSC button. Older or customized GoGo Loco versions may use different menu entries.

**The estimated legs are inaccurate outside lying mode**

That is an inherent limitation of headset/controller-only estimation. Recalibrate height and proportions and use the simulator to understand each posture rule. Lying mode intentionally omits fake leg estimates so the avatar animation can own the pose.

## Development and verification

Run the tests and compile check with:

```powershell
python -m pip install -e ".[dev]"
python -m pytest -q
python -m compileall -q bodyflow main.py
```

The tests exercise the virtual skeleton, inverse kinematics, estimator, raised-bed behavior, profile migration, simulator, OpenVR conversion, OSC safety gates, and tracking pipeline without requiring additional body-tracking hardware. The GUI smoke test requires the PySide6 dependencies listed in `requirements.txt`.
