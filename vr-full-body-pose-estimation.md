# VR Full-Body Pose Estimation: Research Notes

*Reviewed 21 December 2026 for BodyFlow VR's Quest 2 PCVR + SteamVR + VRChat OSC workflow.*

## Executive summary

A headset and two hand controllers provide only a few tracked points. Hip, torso, knees, and feet are hidden. Their pose cannot be uniquely recovered from those sparse observations: many different lower-body configurations can produce the same head and hand poses. This means a trackerless application can estimate a plausible avatar pose, but it must not describe inferred leg positions as measured tracking.

The research trend is to combine three ingredients:

1. **Temporal learned pose priors** trained on motion-capture sequences, so the system can infer likely body movement from recent head/hand motion.
2. **Kinematic constraints and inverse kinematics** to keep body segments connected, preserve limb lengths, and exactly or approximately match observed sensors.
3. **More sensing when available**, especially lower-leg/pelvis IMUs or camera/depth observations. Extra independent observations reduce ambiguity much more than increasingly elaborate rules over the same HMD signal.

For the current lightweight app, the safest useful improvement is a bed-calibrated kinematic mode with explicit body proportions and temporal filtering. A learned model should be an optional future backend, not a mandatory dependency until compatible weights, assets, licenses, and device performance are verified.

## Real-time smoothing: the One Euro filter

The 1€ (One Euro) filter was introduced by Casiez, Roussel, and Vogel at ACM CHI 2012 for noisy interactive input. It uses a first-order low-pass filter whose cutoff adapts to signal speed: low-speed input gets stronger jitter reduction, while fast movement raises the cutoff to reduce lag. The original paper describes the jitter/latency trade-off, and the reference implementation recommends tuning `min_cutoff` against slow stationary movement before tuning `beta` for fast movement. The best parameter values depend on the signal's units and sampling rate, so BodyFlow keeps the filter timestamp-aware and applies separate tuning to metres and degrees.

BodyFlow now applies this adaptive filter to every X/Y/Z coordinate of the emitted hip and foot trackers, and to body yaw and roll. Angular values are unwrapped along the shortest path so a turn across +180°/-180° does not create a full-spin interpolation. It also requires two consecutive matching posture samples before switching between ordinary non-bed posture labels, while the explicit bed back-lock remains immediate.

This filter improves the stability and perceived smoothness of the estimated trackers; it does not improve the underlying observability of the hidden body. It cannot infer a unique knee or foot pose from head movement alone. Smoothing is also a trade-off: lower minimum cutoff reduces jitter but adds delay, so the movement-smoothing control exposes that balance instead of promising zero jitter and zero lag.

