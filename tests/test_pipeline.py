import time

from bodyflow.estimator import PoseEstimator
from bodyflow.models import AppConfig, Euler3, TrackingFrame, Transform, Vec3
from bodyflow.pipeline import TrackingPipeline
from bodyflow.simulator import SimulatorPoseSource


class FakeSource:
    def __init__(self, frame):
        self.frame = frame
        self.started = False
        self.stopped = False
        self.read_count = 0

    def start(self):
        self.started = True

    def read_frame(self):
        self.read_count += 1
        return self.frame

    def stop(self):
        self.stopped = True


class FakeSender:
    def __init__(self):
        self.calls = []
        self.parameter_calls = []
        self.closed = False

    def send_pose(self, pose, enabled, head=None):
        self.calls.append((pose, enabled, head))
        return [("preview", [])] if enabled and pose.valid else []

    def send_avatar_parameter(self, name, value, enabled):
        if enabled:
            self.parameter_calls.append((name, value))
            return (f"/avatar/parameters/{name}", value)
        return None

    def close(self):
        self.closed = True


def valid_frame(timestamp=None, source="simulator"):
    return TrackingFrame(
        timestamp=time.monotonic() if timestamp is None else timestamp,
        hmd=Transform(Vec3(0.0, 1.65, 0.0), Euler3(0.0, 0.0, 0.0)),
        connected=True,
        source=source,
    )


def invalid_frame():
    return TrackingFrame(
        timestamp=time.monotonic(),
        hmd=Transform(Vec3(0.0, 0.0, 0.0), valid=False),
        connected=False,
        source="steamvr",
    )



class SequenceSource:
    def __init__(self, frames):
        self.frames = list(frames)
        self.last = self.frames[-1]

    def start(self):
        pass

    def read_frame(self):
        return self.frames.pop(0) if self.frames else self.last

    def stop(self):
        pass


def posture_frame(timestamp, lying=False, y=None):
    height = 0.60 if lying else (1.65 if y is None else y)
    pitch = 90.0 if lying else 0.0
    return TrackingFrame(
        timestamp=timestamp,
        hmd=Transform(
            Vec3(0.0, height, 0.0),
            Euler3(pitch, 0.0, 0.0),
        ),
        connected=True,
        source="simulator",
    )


def test_gogo_loco_auto_laydown_pulses_on_entry_and_exits_when_standing():
    frames = [
        posture_frame(10.00, lying=False),
        posture_frame(10.05, lying=True),
        posture_frame(10.30, lying=True),
        posture_frame(10.35, lying=False),
        posture_frame(10.60, lying=False),
    ]
    source = SequenceSource(frames)
    sender = FakeSender()
    config = AppConfig(gogo_loco_auto_laydown=True, gogo_loco_laydown_value=237)
    pipeline = TrackingPipeline(source, PoseEstimator(config), sender)
    pipeline.set_osc_enabled(True)

    for _ in frames:
        pipeline.process_once()

    assert sender.parameter_calls == [
        ("VRCEmote", 237),
        ("VRCEmote", 0),
        ("VRCEmote", 255),
        ("VRCEmote", 0),
    ]


def test_gogo_loco_auto_action_is_opt_in_and_requires_live_osc():
    source = SequenceSource([posture_frame(10.0, lying=True)])
    sender = FakeSender()
    config = AppConfig(gogo_loco_auto_laydown=True)
    pipeline = TrackingPipeline(source, PoseEstimator(config), sender)

    pipeline.process_once()

    assert sender.parameter_calls == []


def test_gogo_loco_automates_sitting_crouch_laydown_and_return():
    frames = [
        posture_frame(10.00),
        posture_frame(10.03, y=0.95),
        posture_frame(10.06, y=0.95),
        posture_frame(10.30, y=0.95),
        posture_frame(10.33, y=1.10),
        posture_frame(10.36, y=1.10),
        posture_frame(10.60, y=1.10),
        posture_frame(10.63, lying=True),
        posture_frame(10.90, lying=True),
        posture_frame(10.93, lying=True),
        posture_frame(11.06, lying=True),
        posture_frame(11.09),
        posture_frame(11.35),
    ]
    sender = FakeSender()
    config = AppConfig(gogo_loco_auto_laydown=True, gogo_loco_laydown_value=237)
    pipeline = TrackingPipeline(SequenceSource(frames), PoseEstimator(config), sender)
    pipeline.set_osc_enabled(True)

    for _ in frames:
        pipeline.process_once()

    assert sender.parameter_calls == [
        ("VRCEmote", 253),
        ("VRCEmote", 0),
        ("VRCEmote", 255),
        ("VRCEmote", 0),
        ("VRCEmote", 237),
        ("VRCEmote", 0),
        ("VRCEmote", 255),
        ("VRCEmote", 0),
    ]


