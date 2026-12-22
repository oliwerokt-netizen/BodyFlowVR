"""VRChat OSC tracker message construction and explicitly gated UDP output."""

from __future__ import annotations

import ipaddress
import math
import re
from typing import Any

from .models import EstimatedPose, TrackerPose, Transform

try:
    from pythonosc.udp_client import SimpleUDPClient
except ImportError:  # Keep estimator/simulator mode usable without optional setup.
    SimpleUDPClient = None  # type: ignore[assignment,misc]


def build_tracker_messages(
    pose: EstimatedPose,
    mode: str = "safe",
    head: Transform | None = None,
) -> list[tuple[str, list[float]]]:
    """Build live hip/feet messages and an optional one-time space reference."""
    if mode not in {"safe", "extended"}:
        raise ValueError("OSC tracker mode must be 'safe' or 'extended'.")
    if not pose.valid:
        return []
    # The legacy "extended" mode is accepted for old profiles/API callers, but
    # it no longer emits chest, knee, ankle or elbow tracker points.
    trackers = (
        (1, pose.hip),
        (3, pose.left_foot),
        (4, pose.right_foot),
    )

    messages: list[tuple[str, list[float]]] = []
    if head is not None and head.valid:
        head_position = (head.position.x, head.position.y, head.position.z)
        head_yaw = (0.0, head.rotation.y, 0.0)
        for suffix, values in (("position", head_position), ("rotation", head_yaw)):
            payload = [float(value) for value in values]
            if len(payload) != 3 or not all(math.isfinite(value) for value in payload):
                continue
            messages.append((f"/tracking/trackers/head/{suffix}", payload))

    for tracker_id, tracker in trackers:
        tracker_messages: list[tuple[str, list[float]]] = []
        for suffix, values in (
            ("position", (tracker.position.x, tracker.position.y, tracker.position.z)),
            ("rotation", (tracker.rotation.x, tracker.rotation.y, tracker.rotation.z)),
        ):
            payload = [float(value) for value in values]
            if len(payload) != 3 or not all(math.isfinite(value) for value in payload):
                return []
            tracker_messages.append((f"/tracking/trackers/{tracker_id}/{suffix}", payload))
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
        self._head_reference_sent = False
        if not self.dry_run:
            if SimpleUDPClient is None:
                raise RuntimeError(
                    "python-osc is not installed. Run the BodyFlow VR setup script first."
                )
            self._client = SimpleUDPClient(self.host, self.port)

    def reset_head_reference(self) -> None:
        """Send a fresh one-time head reference on the next enabled frame."""
        self._head_reference_sent = False

    def send_pose(
        self,
        pose: EstimatedPose,
        enabled: bool,
        head: Transform | None = None,
    ) -> list[tuple[str, list[float]]]:
        """Return preview messages or send them only after explicit enablement."""
        if not enabled:
            self._head_reference_sent = False
            return []

        # VRChat aligns the entire OSC tracking space to head/position with no
        # interpolation. Sending that every frame continuously reanchors the
        # source coordinate frame and can make body motion feel locked. Send
        # the reference once per live session, then stream moving hip/feet.
        reference = head if not self._head_reference_sent and head is not None and head.valid else None
        messages = build_tracker_messages(
            pose, mode=self.tracker_mode, head=reference
        )
        if not messages:
            return []
        if reference is not None:
            self._head_reference_sent = True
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