Sources: [CHI 2012 paper](https://doi.org/10.1145/2207676.2208639), [reference implementation and tuning notes](https://github.com/casiez/OneEuroFilterArduino).

## Relevant research

### AvatarPoser — ECCV 2022

Jiang et al. estimate full-body pose from head and hand motion using a Transformer encoder. The system separates global motion from local joint orientation, uses forward kinematics to construct the skeleton, and refines hand/arm consistency with inverse kinematics. The official implementation depends on AMASS motion data and SMPL+H body-model assets for its training/evaluation workflow.

**What BodyFlow can use:** the architecture lesson: maintain temporal context, separate global body heading/translation from joint pose, and use explicit kinematic constraints instead of treating every joint position independently.

**What is not a drop-in:** the published model and its SMPL assets are not present in this project, and this implementation currently emits only three VRChat tracker points rather than a full articulated SMPL skeleton.

Sources: [paper](https://arxiv.org/abs/2207.13784), [official code](https://github.com/eth-siplab/AvatarPoser), [project/method overview](https://siplab.org/projects/AvatarPoser).

### HMD-Poser — CVPR 2024

Dai et al. target real-time inference on standalone VR headsets using scalable sparse observations. Their inputs include HMD-only and variants that add two lower-leg IMUs or a pelvis IMU. The method uses temporal-spatial learning and online body-shape estimation; the released repository includes pretrained models, training/testing code, and the PICO-FreeDancing dataset.

**What BodyFlow can use:** optional sensor fusion is the clearest upgrade path. Two lower-leg IMUs or a pelvis sensor provide evidence that the current HMD/controller-only setup does not have. Body-shape calibration also supports using per-user proportions.

**What is not a drop-in:** the released system uses PyTorch and body-model/dataset assets; its runtime, coordinate conventions, model inputs, and license/packaging need a dedicated integration and validation effort. Installing it by default would make the current small Windows app heavier and more fragile.

Sources: [CVPR paper](https://openaccess.thecvf.com/content/CVPR2024/html/Dai_HMD-Poser_On-Device_Real-time_Human_Motion_Tracking_from_Scalable_Sparse_Observations_CVPR_2024_paper.html), [official implementation and dataset notes](https://github.com/Pico-AI-Team/HMD-Poser), [project page](https://pico-ai-team.github.io/hmd-poser).

### EgoPoser — 2025

EgoPoser focuses on robustness when hand tracking is intermittent and on reducing over-reliance on indoor motion-capture assumptions and uniform body dimensions. Its design emphasizes better input representations and global-motion decomposition.

**What BodyFlow can use:** treat controllers as intermittent observations rather than assuming both are always valid; keep the HMD as the stable root reference and avoid snapping the body direction from a single hand signal. The current adapter already represents controller observations as optional values, so this is a good future extension point.

Source: [ETH research record](https://www.research-collection.ethz.ch/entities/publication/b296d5ca-61e6-4414-992f-ed49c47ef84f).

### EgoPoseVR — 2026

Cheng et al. combine headset motion with egocentric RGB-D observations using spatiotemporal encoding, cross-attention fusion, and a kinematic optimization stage. The work introduces a synthetic dataset with more than 1.8 million aligned HMD/RGB-D frames.

**What BodyFlow can use:** combine visual/depth observations with headset motion and then apply kinematic correction. This is promising for users with supported cameras/depth input.

**Hardware constraint:** this approach requires usable egocentric RGB-D observations. The current Quest 2 PCVR adapter only reads SteamVR poses, so this app does not have the RGB-D stream needed to reproduce this method.

Sources: [2026 paper](https://arxiv.org/abs/2602.05590), [PubMed publication record](https://pubmed.ncbi.nlm.nih.gov/41931415/).

### FlowAvatar — 2026

FlowAvatar studies real-time personalized full-body avatars on consumer XR hardware and emphasizes that tracking completeness and personalized appearance contribute separately to embodiment. It reports temporal-consistency improvements for a learned pose model evaluated on AMASS.

**What BodyFlow can use:** temporal consistency and personalization should be measured, not just single-frame joint error. The project should eventually evaluate jitter, latency, heading stability, and per-user fit alongside position error.

Source: [arXiv paper](https://arxiv.org/abs/2610.16277).

## VRChat output guidance

VRChat's OSC tracker documentation supports up to eight tracker points (hip, chest, feet, knees, and elbows), but explicitly notes that sending more points is not always better. Additional points are advisable only when their absolute positions are accurate and do not drift. This supports retaining BodyFlow's current three-point hip + feet output rather than inventing knee/chest/elbow points from weak evidence.

Source: [VRChat OSC Trackers documentation](https://docs.vrchat.com/docs/osc-trackers).

## Practical recommendation for BodyFlow

### Now: improve the model-based geometry

- Use the calibrated bed footprint and absolute head-height limit as a strong support constraint.
- In bed mode, lock the virtual body to the back-lying posture and calibrated bed heading. Ignore head pitch/yaw for posture and roll while the lock is active.
- Use per-user torso and leg proportions to position hip and feet at anatomically plausible distances.
- Use a temporal filter that smooths low-speed noise but responds faster to quick motion.
- Keep the current OSC output limited to hip and feet until more points can be validated.

### Next: add optional real sensor inputs

The most useful hardware upgrade is independent lower-body data: lower-leg IMUs plus optionally a pelvis IMU, or supported external camera/depth observations. If SteamVR body trackers are present, a future adapter can read those real tracked poses and prefer them over inference for the corresponding joints.

### Later: optional learned estimator backend

A learned backend could use HMD/controller position and orientation histories with an AvatarPoser/HMD-Poser-style temporal model. To do this responsibly, the project needs: compatible pretrained model weights; a body model; reviewed model/data licenses; a Windows inference runtime; fixed coordinate and skeleton conventions; a fallback path; and recorded real-world validation for this Quest/SteamVR setup. Until those are available, a small deterministic model with explicit limitations is more trustworthy than a neural model that merely sounds more advanced.

## Evaluation plan for future releases

Use synchronized reference tracking (e.g., full tracker set or optical motion capture) for standing, walking, sitting, crouching, supine, prone, rolling, and head-only movement. Report:

- joint position error (MPJPE) in cm;
- joint rotation error (MPJRE) in degrees;
- temporal jitter and velocity/acceleration smoothness;
- end-to-end latency and dropped-frame rate;
- posture-classification accuracy and false transitions;
- per-user body-proportion calibration error;
- separate results for bed-supported and free-space movement.

Do not infer a quantitative accuracy claim from visual inspection alone.
