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


def test_naval_tab_runs_and_restores_a_scenario(app, designs, tmp_path):
    from gui.naval_tab import NavalTab
    tab = NavalTab(designs, ScenarioStore("naval", tmp_path))
    tab.days.setValue(2)
    tab.panels[0].ships.add_row({"modele": {"navire": "carrier_2"}, "nombre": 2})
    tab.panels[0].planes.add_row({"nombre": 151})
    fleet = tab.panels[0].fleet()
    assert [sum(w.count for w in g.wings) for g in fleet.groups] == [0, 0, 76, 75]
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
    choice = fx.DoctrineChoice("new_base_strike", {"carriers": ("floating_airfields", 3)})
    dialog = DoctrineDialog("Essai", {fx.NAVAL: choice, fx.AIR: fx.DoctrineChoice()})
    assert dialog.choices()[fx.NAVAL] == choice
    assert "Efficacité des sorties : +10 %" in dialog.widgets[fx.NAVAL].text.toPlainText()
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
    panel.railway_combo.setCurrentIndex(1)
    window.params_panel.preparation_spin.setValue(12)
    panel.sync_to_battle()
    window.params_panel.apply_to(window.battle.params)
    side = window.battle.params.attacker
    assert (side.fuel, side.railway_gun) == (0.2, "railway_gun")
    assert window.battle.params.preparation_days == 12
    panel.doctrines = {}
    panel.load_from_battle()
    assert panel.doctrine_btn.text() == fx.GRAND_DOCTRINES[grand]["nom"]
    assert casualty_lines(window.battle.casualty_report()["attacker"])


def test_division_editor_uses_a_designed_tank(app, designs, tmp_path):
    from engine.designer import CHARS, default_design
    from gui.division_editor import DivisionEditor
    from gui.tank_choice import TankChoiceDialog
    from persistence.divisions import DivisionStore
    tank = default_design(CHARS, "medium_tank_chassis_1")
    tank.name = "Mon char"
    designs.save(tank)
    dialog = TankChoiceDialog(["medium_tank_chassis"], {}, designs)
    combo = dialog.combos["medium_tank_chassis"]
    assert [combo.itemText(i) for i in range(combo.count())] == ["Modèle générique", "★ Mon char"]
    combo.setCurrentIndex(1)
    editor = DivisionEditor(DivisionStore(tmp_path / "divisions"))
    editor.slots[0] = "medium_tank"
    editor.designs = dialog.designs()
    editor._refresh_composition()
    assert editor.stat_spins["armor"].value() == pytest.approx(tank.stats()["armor_value"], abs=0.01)


def test_leader_editor_saves_game_traits(app, tmp_path):
    from engine.leader import Leader
    from gui.leader_editor import LeaderEditor
    from persistence.leaders import LeaderStore
    editor = LeaderEditor(LeaderStore(tmp_path / "leaders.json"))
    editor._load_form(Leader("Rommel", traits=["panzer_leader", "Maison"], planning_level=3))
    leader = editor._collect_form()
    assert set(leader.traits) == {"panzer_leader", "Maison"} and leader.planning_level == 3
