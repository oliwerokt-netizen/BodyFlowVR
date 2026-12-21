"""VRChat OSC tracker message construction and explicitly gated UDP output."""

from __future__ import annotations

import ipaddress
import math
from typing import Any

from .models import EstimatedPose, TrackerPose

try:
    from pythonosc.udp_client import SimpleUDPClient
except ImportError:  # Keep estimator/simulator mode usable without optional setup.
    SimpleUDPClient = None  # type: ignore[assignment,misc]


def build_tracker_messages(pose: EstimatedPose) -> list[tuple[str, list[float]]]:
    """Build six documented VRChat OSC messages for hip and both feet.

    Invalid poses or non-finite tracker coordinates produce no messages, so
    callers cannot accidentally transmit stale or malformed tracker data.
    """
    if not pose.valid:
        return []

    messages: list[tuple[str, list[float]]] = []
    for tracker_id, tracker in (
        (1, pose.hip),
        (3, pose.left_foot),
        (4, pose.right_foot),
    ):
        for suffix, values in (
            ("position", (tracker.position.x, tracker.position.y, tracker.position.z)),
            ("rotation", (tracker.rotation.x, tracker.rotation.y, tracker.rotation.z)),
        ):
            payload = [float(value) for value in values]
            if len(payload) != 3 or not all(math.isfinite(value) for value in payload):
                return []
            messages.append((f"/tracking/trackers/{tracker_id}/{suffix}", payload))
    return messages


class OscSender:
    """Send VRChat tracker messages to loopback only; live mode is opt-in."""

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 9000,
        dry_run: bool = True,
    ):
        if not _is_loopback(host):
            raise ValueError("OSC output is restricted to localhost/loopback.")
        if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
            raise ValueError("OSC port must be an integer between 1 and 65535.")

        self.host = host
        self.port = port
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
        messages = build_tracker_messages(pose)
        if not messages:
            return []
        if self.dry_run:
            return messages
        if self._client is None:
            raise RuntimeError("OSC sender is closed; create a new sender to transmit.")
        for address, payload in messages:
            self._client.send_message(address, payload)
        return messages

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
