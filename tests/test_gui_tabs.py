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
    # certains emplacements ne s'ouvrent qu'avec un autre module
    slot, combo = next((s, c) for s, c in dialog.slot_combos.items() if c.count() > 1)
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
    tab.panels[0].table.add_wing({"modele": {"avion": "cas1"}, "nombre": 48})
    tab.run()
    assert tab.log.count() > 20
    data = tab.to_dict()
    other = AirTab(designs, ScenarioStore("aerien", tmp_path))
    other.from_dict(data)
    assert other.to_dict() == data
    assert data["camps"][0]["escadres"][1]["mission"] == "cas"


def test_saved_plane_is_offered_for_ground_support(app, designs):
    from engine.designer import Design, ready_models
    from gui.battle_window import BattleWindow
    plane = ready_models(AVIONS)["Mirage 2000D [FRA]"]
    window = BattleWindow()
    window.design_store = window.attacker_panel.design_store = designs
    designs.save(Design(AVIONS, plane.frame, "Mon avion", plane.modules))
    window._on_tab_changed()
    combo = window.attacker_panel.cas_combo
    combo.setCurrentIndex(combo.findText("★ Mon avion"))
    window.attacker_panel.sync_to_battle()
    from engine.air import ground_attack
    assert ground_attack(window.battle.params.attacker) == pytest.approx(
        plane.stats("cas")["air_ground_attack"])


def test_naval_tab_runs_and_restores_a_scenario(app, designs, tmp_path):
    from gui.naval_tab import NavalTab
    tab = NavalTab(designs, ScenarioStore("naval", tmp_path))
    tab.days.setValue(2)
    tab.panels[0].ships.add_row({"modele": {"modele": "Charles de Gaulle Class [FRA]"}, "nombre": 2})
    tab.panels[0].planes.add_row({"nombre": 151})
    fleet = tab.panels[0].fleet()
    assert [sum(w.count for w in g.wings) for g in fleet.groups] == [50, 0, 50, 51]     # trois porte-avions
    tab.run()
    assert tab.log.count() > 4
    tab.battles.setValue(2)
    tab.run_odds()
    assert tab.log.count() == 3
    data = tab.to_dict()
    other = NavalTab(designs, ScenarioStore("naval", tmp_path))
    other.from_dict(data)
    assert other.to_dict() == data


def test_doctrine_and_trait_dialogs(app):
    from engine import effects as fx
    from gui.doctrine_dialog import DoctrineDialog, TraitDialog
    choice = fx.DoctrineChoice("blue_water", {"capital_ships#2": ("carrier_operations", 3)})
    dialog = DoctrineDialog("Essai", {fx.NAVAL: choice, fx.AIR: fx.DoctrineChoice()})
    assert dialog.choices()[fx.NAVAL] == choice
    assert "+25 %" in dialog.widgets[fx.NAVAL].text.toPlainText()
    for command in (fx.CORPS, fx.MARSHAL, fx.NAVY):
        name = next(iter(fx.available_traits(command)))
        assert TraitDialog(command, [name]).selected() == [name]


def test_camp_panel_keeps_doctrine_and_supports(app):
    from engine import effects as fx
    from gui.battle_window import BattleWindow, casualty_lines
    window = BattleWindow()
    panel = window.attacker_panel
    grand = next(iter(fx.grand_doctrines(fx.LAND)))
    panel.doctrines = {fx.LAND: {"grande": grand, "branches": {}}}
    panel.fuel_spin.setValue(20)
    panel.year_spin.setValue(2015)
    window.params_panel.preparation_spin.setValue(12)
    panel.sync_to_battle()
    window.params_panel.apply_to(window.battle.params)
    side = window.battle.params.attacker
    assert (side.fuel, side.equipment_year) == (0.2, 2015)
    assert window.battle.params.preparation_days == 12
    panel.doctrines = {}
    panel.load_from_battle()
    assert fx.GRAND_DOCTRINES[grand]["nom"] in panel.doctrine_btn.text()
    assert casualty_lines(window.battle.casualty_report()["attacker"])


def test_leader_editor_saves_game_traits(app, tmp_path):
    from engine.leader import Leader
    from gui.leader_editor import LeaderEditor
    from persistence.leaders import LeaderStore
    editor = LeaderEditor(LeaderStore(tmp_path / "leaders.json"))
    editor._load_form(Leader("Rommel", traits=["panzer_leader", "Maison"], planning_level=3))
    leader = editor._collect_form()
    assert set(leader.traits) == {"panzer_leader", "Maison"} and leader.planning_level == 3
