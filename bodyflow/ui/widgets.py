"""Custom-painted widgets for BodyFlow VR's body and bed previews."""

from __future__ import annotations

import math
from dataclasses import replace

from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from bodyflow.models import BedConfig, EstimatedPose, TrackingFrame, Vec3


class BodyPreviewWidget(QWidget):
    """Stylized estimate preview; deliberately not presented as measured data."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._frame: TrackingFrame | None = None
        self._pose: EstimatedPose | None = None
        self.setMinimumHeight(310)
        self.setMinimumWidth(280)

    def set_pose(self, frame: TrackingFrame, pose: EstimatedPose) -> None:
        self._frame = frame
        self._pose = pose
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt override
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        bounds = self.rect()
        painter.fillRect(bounds, QColor("#111827"))

        grid_pen = QPen(QColor("#202C42"), 1)
        painter.setPen(grid_pen)
        for x in range(20, bounds.width(), 28):
            painter.drawLine(x, 0, x, bounds.height())
        for y in range(18, bounds.height(), 28):
            painter.drawLine(0, y, bounds.width(), y)

        pose = self._pose
        posture = pose.posture if pose else "waiting"
        if pose is not None and pose.valid and pose.skeleton:
            self._paint_skeleton(painter, bounds, pose)
            painter.end()
            return
        painter.setPen(QColor("#8996B4"))
        painter.setFont(QFont("Segoe UI", 9, QFont.Weight.DemiBold))
        painter.drawText(18, 27, "ESTIMATED BODY · LIVE PREVIEW")
        painter.setPen(QColor("#66E0CF"))
        painter.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        painter.drawText(18, 49, posture.replace("_", " ").upper())

        color = QColor("#6DE5D2") if pose and pose.valid else QColor("#77839E")
        glow = QPen(QColor(color.red(), color.green(), color.blue(), 55), 13)
        line = QPen(color, 5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        joint = QColor("#A58BFF")
        center_x = bounds.width() * 0.53
        top_y = bounds.height() * 0.22
        lying = posture.startswith("lying") or posture == "prone"

        painter.setPen(glow)
        if lying:
            head = QPointF(bounds.width() * 0.18, bounds.height() * 0.53)
            shoulder = QPointF(bounds.width() * 0.33, bounds.height() * 0.53)
            hip = QPointF(bounds.width() * 0.53, bounds.height() * 0.53)
            left_foot = QPointF(bounds.width() * 0.82, bounds.height() * 0.44)
            right_foot = QPointF(bounds.width() * 0.82, bounds.height() * 0.62)
            left_hand = QPointF(bounds.width() * 0.37, bounds.height() * 0.29)
            right_hand = QPointF(bounds.width() * 0.37, bounds.height() * 0.76)
        else:
            head = QPointF(center_x, top_y)
            shoulder = QPointF(center_x, bounds.height() * 0.36)
            hip = QPointF(center_x, bounds.height() * 0.59)
            left_foot = QPointF(bounds.width() * 0.42, bounds.height() * 0.88)
            right_foot = QPointF(bounds.width() * 0.64, bounds.height() * 0.88)
            left_hand = QPointF(bounds.width() * 0.30, bounds.height() * 0.58)
            right_hand = QPointF(bounds.width() * 0.76, bounds.height() * 0.58)

        segments = (
            (head, shoulder),
            (shoulder, hip),
            (shoulder, left_hand),
            (shoulder, right_hand),
            (hip, left_foot),
            (hip, right_foot),
        )
        for start, end in segments:
            painter.drawLine(start, end)
        painter.setPen(line)
        for start, end in segments:
            painter.drawLine(start, end)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawEllipse(head, 13, 13)
        for point in (shoulder, hip, left_hand, right_hand, left_foot, right_foot):
            painter.setBrush(joint if point in (shoulder, hip) else color)
            painter.drawEllipse(point, 6, 6)

        if pose is not None:
            painter.setPen(QColor("#8996B4"))
            painter.setFont(QFont("Segoe UI", 8))
            painter.drawText(18, bounds.height() - 17, f"ESTIMATE ONLY · {pose.confidence:.0%} confidence")
        else:
            painter.setPen(QColor("#8996B4"))
            painter.setFont(QFont("Segoe UI", 9))
            painter.drawText(18, bounds.height() - 20, "Start tracking or choose a simulator test")
        painter.end()


    @staticmethod
    def _project_skeleton_point(
        point: Vec3,
        forward: tuple[float, float],
        right: tuple[float, float],
        lying: bool,
    ) -> tuple[float, float]:
        """Project the rig without collapsing its lateral width when supine."""
        along_depth = point.x * right[0] + point.z * right[1]
        along_body = (
            point.x * forward[0] + point.z * forward[1]
            if lying
            else point.x * right[0] + point.z * right[1]
        )
        if lying:
            # Top-down orthographic projection: body length is horizontal and
            # full left/right width is vertical. The previous 0.16 multiplier
            # compressed lateral anatomy into a nearly flat line.
            return along_body, -along_depth
        along_forward = point.x * forward[0] + point.z * forward[1]
        return along_body + 0.35 * along_forward, point.y - 0.16 * along_forward

    @staticmethod
    def _paint_skeleton(painter: QPainter, bounds, pose: EstimatedPose) -> None:
        """Render the inferred rig and show which landmarks are actual VR inputs."""
        joints = {joint.name: joint for joint in pose.skeleton}
        lying = pose.posture.startswith("lying_") or pose.posture == "prone"
        angle = math.radians(pose.hip.rotation.y)
        forward = (math.sin(angle), math.cos(angle))
        right = (math.cos(angle), -math.sin(angle))
        long_axis = forward if lying else right
        depth_axis = right if lying else forward
        samples = []
        for joint in pose.skeleton:
            point = joint.position
            along_depth = point.x * depth_axis[0] + point.z * depth_axis[1]
            along_body = point.x * long_axis[0] + point.z * long_axis[1]
            screen_x, screen_y = BodyPreviewWidget._project_skeleton_point(
                point, forward, right, lying
            )
            samples.append((joint.name, screen_x, screen_y))
        min_x, max_x = min(v[1] for v in samples), max(v[1] for v in samples)
        min_y, max_y = min(v[2] for v in samples), max(v[2] for v in samples)
        span_x, span_y = max(0.30, max_x-min_x), max(0.30, max_y-min_y)
        scale = min(max(80.0, bounds.width()-72.0)/span_x,
                    max(100.0, bounds.height()-112.0)/span_y)
        center_x = (min_x+max_x)*0.5
        points = {
            name: QPointF(bounds.width()*0.5+(x-center_x)*scale,
                          bounds.height()-54.0-(y-min_y)*scale)
            for name,x,y in samples
        }
        painter.fillRect(bounds, QColor("#111827"))
        painter.setPen(QPen(QColor("#202C42"), 1))
        for x in range(20, bounds.width(), 28):
            painter.drawLine(x, 58, x, bounds.height()-32)
        for y in range(72, bounds.height(), 28):
            painter.drawLine(0, y, bounds.width(), y)
        painter.setPen(QColor("#8996B4"))
        painter.setFont(QFont("Segoe UI", 9, QFont.Weight.DemiBold))
        painter.drawText(18, 27, "VIRTUAL SKELETON · HMD + CONTROLLERS")
        painter.setPen(QColor("#66E0CF"))
        painter.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        painter.drawText(18, 49, pose.posture.replace("_", " ").upper())
        if lying:
            # Lying mode intentionally has only hip + feet lower-body anchors.
            bones = (
                ("head", "neck"), ("neck", "chest"), ("chest", "pelvis"),
                ("chest", "left_shoulder"), ("chest", "right_shoulder"),
                ("left_shoulder", "left_elbow"), ("left_elbow", "left_hand"),
                ("right_shoulder", "right_elbow"), ("right_elbow", "right_hand"),
                ("pelvis", "left_foot"), ("pelvis", "right_foot"),
            )
        else:
            bones = (
                ("head","neck"),("neck","chest"),("chest","pelvis"),
                ("chest","left_shoulder"),("chest","right_shoulder"),
                ("left_shoulder","left_elbow"),("left_elbow","left_hand"),
                ("right_shoulder","right_elbow"),("right_elbow","right_hand"),
                ("pelvis","left_hip"),("pelvis","right_hip"),
                ("left_hip","left_knee"),("left_knee","left_ankle"),("left_ankle","left_foot"),("left_foot","left_toe"),
                ("right_hip","right_knee"),("right_knee","right_ankle"),("right_ankle","right_foot"),("right_foot","right_toe"),
            )
        painter.setPen(QPen(QColor("#34415B"), 10, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        for a,b in bones:
            if a in points and b in points: painter.drawLine(points[a], points[b])
        painter.setPen(QPen(QColor("#70DCCB"), 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        for a,b in bones:
            if a in points and b in points: painter.drawLine(points[a], points[b])
        for name,point in points.items():
            source=joints[name].source
            color=QColor("#F4D27C") if source=="hmd" else QColor("#71E5D2") if source=="controller" else QColor("#A58BFF")
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(color)
            radius=9 if source=="hmd" else 6
            painter.drawEllipse(point,radius,radius)
        painter.setPen(QColor("#A8B5CD"))
        painter.setFont(QFont("Segoe UI", 8))
        painter.drawText(18,bounds.height()-17,
                         f"ESTIMATE ONLY · {pose.confidence:.0%} posture confidence · HMD / controller anchors / inferred joints")


class BedMapWidget(QWidget):
    """Top-down bed rectangle with drag-to-move and corner-to-resize editing."""

    bed_changed = Signal(object)

    def __init__(self, bed: BedConfig | None = None, parent=None):
        super().__init__(parent)
        self._bed = bed or BedConfig()
        self._drag_mode: str | None = None
        self._drag_corner: tuple[int, int] | None = None
        self._drag_start_world: tuple[float, float] | None = None
        self._drag_start_bed: BedConfig | None = None
        self._play_area_bounds: tuple[tuple[float, float], ...] = ()
        self._headset_position: tuple[float, float] | None = None
        self._headset_heading_deg = 0.0
        self.setMinimumHeight(300)
        self.setMinimumWidth(300)
        self.setMouseTracking(True)

    @property
    def bed(self) -> BedConfig:
        return self._bed

    def set_bed(self, bed: BedConfig) -> None:
        self._bed = bed
        self.update()

    def set_play_area_bounds(self, points: tuple[tuple[float, float], ...] | list[tuple[float, float]]) -> None:
        """Set the real SteamVR playspace perimeter in BodyFlow floor coordinates."""
        normalized: list[tuple[float, float]] = []
        try:
            for x, z in points:
                x_value, z_value = float(x), float(z)
                if not math.isfinite(x_value) or not math.isfinite(z_value):
                    normalized = []
                    break
                normalized.append((x_value, z_value))
        except (TypeError, ValueError):
            normalized = []
        self._play_area_bounds = tuple(normalized) if len(normalized) == 4 else ()
        self.update()

    def set_headset_position(
        self, position: tuple[float, float] | None, heading_deg: float = 0.0
    ) -> None:
        """Update the live HMD X/Z marker and its current heading arrow."""
        if position is None:
            self._headset_position = None
        else:
            x, z = float(position[0]), float(position[1])
            if math.isfinite(x) and math.isfinite(z) and math.isfinite(heading_deg):
                self._headset_position = (x, z)
                self._headset_heading_deg = heading_deg
            else:
                self._headset_position = None
        self.update()

    def _scale(self) -> float:
        return max(28.0, min((self.width() - 90) / 5.0, (self.height() - 80) / 5.0))

    def _world_to_screen(self, x: float, z: float) -> QPointF:
        scale = self._scale()
        return QPointF(self.width() / 2.0 + x * scale, self.height() / 2.0 - z * scale)

    def _screen_to_world(self, point: QPointF) -> tuple[float, float]:
        scale = self._scale()
        return (
            (point.x() - self.width() / 2.0) / scale,
            (self.height() / 2.0 - point.y()) / scale,
        )

    def _corner_points(self, bed: BedConfig) -> list[tuple[tuple[int, int], QPointF]]:
        if bed.width_m is None or bed.length_m is None:
            return []
        angle = math.radians(bed.heading_deg)
        cosine, sine = math.cos(angle), math.sin(angle)
        corners = []
        for sx, sz in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            local_x = sx * bed.width_m / 2.0
            local_z = sz * bed.length_m / 2.0
            world_x = bed.center_x_m + local_x * cosine + local_z * sine
            world_z = bed.center_z_m - local_x * sine + local_z * cosine
            corners.append(((sx, sz), self._world_to_screen(world_x, world_z)))
        return corners

    def _rotation_handle(self, bed: BedConfig) -> QPointF | None:
        if bed.width_m is None or bed.length_m is None:
            return None
        angle = math.radians(bed.heading_deg)
        distance = bed.length_m / 2.0 + 0.24
        handle_x = bed.center_x_m + math.sin(angle) * distance
        handle_z = bed.center_z_m + math.cos(angle) * distance
        return self._world_to_screen(handle_x, handle_z)

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt override
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#111827"))
        center = self._world_to_screen(0.0, 0.0)
        scale = self._scale()
        painter.setPen(QPen(QColor("#26334B"), 1, Qt.PenStyle.DotLine))
        for offset in range(-4, 5):
            painter.drawLine(QPointF(center.x() + offset * scale, 0), QPointF(center.x() + offset * scale, self.height()))
            painter.drawLine(QPointF(0, center.y() + offset * scale), QPointF(self.width(), center.y() + offset * scale))
        painter.setPen(QColor("#8996B4"))
        painter.setFont(QFont("Segoe UI", 8, QFont.Weight.DemiBold))
        painter.drawText(16, 22, "TOP VIEW · FLOOR COORDINATES")

        if self._play_area_bounds:
            boundary = QPolygonF([self._world_to_screen(x, z) for x, z in self._play_area_bounds])
            painter.setPen(QPen(QColor("#4CDCCB"), 2, Qt.PenStyle.DashLine))
            painter.setBrush(QColor(48, 180, 160, 18))
            painter.drawPolygon(boundary)
            painter.setPen(QColor("#68DCCF"))
            painter.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
            painter.drawText(16, 42, "STEAMVR PLAY AREA")
        else:
            painter.setPen(QColor("#7786A4"))
            painter.setFont(QFont("Segoe UI", 8))
            painter.drawText(16, 42, "STEAMVR BOUNDARY · WAITING FOR CALIBRATION")

        if self._headset_position is not None:
            hmd_x, hmd_z = self._headset_position
            hmd_point = self._world_to_screen(hmd_x, hmd_z)
            angle = math.radians(self._headset_heading_deg)
            arrow_tip = self._world_to_screen(
                hmd_x + math.sin(angle) * 0.28,
                hmd_z + math.cos(angle) * 0.28,
            )
            painter.setPen(QPen(QColor("#F8D477"), 2))
            painter.drawLine(hmd_point, arrow_tip)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#FFE08A"))
            painter.drawEllipse(hmd_point, 7, 7)
            painter.setPen(QColor("#FFE8AE"))
            painter.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
            painter.drawText(QPointF(hmd_point.x() + 10, hmd_point.y() - 8), "HEADSET")

        if self._bed.width_m is None or self._bed.length_m is None:
            painter.setPen(QPen(QColor("#65708B"), 2, Qt.PenStyle.DashLine))
            painter.setBrush(QColor("#202A40"))
            placeholder = QPointF(center.x() - 55, center.y() - 72)
            painter.drawRoundedRect(placeholder.x(), placeholder.y(), 110, 144, 14, 14)
            painter.setPen(QColor("#AEB8D0"))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Enter bed width\nand length to calibrate")
        else:
            corners = self._corner_points(self._bed)
            polygon = QPolygonF([point for _, point in corners])
            painter.setPen(QPen(QColor("#9A84FF"), 3))
            painter.setBrush(QColor(119, 97, 230, 52))
            painter.drawPolygon(polygon)
            bed_center = self._world_to_screen(self._bed.center_x_m, self._bed.center_z_m)
            painter.setPen(QColor("#E3DFFF"))
            painter.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
            painter.drawText(QPointF(bed_center.x() - 28, bed_center.y()), "YOUR BED")
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#72E2D2"))
            painter.drawEllipse(bed_center, 4, 4)
            painter.setBrush(QColor("#C5B7FF"))
            for _, point in corners:
                painter.drawEllipse(point, 6, 6)

            # Mark the pillow/head edge: Set bed here places the HMD at this edge.
            angle = math.radians(self._bed.heading_deg)
            head_x = self._bed.center_x_m - math.sin(angle) * self._bed.length_m / 2.0
            head_z = self._bed.center_z_m - math.cos(angle) * self._bed.length_m / 2.0
            head_edge = self._world_to_screen(head_x, head_z)
            painter.setPen(QPen(QColor("#F2C978"), 3))
            painter.drawLine(corners[0][1], corners[1][1])
            painter.setPen(QColor("#F2D99D"))
            painter.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
            painter.drawText(QPointF(head_edge.x() - 25, head_edge.y() - 9), "PILLOW / HEAD")

            rotation_handle = self._rotation_handle(self._bed)
            if rotation_handle is not None:
                painter.setPen(QPen(QColor("#B39AFF"), 2))
                painter.drawLine(bed_center, rotation_handle)
                painter.setBrush(QColor("#A58BFF"))
                painter.drawEllipse(rotation_handle, 8, 8)
                painter.setPen(QColor("#FFFFFF"))
                painter.setFont(QFont("Segoe UI", 7, QFont.Weight.Bold))
                painter.drawText(QPointF(rotation_handle.x() - 4, rotation_handle.y() + 3), "R")
            painter.setPen(QColor("#8E9BB9"))
            painter.setFont(QFont("Segoe UI", 8))
            painter.drawText(16, self.height() - 15, f"{self._bed.width_m:.2f} m × {self._bed.length_m:.2f} m · {self._bed.height_m:.2f} m high")
        painter.end()

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt override
        if event.button() != Qt.MouseButton.LeftButton:
            return
        point = event.position()
        world = self._screen_to_world(point)
        self._drag_start_world = world
        self._drag_start_bed = self._bed
        self._drag_mode = "move"
        self._drag_corner = None
        rotation_handle = self._rotation_handle(self._bed)
        if rotation_handle is not None and math.hypot(
            point.x() - rotation_handle.x(), point.y() - rotation_handle.y()
        ) <= 16:
            self._drag_mode = "rotate"
        if self._drag_mode != "rotate":
            for corner, screen_point in self._corner_points(self._bed):
                if math.hypot(point.x() - screen_point.x(), point.y() - screen_point.y()) <= 14:
                    self._drag_mode = "resize"
                    self._drag_corner = corner
                    break

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 - Qt override
        if self._drag_mode is None or self._drag_start_world is None or self._drag_start_bed is None:
            return
        current_world = self._screen_to_world(event.position())
        start_x, start_z = self._drag_start_world
        original = self._drag_start_bed
        if self._drag_mode == "rotate":
            delta_x = current_world[0] - original.center_x_m
            delta_z = current_world[1] - original.center_z_m
            if math.hypot(delta_x, delta_z) < 0.08:
                return
            updated = replace(original, heading_deg=math.degrees(math.atan2(delta_x, delta_z)))
        elif self._drag_mode == "move":
            updated = replace(
                original,
                center_x_m=original.center_x_m + current_world[0] - start_x,
                center_z_m=original.center_z_m + current_world[1] - start_z,
            )
        else:
            local_x, local_z = _world_delta_to_bed_local(
                current_world[0] - original.center_x_m,
                current_world[1] - original.center_z_m,
                original.heading_deg,
            )
            updated = replace(
                original,
                width_m=max(0.3, min(5.0, abs(local_x) * 2.0)),
                length_m=max(0.3, min(5.0, abs(local_z) * 2.0)),
                calibrated=True,
            )
        self._bed = updated
        self.update()
        self.bed_changed.emit(updated)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 - Qt override
        self._drag_mode = None
        self._drag_corner = None
        self._drag_start_world = None
        self._drag_start_bed = None


def _world_delta_to_bed_local(dx: float, dz: float, heading_deg: float) -> tuple[float, float]:
    angle = math.radians(heading_deg)
    cosine, sine = math.cos(angle), math.sin(angle)
    return dx * cosine - dz * sine, dx * sine + dz * cosine
