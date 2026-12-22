import pytest

from bodyflow.simulator import SCENARIOS, SimulatorPoseSource


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_simulator_produces_valid_deterministic_frames_for_every_scenario(scenario):
    source = SimulatorPoseSource(scenario=scenario)
    source.start()

    first = source.read_frame(timestamp=12.5)
    second = source.read_frame(timestamp=12.5)

    assert first == second
    assert first.timestamp == pytest.approx(12.5)
    assert first.connected is True
    assert first.hmd.valid is True
    assert first.left_controller is not None
    assert first.right_controller is not None
    assert first.source == "simulator"
    source.stop()


def test_simulator_can_switch_scenarios_without_restarting():
    source = SimulatorPoseSource(scenario="standing")
    source.start()
    standing = source.read_frame(timestamp=1.0)

    source.set_scenario("lying_back")
    lying = source.read_frame(timestamp=2.0)

    assert standing.hmd.position.y > lying.hmd.position.y
    assert lying.hmd.rotation.x == pytest.approx(90.0)


def test_simulator_rejects_unknown_scenario_names():
    with pytest.raises(ValueError, match="scenario"):
        SimulatorPoseSource(scenario="jumping")


def test_stopped_simulator_returns_invalid_frame():
    source = SimulatorPoseSource()
    source.start()
    source.stop()

    frame = source.read_frame(timestamp=3.0)

    assert frame.connected is False
    assert frame.hmd.valid is False
