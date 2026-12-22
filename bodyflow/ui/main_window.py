"""Main BodyFlow VR desktop application window."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import platform

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from bodyflow.config import load_config, save_config
from bodyflow.estimator import PoseEstimator
from bodyflow.geometry import place_bed_from_headset
from bodyflow.models import AppConfig, BedConfig
from bodyflow.osc import OscSender, build_tracker_messages
from bodyflow.pipeline import TrackingPipeline
from bodyflow.simulator import SCENARIOS, SimulatorPoseSource
from bodyflow.steamvr import OpenVRPoseSource
from bodyflow.ui.widgets import BedMapWidget, BodyPreviewWidget


class _UiRelay(QObject):
    frame_ready = Signal(object, object)
    status_changed = Signal(str)


class MainWindow(QMainWindow):
    """Dashboard, calibration, bed setup, lying controls, and repeatable tests."""

    def __init__(
        self,
        config: AppConfig | None = None,
        profile_path: str | Path | None = None,
        demo: bool = False,
    ):
        super().__init__()
        self.setWindowTitle("BodyFlow VR · Full Body Estimation")
        self.resize(1320, 850)
        self.setMinimumSize(1080, 720)
        self.profile_path = Path(profile_path) if profile_path else default_profile_path()
        self.config = config or load_config(self.profile_path)
        self.demo = bool(demo)
        source = SimulatorPoseSource() if self.demo else OpenVRPoseSource()
        # Simulator output is permanently dry-run. Real hardware uses a loopback
        # sender but remains disabled until the user checks the live-output box.
        sender = OscSender(
            self.config.osc_host,
            self.config.osc_port,
            dry_run=self.demo,
            tracker_mode=self.config.osc_tracker_mode,
        )
        self.pipeline = TrackingPipeline(source, PoseEstimator(self.config), sender)
        self._relay = _UiRelay(self)
        self.pipeline.frame_ready.connect(lambda frame, pose: self._relay.frame_ready.emit(frame, pose))
        self.pipeline.status_changed.connect(lambda message: self._relay.status_changed.emit(message))
        self._relay.frame_ready.connect(self._on_frame_ready)
        self._relay.status_changed.connect(self._on_status_changed)
        self._build_ui()
        self._load_config_into_controls(self.config)
        self._status_timer = QTimer(self)
        self._status_timer.timeout.connect(self._refresh_status)
        self._status_timer.start(250)

    def _build_ui(self) -> None:
        self.setStyleSheet(_APP_STYLE)
        central = QWidget()
        self.setCentralWidget(central)
        outer = QHBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(218)
        side_layout = QVBoxLayout(sidebar)
        side_layout.setContentsMargins(18, 24, 18, 20)
        side_layout.setSpacing(10)
        logo = QLabel("◈  BODYFLOW")
        logo.setObjectName("Logo")
        side_layout.addWidget(logo)
        subtitle = QLabel("VR TRACKING STUDIO")
        subtitle.setObjectName("SidebarSubtitle")
        side_layout.addWidget(subtitle)
        side_layout.addSpacing(28)

        self.pages = QStackedWidget()
        self.page_buttons: list[QPushButton] = []
        page_specs = [
            ("⌂", "Dashboard"),
            ("◎", "Calibration"),
            ("▧", "Bed setup"),
            ("↻", "Lying behavior"),
            ("▶", "Testing"),
        ]
        for index, (symbol, label) in enumerate(page_specs):
            button = QPushButton(f"{symbol}   {label}")
            button.setObjectName("NavButton")
            button.setCheckable(True)
            button.clicked.connect(lambda checked=False, i=index: self._show_page(i))
            side_layout.addWidget(button)
            self.page_buttons.append(button)
        side_layout.addStretch(1)
        side_note = QLabel("TRACKERLESS ESTIMATION\n\nHeadset + controller input\nNo physical trackers required")
        side_note.setObjectName("SidebarNote")
        side_note.setWordWrap(True)
        side_layout.addWidget(side_note)

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(28, 22, 28, 24)
        content_layout.setSpacing(18)
        topbar = QHBoxLayout()
        top_titles = QVBoxLayout()
        self.page_title = QLabel("Dashboard")
        self.page_title.setObjectName("PageTitle")
        self.page_caption = QLabel("Estimate your body pose and preview your VRChat trackers.")
        self.page_caption.setObjectName("PageCaption")
        top_titles.addWidget(self.page_title)
        top_titles.addWidget(self.page_caption)
        topbar.addLayout(top_titles)
        topbar.addStretch(1)
        self.global_status = QLabel("NOT CONNECTED")
        self.global_status.setObjectName("StatusPill")
        topbar.addWidget(self.global_status, alignment=Qt.AlignmentFlag.AlignVCenter)
        content_layout.addLayout(topbar)

        self.pages.addWidget(self._build_dashboard())
        self.pages.addWidget(self._build_calibration())
        self.pages.addWidget(self._build_bed_setup())
        self.pages.addWidget(self._build_lying_page())
        self.pages.addWidget(self._build_testing_page())
        content_layout.addWidget(self.pages, 1)

        outer.addWidget(sidebar)
        outer.addWidget(content, 1)
        self._show_page(0)

    def _build_dashboard(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(16)
        stats = QGridLayout()
        stats.setHorizontalSpacing(14)
        stats.setVerticalSpacing(14)
        self.headset_value = self._stat_card("HEADSET", "Quest 2 / SteamVR", "Waiting for connection", 0)
        self.posture_value = self._stat_card("ESTIMATED POSTURE", "—", "No pose sample yet", 1)
        self.confidence_value = self._stat_card("CONFIDENCE", "—", "Estimates are not sensor readings", 2)
        stats.addWidget(self.headset_value, 0, 0)
        stats.addWidget(self.posture_value, 0, 1)
        stats.addWidget(self.confidence_value, 0, 2)
        layout.addLayout(stats)

        preview_card = self._card("LIVE BODY PREVIEW", "Connected virtual skeleton · real input anchors and inferred joints shown separately")
        preview_content = self._card_body(preview_card)
        preview_layout = QVBoxLayout(preview_content)
        self.body_preview = BodyPreviewWidget()
        preview_layout.addWidget(self.body_preview)
        layout.addWidget(preview_card, 1)

        quick_card = self._card("QUICK SETUP", "Open the settings pages to edit your body proportions, bed measurements, and lying behavior")
        self.dashboard_quick_links = self._card_body(quick_card)
        quick_layout = QHBoxLayout(self.dashboard_quick_links)
        quick_layout.setContentsMargins(0, 0, 0, 0)
        self.edit_body_button = QPushButton("Edit body profile")
        self.edit_body_button.clicked.connect(lambda: self._show_page(1))
        self.calibrate_bed_button = QPushButton("Calibrate bed")
        self.calibrate_bed_button.clicked.connect(lambda: self._show_page(2))
        self.tune_lying_button = QPushButton("Tune lying behavior")
        self.tune_lying_button.clicked.connect(lambda: self._show_page(3))
        quick_layout.addWidget(self.edit_body_button)
        quick_layout.addWidget(self.calibrate_bed_button)
        quick_layout.addWidget(self.tune_lying_button)
        quick_layout.addStretch(1)
        layout.addWidget(quick_card)

        controls_card = self._card("TRACKING CONTROL", "Start a preview, stop tracking, or enable local VRChat OSC output")
        controls_content = self._card_body(controls_card)
        controls_layout = QVBoxLayout(controls_content)
        controls = QHBoxLayout()
        self.start_button = QPushButton("▶  Start tracking")
        self.start_button.setObjectName("PrimaryButton")
        self.start_button.clicked.connect(self.pipeline.start)
        self.stop_button = QPushButton("■  Stop")
        self.stop_button.clicked.connect(self._stop_tracking)
        self.osc_checkbox = QCheckBox("Enable live OSC output")
        self.osc_checkbox.setChecked(False)
        self.osc_checkbox.toggled.connect(self.pipeline.set_osc_enabled)
        if self.demo:
            self.osc_checkbox.setText("Preview OSC messages (dry-run only)")
        controls.addWidget(self.start_button)
        controls.addWidget(self.stop_button)
        controls.addSpacing(18)
        controls.addWidget(self.osc_checkbox)
        self.osc_mode_combo = QComboBox()
        self.osc_mode_combo.addItem("Safe · hip + feet", "safe")
        self.osc_mode_combo.addItem("Extended · 8 virtual points", "extended")
        self.osc_mode_combo.setToolTip("Extended mode sends estimated chest, knees and elbows too. Check the preview before using it.")
        self.osc_mode_combo.currentIndexChanged.connect(self._on_osc_tracker_mode_changed)
        controls.addWidget(QLabel("Tracker output"))
        controls.addWidget(self.osc_mode_combo)
        controls.addStretch(1)
        self.osc_state = QLabel("OSC OFF · 127.0.0.1:9000")
        self.osc_state.setObjectName("MutedLabel")
        controls.addWidget(self.osc_state)
        controls_layout.addLayout(controls)

        gogo_row = QHBoxLayout()
        self.gogo_loco_checkbox = QCheckBox("Auto GoGo Loco Laydown")
        self.gogo_loco_checkbox.setToolTip(
            "When lying is detected, send a GoGo Loco Laydown+ button through VRChat OSC. "
            "Requires an avatar with the GoGo Loco Laydown+ menu."
        )
        self.gogo_loco_checkbox.toggled.connect(self._on_gogo_loco_options_changed)
        self.gogo_loco_pose_combo = QComboBox()
        self.gogo_loco_pose_combo.addItem("Long relax · VRCEmote 237", 237)
        self.gogo_loco_pose_combo.addItem("Side legs forward · VRCEmote 235", 235)
        self.gogo_loco_pose_combo.setToolTip(
            "Choose a direct Laydown+ pose from the public GoGo Loco menu."
        )
        self.gogo_loco_pose_combo.currentIndexChanged.connect(self._on_gogo_loco_options_changed)
        gogo_row.addWidget(self.gogo_loco_checkbox)
        gogo_row.addWidget(QLabel("Laydown pose"))
        gogo_row.addWidget(self.gogo_loco_pose_combo)
        gogo_row.addStretch(1)
        controls_layout.addLayout(gogo_row)
        gogo_hint = QLabel(
            "Requires GoGo Loco on your avatar. The option only sends the avatar action when live OSC is enabled."
        )
        gogo_hint.setObjectName("MutedLabel")
        gogo_hint.setWordWrap(True)
        controls_layout.addWidget(gogo_hint)
        layout.addWidget(controls_card)
        return page

    def _build_calibration(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        profile = self._card("BODY PROFILE", "Your height scales the estimated hip, leg and stance proportions")
        profile_content = self._card_body(profile)
        grid = QGridLayout(profile_content)
        self.height_input = self._spin(80.0, 250.0, 173.5, 1)
        grid.addWidget(self._field_label("Body height (cm)"), 0, 0)
        grid.addWidget(self.height_input, 0, 1)
        self.hip_ratio_input = self._spin(0.1, 0.8, 0.44, 2)
        self.leg_ratio_input = self._spin(0.25, 0.7, 0.50, 2)
        self.stance_ratio_input = self._spin(0.05, 0.35, 0.16, 2)
        grid.addWidget(self._field_label("Hip-from-head ratio"), 1, 0)
        grid.addWidget(self.hip_ratio_input, 1, 1)
        grid.addWidget(self._field_label("Leg length ratio"), 2, 0)
        grid.addWidget(self.leg_ratio_input, 2, 1)
        grid.addWidget(self._field_label("Stance width ratio"), 3, 0)
        grid.addWidget(self.stance_ratio_input, 3, 1)
        layout.addWidget(profile)

        capture = self._card("REFERENCE CAPTURE", "Capture your natural standing height and neutral lying direction")
        capture_content = self._card_body(capture)
        buttons = QHBoxLayout(capture_content)
        standing = QPushButton("Capture standing height")
        standing.clicked.connect(self._capture_standing)
        neutral = QPushButton("Capture neutral heading")
        neutral.clicked.connect(self._capture_neutral_heading)
        buttons.addWidget(standing)
        buttons.addWidget(neutral)
        buttons.addStretch(1)
        layout.addWidget(capture)
        save = QPushButton("Save calibration profile")
        save.setObjectName("PrimaryButton")
        save.clicked.connect(self._save_profile)
        layout.addWidget(save, alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addStretch(1)
        return page

    def _build_bed_setup(self) -> QWidget:
        page = QWidget()
        layout = QHBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        map_card = self._card(
            "ROOM + BED MAP",
            "Teal outline = SteamVR boundary · Yellow dot = headset · Purple = bed. Drag the bed to move, its R handle to rotate, and corners to resize.",
        )
        map_content = self._card_body(map_card)
        map_layout = QVBoxLayout(map_content)
        self.bed_map = BedMapWidget(self.config.bed)
        self.bed_map.bed_changed.connect(self._on_bed_map_changed)
        map_layout.addWidget(self.bed_map)
        layout.addWidget(map_card, 3)

        settings = self._card(
            "QUICK BED CALIBRATION",
            "Lie on your pillow, face toward your feet, then press Set bed here. It places the headset at the head end.",
        )
        settings_content = self._card_body(settings)
        form = QGridLayout(settings_content)
        self.bed_width_input = QLineEdit()
        self.bed_width_input.setPlaceholderText("Default 1.00 m")
        self.bed_length_input = QLineEdit()
        self.bed_length_input.setPlaceholderText("Default 2.00 m")
        self.bed_height_input = self._spin(0.0, 150.0, 45.0, 1, suffix=" cm")
        self.bed_head_height_input = self._spin(20.0, 200.0, 60.0, 1, suffix=" cm")
        self.bed_head_height_input.setToolTip(
            "When the headset enters the bed zone at or below this floor height, the avatar locks on its back regardless of head direction. The bed zone allows 20 cm of movement around the outline, and after lock-on it tolerates up to 18 cm above this height so looking up does not unlock it. Try 50 cm for a 45 cm mattress and a 47 cm pillow/headset position."
        )
        self.bed_center_x_input = self._spin(-10.0, 10.0, 0.0, 2, suffix=" m")
        self.bed_center_z_input = self._spin(-10.0, 10.0, 0.0, 2, suffix=" m")
        self.bed_heading_input = self._spin(-180.0, 180.0, 0.0, 1, suffix="°")
        for row, (label, widget) in enumerate((
            ("Width (m)", self.bed_width_input),
            ("Length (m)", self.bed_length_input),
            ("Mattress height from floor", self.bed_height_input),
            ("Head height limit from floor", self.bed_head_height_input),
            ("Center X", self.bed_center_x_input),
            ("Center Z", self.bed_center_z_input),
            ("Heading", self.bed_heading_input),
        )):
            form.addWidget(self._field_label(label), row, 0)
            form.addWidget(widget, row, 1)

        apply_button = QPushButton("Apply bed measurements")
        apply_button.clicked.connect(self._apply_bed_inputs)
        form.addWidget(apply_button, 7, 0, 1, 2)
        self.set_bed_here_button = QPushButton("Set bed here")
        self.set_bed_here_button.setObjectName("PrimaryButton")
        self.set_bed_here_button.setToolTip(
            "Lie on the pillow and face toward your feet. Captures headset position and heading."
        )
        self.set_bed_here_button.clicked.connect(self._place_bed_here)
        form.addWidget(self.set_bed_here_button, 8, 0, 1, 2)
        save = QPushButton("Save bed setup")
        save.setObjectName("PrimaryButton")
        save.clicked.connect(self._save_profile)
        form.addWidget(save, 9, 0, 1, 2)
        layout.addWidget(settings, 2)
        return page

    def _build_lying_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        card = self._card("HEAD-TURN SIDE ROLL", "Turn your head while lying down to smoothly roll the estimated body")
        card_content = self._card_body(card)
        grid = QGridLayout(card_content)
        self.side_roll_checkbox = QCheckBox("Enable head-turn-to-side-roll")
        self.side_roll_checkbox.setChecked(True)
        self.deadzone_input = self._spin(0.0, 90.0, 12.0, 1, suffix="°")
        self.sensitivity_input = self._spin(0.05, 4.0, 1.0, 2, suffix="×")
        self.smoothing_input = self._spin(0.01, 1.0, 0.25, 2)
        self.smoothing_input.setToolTip(
            "Adaptive smoothing for tracker positions and body rotation. Lower values reduce jitter more; higher values respond faster. One-frame posture flicker is filtered automatically."
        )
        grid.addWidget(self.side_roll_checkbox, 0, 0, 1, 2)
        for row, (label, widget) in enumerate((
            ("Head-turn deadzone", self.deadzone_input),
            ("Side-roll sensitivity", self.sensitivity_input),
            ("Movement smoothing", self.smoothing_input),
        ), start=1):
            grid.addWidget(self._field_label(label), row, 0)
            grid.addWidget(widget, row, 1)
        layout.addWidget(card)
        info = self._card("HOW IT WORKS", "Outside the bed zone, the estimator uses your captured neutral heading and can map head yaw to estimated side-roll. Inside the bed head-height zone, the avatar is locked on its back and follows the saved bed heading; looking around cannot roll or flip the body.")
        layout.addWidget(info)
        save = QPushButton("Save lying settings")
        save.setObjectName("PrimaryButton")
        save.clicked.connect(self._save_profile)
        layout.addWidget(save, alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addStretch(1)
        return page

    def _build_testing_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        card = self._card("POSE TEST LAB", "Run the scenarios as often and as long as you like")
        card_content = self._card_body(card)
        controls = QHBoxLayout(card_content)
        self.scenario_combo = QComboBox()
        self.scenario_combo.addItems(SCENARIOS)
        self.scenario_combo.currentTextChanged.connect(self._on_scenario_changed)
        use_simulator = QPushButton("Switch to simulator")
        use_simulator.clicked.connect(self._switch_to_simulator)
        controls.addWidget(QLabel("Scenario"))
        controls.addWidget(self.scenario_combo, 1)
        controls.addWidget(use_simulator)
        layout.addWidget(card)

        preview = self._card("OUTPUT DIAGNOSTICS", "Tracker positions are estimates. Review the OSC addresses before enabling live output.")
        preview_content = self._card_body(preview)
        preview_layout = QVBoxLayout(preview_content)
        self.diagnostic_label = QLabel("No test sample yet.")
        self.diagnostic_label.setObjectName("DiagnosticText")
        self.diagnostic_label.setWordWrap(True)
        preview_layout.addWidget(self.diagnostic_label)
        self.message_label = QLabel("OSC messages will appear here in dry-run preview.")
        self.message_label.setObjectName("CodePanel")
        self.message_label.setWordWrap(True)
        preview_layout.addWidget(self.message_label)
        layout.addWidget(preview)
        actions = QHBoxLayout()
        run = QPushButton("▶  Start / continue test")
        run.setObjectName("PrimaryButton")
        run.clicked.connect(self.pipeline.start)
        stop = QPushButton("Stop test")
        stop.clicked.connect(self._stop_tracking)
        dry_run = QPushButton("Preview OSC now")
        dry_run.clicked.connect(self._preview_osc)
        actions.addWidget(run)
        actions.addWidget(stop)
        actions.addWidget(dry_run)
        actions.addStretch(1)
        layout.addLayout(actions)
        layout.addStretch(1)
        return page

    def _stat_card(self, heading: str, value: str, caption: str, index: int) -> QFrame:
        card = self._card(heading, caption)
        card.setMinimumHeight(112)
        layout = card.layout()
        value_label = QLabel(value)
        value_label.setObjectName("StatValue")
        layout.insertWidget(1, value_label)
        if index == 0:
            self.headset_stat = value_label
        elif index == 1:
            self.posture_stat = value_label
        else:
            self.confidence_stat = value_label
        return card

    @staticmethod
    def _card(title: str, subtitle: str = "") -> QFrame:
        card = QFrame()
        card.setObjectName("Card")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 16, 18, 18)
        layout.setSpacing(10)
        heading = QLabel(title)
        heading.setObjectName("CardHeading")
        layout.addWidget(heading)
        if subtitle:
            caption = QLabel(subtitle)
            caption.setObjectName("MutedLabel")
            caption.setWordWrap(True)
            layout.addWidget(caption)
        return card

    @staticmethod
    def _card_body(card: QFrame) -> QWidget:
        """Append a child content container to a card's existing title layout.

        Each Card owns one outer QVBoxLayout created in _card(). Feature
        widgets get their own layout on this child container, never a second
        layout directly on the QFrame.
        """
        body = QWidget(card)
        body.setObjectName("CardBody")
        card_layout = card.layout()
        if card_layout is None:  # defensive: _card() always creates it
            raise RuntimeError("Card is missing its outer layout")
        card_layout.addWidget(body)
        return body

    @staticmethod
    def _field_label(label: str) -> QLabel:
        result = QLabel(label)
        result.setObjectName("FieldLabel")
        return result

    @staticmethod
    def _spin(minimum: float, maximum: float, value: float, decimals: int, suffix: str = "") -> QDoubleSpinBox:
        result = QDoubleSpinBox()
        result.setRange(minimum, maximum)
        result.setDecimals(decimals)
        result.setValue(value)
        result.setSuffix(suffix)
        result.setMinimumWidth(120)
        return result

    def _show_page(self, index: int) -> None:
        self.pages.setCurrentIndex(index)
        for i, button in enumerate(self.page_buttons):
            button.setChecked(i == index)
        title = ("Dashboard", "Calibration", "Bed setup", "Lying behavior", "Testing")[index]
        caption = (
            "Estimate your body pose and preview your VRChat trackers.",
            "Set your height and body proportions for more consistent estimates.",
            "Calibrate the mattress surface and the bed's position in your playspace.",
            "Tune the smooth head-turn-to-side-roll behavior.",
            "Repeat posture tests, inspect tracker values and preview OSC messages.",
        )[index]
        self.page_title.setText(title)
        self.page_caption.setText(caption)

    def _load_config_into_controls(self, config: AppConfig) -> None:
        self.height_input.setValue(config.height_m * 100.0)
        self.hip_ratio_input.setValue(config.body.hip_from_head_ratio)
        self.leg_ratio_input.setValue(config.body.leg_length_ratio)
        self.stance_ratio_input.setValue(config.body.stance_width_ratio)
        bed = config.bed
        self.bed_width_input.setText("" if bed.width_m is None else f"{bed.width_m:.2f}")
        self.bed_length_input.setText("" if bed.length_m is None else f"{bed.length_m:.2f}")
        self.bed_height_input.setValue(bed.height_m * 100.0)
        self.bed_head_height_input.setValue(bed.head_height_limit_m * 100.0)
        self.bed_center_x_input.setValue(bed.center_x_m)
        self.bed_center_z_input.setValue(bed.center_z_m)
        self.bed_heading_input.setValue(bed.heading_deg)
        self.bed_map.set_bed(bed)
        self.side_roll_checkbox.setChecked(config.side_roll_enabled)
        self.deadzone_input.setValue(config.side_roll_deadzone_deg)
        self.sensitivity_input.setValue(config.side_roll_sensitivity)
        self.smoothing_input.setValue(config.smoothing)
        mode_index = self.osc_mode_combo.findData(config.osc_tracker_mode)
        self.osc_mode_combo.setCurrentIndex(max(0, mode_index))
        self.pipeline.sender.tracker_mode = config.osc_tracker_mode
        self.gogo_loco_checkbox.setChecked(config.gogo_loco_auto_laydown)
        gogo_index = self.gogo_loco_pose_combo.findData(config.gogo_loco_laydown_value)
        self.gogo_loco_pose_combo.setCurrentIndex(max(0, gogo_index))

    def _on_gogo_loco_options_changed(self, *_args) -> None:
        """Apply avatar-animation options immediately; profile save persists them."""
        updated = replace(
            self.config,
            gogo_loco_auto_laydown=self.gogo_loco_checkbox.isChecked(),
            gogo_loco_laydown_value=int(self.gogo_loco_pose_combo.currentData() or 237),
        )
        self.config = updated
        self.pipeline.estimator.config = updated

    def _settings_from_controls(self) -> AppConfig:
        width = _optional_positive_float(self.bed_width_input.text())
        length = _optional_positive_float(self.bed_length_input.text())
        bed = BedConfig(
            width_m=width,
            length_m=length,
            center_x_m=self.bed_center_x_input.value(),
            center_z_m=self.bed_center_z_input.value(),
            heading_deg=self.bed_heading_input.value(),
            height_m=self.bed_height_input.value() / 100.0,
            calibrated=width is not None and length is not None,
            head_height_limit_m=self.bed_head_height_input.value() / 100.0,
        )
        return AppConfig(
            height_m=self.height_input.value() / 100.0,
            bed=bed,
            body=replace(
                self.config.body,
                hip_from_head_ratio=self.hip_ratio_input.value(),
                leg_length_ratio=self.leg_ratio_input.value(),
                stance_width_ratio=self.stance_ratio_input.value(),
            ),
            osc_host=self.config.osc_host,
            osc_port=self.config.osc_port,
            update_hz=self.config.update_hz,
            smoothing=self.smoothing_input.value(),
            side_roll_enabled=self.side_roll_checkbox.isChecked(),
            side_roll_deadzone_deg=self.deadzone_input.value(),
            side_roll_sensitivity=self.sensitivity_input.value(),
            osc_enabled=False,
            osc_tracker_mode=str(self.osc_mode_combo.currentData() or "safe"),
            gogo_loco_auto_laydown=self.gogo_loco_checkbox.isChecked(),
            gogo_loco_laydown_value=int(self.gogo_loco_pose_combo.currentData() or 237),
        )

    def _save_profile(self) -> None:
        try:
            config = self._settings_from_controls()
            save_config(self.profile_path, config)
        except (OSError, ValueError) as exc:
            self._on_status_changed(f"Could not save profile: {exc}")
            return
        self.config = config
        self.pipeline.sender.tracker_mode = config.osc_tracker_mode
        self.pipeline.estimator = PoseEstimator(config)
        self.bed_map.set_bed(config.bed)
        self._on_status_changed(f"Profile saved · {self.profile_path}")

    def _apply_bed_inputs(self) -> None:
        try:
            config = self._settings_from_controls()
        except ValueError as exc:
            self._on_status_changed(str(exc))
            return
        self.config = config
        self.bed_map.set_bed(config.bed)
        self.pipeline.estimator = PoseEstimator(config)

    def _on_bed_map_changed(self, bed: BedConfig) -> None:
        self.bed_width_input.setText(f"{bed.width_m:.2f}" if bed.width_m is not None else "")
        self.bed_length_input.setText(f"{bed.length_m:.2f}" if bed.length_m is not None else "")
        self.bed_center_x_input.setValue(bed.center_x_m)
        self.bed_center_z_input.setValue(bed.center_z_m)
        self.bed_heading_input.setValue(bed.heading_deg)
        self.config = replace(self.config, bed=bed)
        self.pipeline.estimator = PoseEstimator(self.config)

    def _place_bed_here(self) -> None:
        """Use the current headset pose as the pillow/head end of the bed."""
        frame = self.pipeline.last_frame
        if frame is None or not frame.connected or not frame.hmd.valid:
            self._on_status_changed("Start tracking and wait for a valid headset pose before setting the bed.")
            return
        try:
            current_bed = self._settings_from_controls().bed
            bed = place_bed_from_headset(
                current_bed,
                hmd_x_m=frame.hmd.position.x,
                hmd_z_m=frame.hmd.position.z,
                heading_deg=frame.hmd.rotation.y,
            )
        except (ValueError, TypeError) as exc:
            self._on_status_changed(f"Could not place bed: {exc}")
            return

        self.config = replace(self.config, bed=bed)
        self.bed_width_input.setText(f"{bed.width_m:.2f}")
        self.bed_length_input.setText(f"{bed.length_m:.2f}")
        self.bed_center_x_input.setValue(bed.center_x_m)
        self.bed_center_z_input.setValue(bed.center_z_m)
        self.bed_heading_input.setValue(bed.heading_deg)
        self.bed_map.set_bed(bed)
        self.pipeline.estimator = PoseEstimator(self.config)
        self._on_status_changed(
            "Bed placed from headset. The headset is at the pillow/head edge; adjust the outline and save."
        )

    def _refresh_bed_map_tracking(self) -> None:
        """Refresh SteamVR boundary data without making the room setup mandatory."""
        source = self.pipeline.source
        reader = getattr(source, "get_play_area_bounds", None)
        bounds = reader() if callable(reader) else ()
        self.bed_map.set_play_area_bounds(bounds)

    def _capture_standing(self) -> None:
        if self.pipeline.last_frame is not None:
            self.pipeline.estimator.capture_standing_reference(self.pipeline.last_frame)
            self._on_status_changed("Standing reference captured from the current headset height.")
        else:
            self._on_status_changed("Start tracking before capturing a standing reference.")

    def _capture_neutral_heading(self) -> None:
        if self.pipeline.last_frame is not None:
            self.pipeline.estimator.capture_neutral_heading(self.pipeline.last_frame)
            self._on_status_changed("Neutral heading captured.")
        else:
            self._on_status_changed("Start tracking before capturing a neutral heading.")

    def _capture_bed_center(self) -> None:
        frame = self.pipeline.last_frame
        if frame is None or not frame.hmd.valid:
            self._on_status_changed("No valid headset pose. Start tracking first.")
            return
        bed = replace(
            self.config.bed,
            center_x_m=frame.hmd.position.x,
            center_z_m=frame.hmd.position.z,
            calibrated=self.config.bed.width_m is not None and self.config.bed.length_m is not None,
        )
        self.config = replace(self.config, bed=bed)
        self.bed_map.set_bed(bed)
        self.bed_center_x_input.setValue(bed.center_x_m)
        self.bed_center_z_input.setValue(bed.center_z_m)
        self.pipeline.estimator = PoseEstimator(self.config)

    def _capture_bed_heading(self) -> None:
        frame = self.pipeline.last_frame
        if frame is None or not frame.hmd.valid:
            self._on_status_changed("No valid headset pose. Start tracking first.")
            return
        bed = replace(self.config.bed, heading_deg=frame.hmd.rotation.y)
        self.config = replace(self.config, bed=bed)
        self.bed_map.set_bed(bed)
        self.bed_heading_input.setValue(bed.heading_deg)
        self.pipeline.estimator = PoseEstimator(self.config)

    def _stop_tracking(self) -> None:
        self.osc_checkbox.setChecked(False)
        self.pipeline.stop()

    def _on_osc_tracker_mode_changed(self, index: int) -> None:
        mode = str(self.osc_mode_combo.currentData() or "safe")
        self.pipeline.sender.tracker_mode = mode
        self.config = replace(self.config, osc_tracker_mode=mode)
        self._on_status_changed(f"OSC output mode: {mode}")

    def _on_scenario_changed(self, scenario: str) -> None:
        if isinstance(self.pipeline.source, SimulatorPoseSource):
            try:
                self.pipeline.set_simulator_scenario(scenario)
            except ValueError as exc:
                self._on_status_changed(str(exc))

    def _switch_to_simulator(self) -> None:
        self.pipeline.stop()
        self.pipeline.sender.close()
        self.pipeline.sender = OscSender(self.config.osc_host, self.config.osc_port, dry_run=True, tracker_mode=self.config.osc_tracker_mode)
        self.pipeline.source = SimulatorPoseSource(self.scenario_combo.currentText())
        self.pipeline.estimator = PoseEstimator(self._settings_from_controls())
        self.demo = True
        self.osc_checkbox.setText("Preview OSC messages (dry-run only)")
        self.osc_checkbox.setChecked(False)
        self._on_status_changed("Simulator mode · OSC is dry-run only.")

    def _preview_osc(self) -> None:
        pose = self.pipeline.last_pose
        if pose is None:
            self._on_status_changed("Run a posture test before previewing OSC.")
            return
        # Preview is always local; it must never bypass the live-output checkbox.
        messages = build_tracker_messages(pose, mode=self.pipeline.sender.tracker_mode)
        self.message_label.setText("\n".join(f"{address}  {payload}" for address, payload in messages) or "No valid tracker messages for this pose.")

    def _on_frame_ready(self, frame, pose) -> None:
        self.body_preview.set_pose(frame, pose)
        if frame.connected and frame.hmd.valid:
            self.bed_map.set_headset_position(
                (frame.hmd.position.x, frame.hmd.position.z), frame.hmd.rotation.y
            )
        else:
            self.bed_map.set_headset_position(None)
        self.posture_stat.setText(pose.posture.replace("_", " ").title())
        self.confidence_stat.setText(f"{pose.confidence:.0%}" if pose.valid else "—")
        self.headset_stat.setText("Connected" if frame.connected and frame.hmd.valid else "Not connected")
        self.diagnostic_label.setText(pose.diagnostic)
        messages = self.pipeline.last_messages
        if messages:
            self.message_label.setText("\n".join(f"{address}  {payload}" for address, payload in messages))

    def _on_status_changed(self, message: str) -> None:
        self.global_status.setText(message.upper()[:42])
        self.global_status.setToolTip(message)
        self.osc_state.setText(
            f"OSC {'ON' if self.pipeline.osc_enabled else 'OFF'} · {self.config.osc_host}:{self.config.osc_port}"
            + (" · DRY RUN" if self.demo else "")
        )

    def _refresh_status(self) -> None:
        self._refresh_bed_map_tracking()
        if self.pipeline.last_pose is not None:
            pose = self.pipeline.last_pose
            if pose.valid:
                self.posture_stat.setText(pose.posture.replace("_", " ").title())
                self.confidence_stat.setText(f"{pose.confidence:.0%}")

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt override
        self._status_timer.stop()
        self.pipeline.close()
        event.accept()


def default_profile_path() -> Path:
    if platform.system() == "Windows":
        base = Path.home() / "AppData" / "Local" / "BodyFlowVR"
    else:
        base = Path.home() / ".config" / "bodyflow-vr"
    return base / "profile.json"


def _optional_positive_float(value: str) -> float | None:
    stripped = value.strip()
    if not stripped:
        return None
    try:
        parsed = float(stripped.replace(",", "."))
    except ValueError as exc:
        raise ValueError("Bed width and length must be numbers in metres.") from exc
    if not 0.3 <= parsed <= 5.0:
        raise ValueError("Bed width and length must be between 0.3 m and 5 m.")
    return parsed


_APP_STYLE = """
QMainWindow, QWidget { background: #0c1220; color: #e8edf8; font-family: 'Segoe UI'; font-size: 10pt; }
#Sidebar { background: #10192a; border-right: 1px solid #26334b; }
#Logo { color: #f0edff; font-size: 17pt; font-weight: 800; letter-spacing: 1px; }
#SidebarSubtitle { color: #7887a6; font-size: 8pt; font-weight: 700; letter-spacing: 2px; }
#SidebarNote { color: #7887a6; font-size: 8.5pt; padding: 14px; background: #151f32; border-radius: 12px; }
#NavButton { text-align: left; color: #9aa8c3; background: transparent; padding: 12px 14px; border: 0; border-radius: 9px; font-weight: 600; }
#NavButton:hover { background: #1a2740; color: #ffffff; }
#NavButton:checked { background: #28204b; color: #c8baff; border-left: 3px solid #9278ff; }
#PageTitle { font-size: 22pt; font-weight: 750; color: #f4f6ff; }
#PageCaption { color: #8d9ab5; font-size: 9.5pt; }
#StatusPill { background: #1a2940; color: #79e1d2; border: 1px solid #29415b; border-radius: 12px; padding: 8px 12px; font-size: 8pt; font-weight: 700; }
#Card { background: #151f32; border: 1px solid #26344d; border-radius: 15px; }
#CardHeading { color: #b7c3dc; font-size: 9pt; font-weight: 800; letter-spacing: 1px; }
#MutedLabel { color: #8290ad; font-size: 8.5pt; }
#FieldLabel { color: #c1cbe0; font-size: 9.5pt; }
#StatValue { color: #f1efff; font-size: 17pt; font-weight: 750; }
#DiagnosticText { color: #77dfcf; background: #101a2b; padding: 12px; border-radius: 9px; }
#CodePanel { color: #b7c5df; background: #0b1322; border: 1px solid #26344d; border-radius: 9px; padding: 12px; font-family: Consolas; font-size: 8.5pt; }
QPushButton { color: #dce5f6; background: #24334d; border: 1px solid #344561; border-radius: 9px; padding: 10px 14px; font-weight: 650; }
QPushButton:hover { background: #304361; }
QPushButton:pressed { background: #202c41; }
#PrimaryButton { background: #7359df; color: white; border: 1px solid #8a76ef; }
#PrimaryButton:hover { background: #8069ed; }
QCheckBox { color: #cbd6eb; spacing: 9px; }
QCheckBox::indicator { width: 18px; height: 18px; }
QCheckBox::indicator:unchecked { background: #0c1424; border: 1px solid #52617b; border-radius: 5px; }
QCheckBox::indicator:checked { background: #7359df; border: 1px solid #a28eff; border-radius: 5px; }
QDoubleSpinBox, QLineEdit, QComboBox { color: #e7edfa; background: #0e1728; border: 1px solid #33425e; border-radius: 8px; padding: 8px; min-height: 18px; }
QDoubleSpinBox:focus, QLineEdit:focus, QComboBox:focus { border: 1px solid #8e7af2; }
QComboBox QAbstractItemView { background: #151f32; selection-background-color: #3a3268; }
"""
