import math
from dataclasses import replace

import pytest

import bodyflow.osc as osc_module
from bodyflow.models import EstimatedPose, Euler3, TrackerPose, Transform, Vec3


def example_pose(valid=True):
    return EstimatedPose(
        posture="standing",
        confidence=0.9,
        hip=TrackerPose(1, Vec3(0.0, 1.0, 0.1), Euler3(0.0, 10.0, 0.0)),
        left_foot=TrackerPose(3, Vec3(-0.1, 0.05, 0.2), Euler3(0.0, 10.0, 0.0)),
        right_foot=TrackerPose(4, Vec3(0.1, 0.05, 0.2), Euler3(0.0, 10.0, 0.0)),
        side_roll_deg=0.0,
        bed_supported=False,
        valid=valid,
        diagnostic="test pose",
    )


def test_tracker_message_builder_returns_exact_vrchat_paths_and_three_floats():
    messages = osc_module.build_tracker_messages(example_pose())

    assert [address for address, _ in messages] == [
        "/tracking/trackers/1/position",
        "/tracking/trackers/1/rotation",
        "/tracking/trackers/3/position",
        "/tracking/trackers/3/rotation",
        "/tracking/trackers/4/position",
        "/tracking/trackers/4/rotation",
    ]
    for _, payload in messages:
        assert len(payload) == 3
        assert all(type(value) is float and math.isfinite(value) for value in payload)



@pytest.mark.parametrize("mode", ["safe", "extended"])
@pytest.mark.parametrize(
    "posture",
    ["crouching", "sitting", "lying_back", "lying_left", "lying_right", "prone"],
)
def test_tracker_output_remains_live_across_postures(mode, posture):
    pose = replace(example_pose(), posture=posture)

    messages = osc_module.build_tracker_messages(pose, mode=mode)
    assert len(messages) == 6
    assert {address.split("/")[3] for address, _ in messages} == {"1", "3", "4"}


def test_tracker_message_builder_includes_head_alignment_when_reference_is_supplied():
    head = Transform(
        position=Vec3(0.1, 1.65, -0.3),
        rotation=Euler3(12.0, 35.0, -4.0),
    )

    messages = osc_module.build_tracker_messages(example_pose(), head=head)

    assert messages[:2] == [
        ("/tracking/trackers/head/position", [0.1, 1.65, -0.3]),
        ("/tracking/trackers/head/rotation", [0.0, 35.0, 0.0]),
    ]
    assert len(messages) == 8


def test_invalid_head_reference_is_skipped_without_dropping_live_trackers():
    head = Transform(position=Vec3(0.0, 1.6, 0.0), valid=False)
    messages = osc_module.build_tracker_messages(example_pose(), head=head)
    assert len(messages) == 6
    assert all("/head/" not in address for address, _ in messages)


def test_avatar_parameter_message_uses_vrchat_parameter_address():
    sender = osc_module.OscSender()

    assert sender.send_avatar_parameter("VRCEmote", 237, enabled=True) == (
        "/avatar/parameters/VRCEmote", 237
    )
    assert sender.send_avatar_parameter("VRCEmote", 237, enabled=False) is None
    sender.close()


@pytest.mark.parametrize("name,value", [
    ("../tracking", 1),
    ("/avatar/change", 1),
    ("", 1),
    ("VRCEmote", float("nan")),
    ("VRCEmote", 256),
])
def test_avatar_parameter_rejects_unsafe_names_or_values(name, value):
    with pytest.raises(ValueError):
        osc_module.build_avatar_parameter_message(name, value)


def test_live_sender_transmits_avatar_parameter_only_when_enabled(monkeypatch):
    sent = []

    class FakeClient:
        def __init__(self, host, port):
            assert (host, port) == ("127.0.0.1", 9000)

        def send_message(self, address, payload):
            sent.append((address, payload))

    monkeypatch.setattr(osc_module, "SimpleUDPClient", FakeClient)
    sender = osc_module.OscSender(dry_run=False)

    assert sender.send_avatar_parameter("VRCEmote", 237, enabled=False) is None
    assert sent == []
    assert sender.send_avatar_parameter("VRCEmote", 237, enabled=True) == (
        "/avatar/parameters/VRCEmote", 237
    )
    assert sent == [("/avatar/parameters/VRCEmote", 237)]
    sender.close()


def test_sender_realigns_once_after_live_output_is_restarted():
    sender = osc_module.OscSender()
    head = Transform(
        position=Vec3(0.0, 1.65, 0.0),
        rotation=Euler3(0.0, 10.0, 0.0),
    )

    first = sender.send_pose(example_pose(), enabled=True, head=head)
    continued = sender.send_pose(example_pose(), enabled=True, head=head)
    disabled = sender.send_pose(example_pose(), enabled=False, head=head)
    restarted = sender.send_pose(example_pose(), enabled=True, head=head)

    assert len(first) == 8
    assert len(continued) == 6
    assert disabled == []
    assert len(restarted) == 8
    sender.close()


