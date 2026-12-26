"""Onglets Aérien et Naval, concepteurs : ouverture et simulation sans écran."""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtWidgets import QApplication  # noqa: E402

from engine.designer import AVIONS, DOMAINS  # noqa: E402
from persistence.designs import DesignStore  # noqa: E402
from persistence.scenarios import ScenarioStore  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def designs(tmp_path):
    return DesignStore(tmp_path / "conceptions.json")


@pytest.mark.parametrize("domain", DOMAINS)
def test_designer_dialog_saves_a_design(app, designs, domain):
    from gui.designer_dialog import DesignerDialog
    dialog = DesignerDialog(domain, designs)
    slot, combo = next(iter(dialog.slot_combos.items()))
    combo.setCurrentIndex(1)
    assert dialog.design.modules[slot] == combo.currentData()
    dialog.name_edit.setText("Essai")
    dialog._on_save()
    assert designs.get(domain, "Essai").modules[slot] == combo.currentData()
    for index in range(dialog.frame_combo.count()):
        dialog.frame_combo.setCurrentIndex(index)
    assert dialog.table.rowCount()


def test_air_tab_runs_and_restores_a_scenario(app, designs, tmp_path):
    from gui.air_tab import AirTab
    tab = AirTab(designs, ScenarioStore("aerien", tmp_path))
    tab.panels[0].table.add_wing({"modele": {"avion": "CAS_equipment_1"}, "nombre": 200})
    tab.run()
    assert tab.log.count() > 20
    data = tab.to_dict()
    other = AirTab(designs, ScenarioStore("aerien", tmp_path))
    other.from_dict(data)
    assert other.to_dict() == data
    assert data["camps"][0]["escadres"][1]["mission"] == "cas"


def test_saved_plane_is_offered_for_ground_support(app, designs):
    from engine.designer import Design
    from gui.battle_window import BattleWindow
    window = BattleWindow()
    window.design_store = window.attacker_panel.design_store = designs
    designs.save(Design(AVIONS, "small_plane_airframe_1", "Stuka", {
        "fixed_main_weapon_slot": "bomb_locks", "engine_type_slot": "engine_2_1x"}))
    window._on_tab_changed()
    combo = window.attacker_panel.cas_combo
    combo.setCurrentIndex(combo.findText("★ Stuka"))
    window.attacker_panel.sync_to_battle()
    from engine.air import ground_attack
    assert ground_attack(window.battle.params.attacker) == 6
