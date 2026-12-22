"""VRChat OSC tracker message construction and explicitly gated UDP output."""

from __future__ import annotations

import ipaddress
import math
import re
from typing import Any

from .models import EstimatedPose, TrackerPose

try:
    from pythonosc.udp_client import SimpleUDPClient
except ImportError:  # Keep estimator/simulator mode usable without optional setup.
    SimpleUDPClient = None  # type: ignore[assignment,misc]


def build_tracker_messages(
    pose: EstimatedPose, mode: str = "safe"
) -> list[tuple[str, list[float]]]:
    """Build safe hip/feet or opt-in eight-point virtual tracker OSC messages."""
    if mode not in {"safe", "extended"}:
        raise ValueError("OSC tracker mode must be 'safe' or 'extended'.")
    if not pose.valid:
        return []
    lying = pose.posture.startswith("lying_") or pose.posture == "prone"
    if lying:
        # Keep the user's preferred three-point support while lying. Do not
        # add uncertain chest, knee or elbow estimates in Extended mode.
        by_id = {tracker.tracker_id: tracker for tracker in pose.tracker_poses}
        trackers = tuple(
            (tracker_id, by_id.get(tracker_id, fallback))
            for tracker_id, fallback in (
                (1, pose.hip), (3, pose.left_foot), (4, pose.right_foot)
            )
        )
    elif mode == "extended" and pose.tracker_poses:
        by_id = {tracker.tracker_id: tracker for tracker in pose.tracker_poses}
        trackers = tuple((index, by_id[index]) for index in range(1, 9) if index in by_id)
    else:
        # Without body sensors, chest/knee/elbow positions are only inferred.
        trackers = ((1, pose.hip), (3, pose.left_foot), (4, pose.right_foot))

    messages: list[tuple[str, list[float]]] = []
    for tracker_id, tracker in trackers:
        tracker_messages: list[tuple[str, list[float]]] = []
        valid_tracker = True
        for suffix, values in (
            ("position", (tracker.position.x, tracker.position.y, tracker.position.z)),
            ("rotation", (tracker.rotation.x, tracker.rotation.y, tracker.rotation.z)),
        ):
            payload = [float(value) for value in values]
            if len(payload) != 3 or not all(math.isfinite(value) for value in payload):
                if mode == "safe":
                    return []
                valid_tracker = False
                break
            tracker_messages.append((f"/tracking/trackers/{tracker_id}/{suffix}", payload))
        if valid_tracker:
            messages.extend(tracker_messages)
    return messages


def build_avatar_parameter_message(
    parameter_name: str, value: bool | int | float
) -> tuple[str, bool | int | float]:
    """Build a validated VRChat avatar-parameter OSC message."""
    if (
        not isinstance(parameter_name, str)
        or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_./&-]{0,63}", parameter_name)
    ):
        raise ValueError("Avatar parameter name must be a plain parameter name.")
    if parameter_name == "VRCEmote":
        if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 255:
            raise ValueError("VRChat VRCEmote must be an integer between 0 and 255.")
        normalized: bool | int | float = value
    elif isinstance(value, bool):
        normalized = value
    elif isinstance(value, int):
        if not -(2**31) <= value < 2**31:
            raise ValueError("Avatar parameter integer must fit a 32-bit OSC integer.")
        normalized = value
    elif isinstance(value, float) and math.isfinite(value):
        normalized = value
    else:
        raise ValueError("Avatar parameter value must be a finite bool, int or float.")
    return f"/avatar/parameters/{parameter_name}", normalized


class OscSender:
    """Send VRChat tracker messages to loopback only; live mode is opt-in."""

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 9000,
        dry_run: bool = True,
        tracker_mode: str = "safe",
    ):
        if not _is_loopback(host):
            raise ValueError("OSC output is restricted to localhost/loopback.")
        if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
            raise ValueError("OSC port must be an integer between 1 and 65535.")

        self.host = host
        self.port = port
        if tracker_mode not in {"safe", "extended"}:
            raise ValueError("OSC tracker mode must be 'safe' or 'extended'.")
        self.tracker_mode = tracker_mode
        self.dry_run = bool(dry_run)
        self._client: Any | None = None
        if not self.dry_run:
            if SimpleUDPClient is None:
                raise RuntimeError(
                    "python-osc is not installed. Run the BodyFlow VR setup script first."
                )
            self._client = SimpleUDPClient(self.host, self.port)

    def send_pose(
        self,
        pose: EstimatedPose,
        enabled: bool,
    ) -> list[tuple[str, list[float]]]:
        """Return preview messages or send them only after explicit enablement."""
        if not enabled:
            return []
        messages = build_tracker_messages(pose, mode=self.tracker_mode)
        if not messages:
            return []
        if self.dry_run:
            return messages
        if self._client is None:
            raise RuntimeError("OSC sender is closed; create a new sender to transmit.")
        for address, payload in messages:
            self._client.send_message(address, payload)
        return messages

    def send_avatar_parameter(
        self,
        parameter_name: str,
        value: bool | int | float,
        enabled: bool,
    ) -> tuple[str, bool | int | float] | None:
        """Send a VRChat avatar parameter only when live output is enabled."""
        if not enabled:
            return None
        message = build_avatar_parameter_message(parameter_name, value)
        if self.dry_run:
            return message
        if self._client is None:
            raise RuntimeError("OSC sender is closed; create a new sender to transmit.")
        address, payload = message
        self._client.send_message(address, payload)
        return message

    def close(self) -> None:
        """Close the UDP socket if the python-osc client exposes one."""
        if self._client is not None:
            socket = getattr(self._client, "_sock", None)
            if socket is not None:
                socket.close()
            self._client = None


def _is_loopback(host: str) -> bool:
    if not isinstance(host, str) or not host.strip():
        return False
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False
