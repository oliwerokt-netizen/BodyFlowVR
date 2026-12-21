"""Regression tests for Qt card layouts and discoverable setup navigation."""

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAIN_WINDOW = ROOT / "bodyflow" / "ui" / "main_window.py"


def _main_window_tree():
    return ast.parse(MAIN_WINDOW.read_text(encoding="utf-8"))


def _method(tree, name: str) -> ast.FunctionDef:
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    raise AssertionError(f"MainWindow.{name} was not found")


def test_card_content_layouts_are_created_on_child_containers_not_cards():
    tree = _main_window_tree()
    card_parent_names = {
        "preview_card",
        "controls_card",
        "profile",
        "capture",
        "map_card",
        "settings",
        "card",
        "preview",
    }
    methods = (
        "_build_dashboard",
        "_build_calibration",
        "_build_bed_setup",
        "_build_lying_page",
        "_build_testing_page",
    )

    duplicate_layouts = []
    for method_name in methods:
        method = _method(tree, method_name)
        for node in ast.walk(method):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
                continue
            if node.func.id not in {"QVBoxLayout", "QHBoxLayout", "QGridLayout"} or not node.args:
                continue
            parent = node.args[0]
            if isinstance(parent, ast.Name) and parent.id in card_parent_names:
                duplicate_layouts.append(f"{method_name}:{parent.id}")

    assert duplicate_layouts == [], (
        "Card already owns a layout; put page content in a child container instead: "
        + ", ".join(duplicate_layouts)
    )


def test_dashboard_has_quick_links_to_all_calibration_sections():
    method = _method(_main_window_tree(), "_build_dashboard")
    labels = {
        node.args[0].value
        for node in ast.walk(method)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "QPushButton"
        and node.args
        and isinstance(node.args[0], ast.Constant)
        and isinstance(node.args[0].value, str)
    }

    assert {
        "Edit body profile",
        "Calibrate bed",
        "Tune lying behavior",
    }.issubset(labels)


def test_qt_window_exposes_visible_editors_on_each_setup_page():
    import os
    import pytest

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication, QFrame
    from bodyflow.ui.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    window = MainWindow(demo=True)
    window.show()
    app.processEvents()
    try:
        assert window.pages.count() == 5
        cards = window.findChildren(QFrame, "Card")
        assert cards
        assert all(card.layout() is not None for card in cards)

        expected_controls = {
            1: (window.height_input, window.hip_ratio_input, window.leg_ratio_input),
            2: (window.bed_width_input, window.bed_length_input, window.bed_height_input, window.bed_head_height_input, window.set_bed_here_button),
            3: (window.side_roll_checkbox, window.deadzone_input, window.sensitivity_input),
        }
        for page_index, controls in expected_controls.items():
            window._show_page(page_index)
            app.processEvents()
            assert all(control.isVisible() for control in controls)

        window._show_page(0)
        app.processEvents()
        assert window.dashboard_quick_links.isVisible()
    finally:
        window.close()
        app.processEvents()


def test_bed_setup_exposes_head_height_limit_set_here_and_boundary_overlay():
    tree = _main_window_tree()
    bed_method = _method(tree, "_build_bed_setup")
    button_labels = {
        node.args[0].value
        for node in ast.walk(bed_method)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "QPushButton"
        and node.args
        and isinstance(node.args[0], ast.Constant)
        and isinstance(node.args[0].value, str)
    }
    string_literals = {
        node.value for node in ast.walk(bed_method)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }

    assert "Set bed here" in button_labels
    assert any("Head height limit" in text for text in string_literals)
    _method(tree, "_place_bed_here")
    _method(tree, "_refresh_bed_map_tracking")

    widget_tree = ast.parse((ROOT / "bodyflow" / "ui" / "widgets.py").read_text(encoding="utf-8"))
    widget_methods = {
        node.name for node in ast.walk(widget_tree) if isinstance(node, ast.FunctionDef)
    }
    assert {"set_play_area_bounds", "set_headset_position", "_rotation_handle"}.issubset(widget_methods)