def test_invalid_tracker_mode_is_rejected():
    with pytest.raises(ValueError, match="tracker mode"):
        osc_module.build_tracker_messages(example_pose(), mode="unknown")


def test_invalid_pose_builds_no_messages():
    assert osc_module.build_tracker_messages(example_pose(valid=False)) == []


def test_non_finite_tracker_values_build_no_messages():
    pose = example_pose()
    bad_hip = TrackerPose(1, Vec3(float("nan"), 1.0, 0.0), pose.hip.rotation)
    pose = EstimatedPose(
        posture=pose.posture,
        confidence=pose.confidence,
        hip=bad_hip,
        left_foot=pose.left_foot,
        right_foot=pose.right_foot,
        side_roll_deg=pose.side_roll_deg,
        bed_supported=pose.bed_supported,
        valid=True,
        diagnostic=pose.diagnostic,
    )

    assert osc_module.build_tracker_messages(pose) == []


def test_dry_run_returns_inspectable_messages_without_udp(monkeypatch):
    class UnexpectedClient:
        def __init__(self, *args, **kwargs):
            raise AssertionError("dry-run must not construct a UDP client")

    monkeypatch.setattr(osc_module, "SimpleUDPClient", UnexpectedClient)
    sender = osc_module.OscSender()

    messages = sender.send_pose(example_pose(), enabled=True)

    assert len(messages) == 6
    sender.close()


def test_disabled_sender_returns_no_messages_and_does_not_send(monkeypatch):
    calls = []

    class FakeClient:
        def __init__(self, host, port):
            calls.append(("init", host, port))

        def send_message(self, address, payload):
            calls.append((address, payload))

    monkeypatch.setattr(osc_module, "SimpleUDPClient", FakeClient)
    sender = osc_module.OscSender(dry_run=False)

    assert sender.send_pose(example_pose(), enabled=False) == []
    assert calls == [("init", "127.0.0.1", 9000)]
    sender.close()


def test_live_sender_sends_all_messages_only_after_explicit_enable(monkeypatch):
    sent = []

    class FakeClient:
        def __init__(self, host, port):
            assert (host, port) == ("127.0.0.1", 9000)

        def send_message(self, address, payload):
            sent.append((address, payload))

    monkeypatch.setattr(osc_module, "SimpleUDPClient", FakeClient)
    sender = osc_module.OscSender(dry_run=False)

    messages = sender.send_pose(example_pose(), enabled=True)

    assert sent == messages
    assert len(sent) == 6
    sender.close()


def test_live_sender_transmits_head_alignment_with_tracker_messages(monkeypatch):
    sent = []

    class FakeClient:
        def __init__(self, host, port):
            assert (host, port) == ("127.0.0.1", 9000)

        def send_message(self, address, payload):
            sent.append((address, payload))

    monkeypatch.setattr(osc_module, "SimpleUDPClient", FakeClient)
    sender = osc_module.OscSender(dry_run=False)
    head = Transform(
        position=Vec3(0.0, 1.65, 0.0),
        rotation=Euler3(0.0, 20.0, 0.0),
    )

    first = sender.send_pose(example_pose(), enabled=True, head=head)
    moved_head = Transform(
        position=Vec3(0.0, 1.45, 0.2),
        rotation=Euler3(0.0, 65.0, 0.0),
    )
    second = sender.send_pose(example_pose(), enabled=True, head=moved_head)

    assert sent[:8] == first
    assert len(first) == 8
    assert len(second) == 6
    assert sent[0] == ("/tracking/trackers/head/position", [0.0, 1.65, 0.0])
    assert sent[1] == ("/tracking/trackers/head/rotation", [0.0, 20.0, 0.0])
    assert all("/head/" not in address for address, _ in second)
    sender.close()


def test_invalid_pose_never_reaches_udp_even_when_enabled(monkeypatch):
    sent = []

    class FakeClient:
        def __init__(self, host, port):
            pass

        def send_message(self, address, payload):
            sent.append((address, payload))

    monkeypatch.setattr(osc_module, "SimpleUDPClient", FakeClient)
    sender = osc_module.OscSender(dry_run=False)

    assert sender.send_pose(example_pose(valid=False), enabled=True) == []
    assert sent == []
    sender.close()


@pytest.mark.parametrize(
    "host, port",
    [("8.8.8.8", 9000), ("127.0.0.1", 0), ("127.0.0.1", 65536)],
)
def test_sender_rejects_non_loopback_or_invalid_port(host, port):
    with pytest.raises(ValueError):
        osc_module.OscSender(host=host, port=port)