def test_tracker_stream_stays_live_and_updates_across_all_postures():
    frames = [
        posture_frame(20.00),
        posture_frame(20.03, y=1.10),
        posture_frame(20.06, y=1.10),
        posture_frame(20.09, lying=True),
        posture_frame(20.12, lying=True),
        posture_frame(20.15, lying=True),
    ]
    sender = FakeSender()
    pipeline = TrackingPipeline(SequenceSource(frames), PoseEstimator(AppConfig()), sender)
    pipeline.set_osc_enabled(True)

    poses = [pipeline.process_once() for _ in frames]

    assert [enabled for _, enabled, _ in sender.calls] == [True] * len(frames)
    assert poses[0].posture == "standing"
    assert poses[1].posture == "crouching"
    assert poses[3].posture == "lying_back"
    assert poses[0].hip.position.y != poses[1].hip.position.y
    assert sender.calls[0][0].hip.position.y != sender.calls[1][0].hip.position.y



def test_pipeline_forwards_hmd_reference_for_vrchat_tracking_space_alignment():
    frame = valid_frame(source="steamvr")
    source = FakeSource(frame)
    sender = FakeSender()
    pipeline = TrackingPipeline(source, PoseEstimator(AppConfig()), sender)
    pipeline.set_osc_enabled(True)

    pipeline.process_once()

    pose, enabled, head = sender.calls[-1]
    assert pose.valid is True
    assert enabled is True
    assert head == frame.hmd


def test_pipeline_process_once_emits_a_frame_and_estimated_pose():
    source = FakeSource(valid_frame())
    sender = FakeSender()
    pipeline = TrackingPipeline(source, PoseEstimator(AppConfig()), sender)
    observed = []
    pipeline.frame_ready.connect(lambda frame, pose: observed.append((frame, pose)))

    result = pipeline.process_once()

    assert result.valid is True
    assert len(observed) == 1
    assert observed[0][1] == result
    assert result.posture == "standing"


def test_selecting_simulator_scenario_changes_estimated_posture():
    source = SimulatorPoseSource("standing")
    sender = FakeSender()
    pipeline = TrackingPipeline(source, PoseEstimator(AppConfig()), sender)
    source.start()

    standing = pipeline.process_once()
    pipeline.set_simulator_scenario("sitting")
    sitting = pipeline.process_once()

    assert standing.posture == "standing"
    assert sitting.posture == "sitting"


def test_invalid_frame_disables_outgoing_sends_even_when_live_is_enabled():
    source = FakeSource(invalid_frame())
    sender = FakeSender()
    pipeline = TrackingPipeline(source, PoseEstimator(AppConfig()), sender)
    pipeline.set_osc_enabled(True)

    result = pipeline.process_once()

    assert result.valid is False
    assert sender.calls[-1][1] is False


def test_live_output_is_disabled_until_explicitly_enabled():
    source = FakeSource(valid_frame())
    sender = FakeSender()
    pipeline = TrackingPipeline(source, PoseEstimator(AppConfig()), sender)

    pipeline.process_once()
    pipeline.set_osc_enabled(True)
    pipeline.process_once()
    pipeline.set_osc_enabled(False)
    pipeline.process_once()

    assert [enabled for _, enabled, _ in sender.calls] == [False, True, False]


def test_stop_ends_polling_thread_and_stops_source():
    source = FakeSource(valid_frame())
    sender = FakeSender()
    pipeline = TrackingPipeline(source, PoseEstimator(AppConfig()), sender, update_hz=120)

    pipeline.start()
    time.sleep(0.03)
    pipeline.stop()

    assert source.started is True
    assert source.stopped is True
    assert pipeline.is_running is False
    assert source.read_count > 0


def test_stale_steamvr_frame_is_invalidated_before_estimation_or_output():
    source = FakeSource(valid_frame(timestamp=0.0, source="steamvr"))
    sender = FakeSender()
    pipeline = TrackingPipeline(source, PoseEstimator(AppConfig()), sender)
    pipeline.set_osc_enabled(True)

    result = pipeline.process_once()

    assert result.valid is False
    assert sender.calls[-1][1] is False
