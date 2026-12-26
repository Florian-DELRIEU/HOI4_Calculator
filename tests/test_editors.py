"""Équipements, bataillons calculés et avions aux stats manuelles : recréer une
unité du jeu avec les éditeurs doit redonner exactement ses stats."""
from __future__ import annotations

import os
from dataclasses import fields, replace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from engine import composition, custom_equipment  # noqa: E402
from engine.air import PLANES  # noqa: E402
from engine.aircombat import MISSIONS, PlaneModel  # noqa: E402
from engine.effects import Effects  # noqa: E402
from engine.naval import duties  # noqa: E402
from persistence.battalions import CustomBattalionStore  # noqa: E402
from persistence.designs import DesignStore, plane_choices, plane_reference, resolve_plane  # noqa: E402
from persistence.divisions import DivisionStore, DivisionTemplate  # noqa: E402
from persistence.equipment import EquipmentStore  # noqa: E402

# le mod cite parfois un transport que l'unité ne demande pas : sans effet
OWN_FIELDS = {"id", "nom", "custom", "computed", "transport"}


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def store(tmp_path, monkeypatch):
    path = tmp_path / "battalions_custom.json"
    monkeypatch.setattr(composition, "CUSTOM_BATTALIONS_PATH", path)
    monkeypatch.setattr(custom_equipment, "PATH", tmp_path / "equipements.json")
    monkeypatch.setattr(QMessageBox, "information", lambda *a: None)
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: None)
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Yes)
    yield CustomBattalionStore(path)
    path.unlink(missing_ok=True)
    custom_equipment.PATH.unlink(missing_ok=True)
    composition.reload()


def _same(unit, official) -> list:
    """Champs différents (un bonus de 0 % équivaut à aucun bonus)."""
    official = replace(official, modifiers={k: v for k, v in official.modifiers.items()
                                            if v or k == "fuel_mult"})
    return [(f.name, getattr(unit, f.name), getattr(official, f.name))
            for f in fields(official) if f.name not in OWN_FIELDS
            and getattr(unit, f.name) != getattr(official, f.name)]


def _editor(store):
    from gui.battalion_editor import BattalionEditor
    return BattalionEditor(store)


def _copy(editor, battalion_id):
    editor.official_combo.setCurrentIndex(editor.official_combo.findData(battalion_id))
    editor._on_copy_official()
    editor.mode_combo.setCurrentIndex(1)


def test_every_game_battalion_can_be_recreated(app, store):
    """Même équipement, mêmes bonus : mêmes stats, à toutes les générations."""
    editor = _editor(store)
    for official in composition._OFFICIAL.values():
        if not official.need:
            continue
        _copy(editor, official.id)
        unit = composition.computed_unit(editor._battalion("custom_essai", "Essai"))
        for generation in composition.EQUIPMENT_GENERATIONS:
            assert not _same(composition.with_equipment(unit, generation),
                             composition.with_equipment(official, generation)), official.id


def test_battalion_with_handwritten_copies_matches_the_game(app, store):
    """L'éditeur d'équipements, prérempli avec le modèle du jeu, le reproduit."""
    from gui.equipment_editor import EquipmentEditor
    equipment = EquipmentEditor()
    official = composition._OFFICIAL["armor_Bat"]
    need = {}
    for archetype, quantity in official.need.items():
        variant = composition.EQUIPMENT_TABLE[archetype][0]
        index = next(i for i in range(equipment.game_combo.count())
                     if equipment.game_combo.itemData(i)["id"] == variant["id"])
        equipment.game_combo.setCurrentIndex(index)
        equipment._on_copy()
        equipment._on_save()
        need[archetype] = equipment.current_id, quantity
    editor = _editor(store)
    _copy(editor, official.id)
    transport = need[official.transport][0] if official.transport else ""
    editor._set_needs(dict(need.values()), transport)
    editor._on_save()
    unit = composition.BATTALIONS[editor.current_id]
    assert {name for name, *_ in _same(unit, official)} <= {"need"}
    assert unit.need == dict(need.values())


def test_family_gives_the_doctrine_bonus(app, store):
    """Modèle précis et équipement du joueur : mêmes bonus de doctrine que la famille."""
    variant = composition.EQUIPMENT_TABLE["medium_tank_chassis"][0]
    equipment = EquipmentStore()
    for name, family in (("avec", "medium_tank_chassis"), ("sans", "")):
        equipment.save({"id": f"perso:{name}", "nom": name, "famille": family,
                        "stats": variant["stats"]})
    effects = Effects(equipment={"medium_tank_chassis": {"soft_attack": 0.1}})
    soft = {}
    for key in ("medium_tank_chassis", variant["id"], "perso:avec", "perso:sans"):
        unit = replace(composition._OFFICIAL["armor_Bat"], custom=True, computed=True,
                       need={key: 1}, transport="", modifiers={})
        soft[key] = composition.with_equipment(composition.computed_unit(unit), "basic",
                                               effects=effects).soft
    assert soft.pop("perso:sans") == pytest.approx(variant["stats"]["soft"])
    assert list(soft.values()) == pytest.approx([variant["stats"]["soft"] * 1.1] * 3)


def test_quantity_changes_cost_not_attack(app, store):
    editor = _editor(store)
    _copy(editor, "L_Inf_Bat")
    soft, cost = editor.spins["soft"].value(), editor.result_label.text()
    editor.need_table.cellWidget(0, 1).setValue(1000)
    assert editor.spins["soft"].value() == soft
    assert editor.result_label.text() != cost


def test_editing_an_equipment_updates_battalions_and_divisions(app, store, tmp_path):
    equipment = EquipmentStore()
    gun = {"id": equipment.new_id("Fusil"), "nom": "Fusil", "type": "Arme d'infanterie",
           "stats": {"soft": 5, "defense": 10, "ic": 1, "reliability": 0.9}}
    equipment.save(gun)
    editor = _editor(store)
    _copy(editor, "L_Inf_Bat")
    editor._set_needs({gun["id"]: 100}, "")
    editor.name_edit.setText("Fusiliers")
    editor._on_save()
    unit_id = editor.current_id
    assert composition.BATTALIONS[unit_id].soft == pytest.approx(
        5 * (1 + composition._OFFICIAL["L_Inf_Bat"].modifiers.get("soft", 0)))

    divisions = DivisionStore(tmp_path / "divisions")
    stats, recon = composition.aggregate([unit_id] * 3, [])
    divisions.save(DivisionTemplate(name="Suit", stats=stats, recon=recon,
                                    battalions=[unit_id] * 3))
    by_hand, _ = composition.aggregate([unit_id] * 3, [])
    by_hand.soft_attack = 999
    divisions.save(DivisionTemplate(name="Retouchée", stats=by_hand, battalions=[unit_id] * 3))
    with divisions.following_units():
        equipment.save({**gun, "stats": {**gun["stats"], "soft": 10}})
    assert divisions.get("Suit").stats.soft_attack == pytest.approx(2 * stats.soft_attack)
    assert divisions.get("Retouchée").stats.soft_attack == 999

    used = composition.equipment_used([composition.BATTALIONS[unit_id]], "basic")
    assert [(e["nom"], e["quantite"]) for e in used.values()] == [("Fusil", 100)]
    assert composition.equipment_name(gun["id"]) == "Fusil"
    assert not equipment.delete(gun["id"])           # encore utilisé
    store.delete(unit_id)
    assert equipment.delete(gun["id"])


def test_missing_equipment_does_not_break_the_battalion(app, store):
    equipment = EquipmentStore()
    equipment.save({"id": "perso:x", "nom": "X", "stats": {"soft": 5}})
    editor = _editor(store)
    _copy(editor, "L_Inf_Bat")
    editor._set_needs({"perso:x": 1, "infantry_weapons_type": 100}, "perso:x")
    editor._on_save()
    custom_equipment.PATH.unlink()
    composition.reload()
    assert composition.BATTALIONS[editor.current_id].need == {"infantry_weapons_type": 100}


def test_manual_mode_keeps_typed_stats(app, store):
    editor = _editor(store)
    editor._on_new()
    editor.spins["soft"].setValue(12)
    editor._on_save()
    unit = composition.BATTALIONS[editor.current_id]
    assert (unit.soft, unit.computed, unit.need) == (12, False, {})
    assert composition.with_equipment(unit, "2005").soft == 12


def test_every_game_plane_can_be_recreated(app, tmp_path):
    from gui.plane_editor import PlaneEditor
    designs = DesignStore(tmp_path / "conceptions.json")
    editor = PlaneEditor(designs.planes)
    for plane_id, data in PLANES.items():
        editor.game_combo.setCurrentIndex(editor.game_combo.findData(plane_id))
        editor._on_copy()
        if not editor.plane()["missions"]:      # AWACS : aucune mission de combat
            continue
        editor._on_save()
        official = PlaneModel.generic(plane_id)
        reference = next(ref for label, ref in plane_choices(designs)
                         if label == f"★ {data['nom']} (copie)")
        model = resolve_plane(reference)
        assert (model.role, model.carrier, set(model.missions()), model.categories(),
                model.wing_size, model.one_use, set(duties(model))) == (
            official.role, official.carrier, set(official.missions()), official.categories(),
            official.wing_size, official.one_use, set(duties(official)))
        for mission in MISSIONS:
            stats = model.stats(mission)
            ignored = ("id", "nom", "missions")
            assert {k: stats.get(k, 0) for k in data if k not in ignored} == {
                k: v for k, v in data.items() if k not in ignored}
        assert plane_reference("", reference["manuel"]) == reference


def test_manual_plane_serves_in_every_tab(app, tmp_path):
    from gui.battle_window import BattleWindow
    designs = DesignStore(tmp_path / "conceptions.json")
    base = next(p for p in PLANES.values() if p["role"] == "cas")
    plane = {**base, "nom": "Mon avion", "missions": ["cas", "naval_bomber"]}
    window = BattleWindow()
    for panel in (window.attacker_panel, window.defender_panel):
        panel.design_store = designs
    designs.planes.save(plane)
    panel = window.attacker_panel
    panel.refresh_planes({"manuel": plane})
    assert panel.cas_combo.currentText() == "★ Mon avion"
    panel.sync_to_battle()
    side = window.battle.params.attacker
    assert side.cas_design == plane
    designs.planes.delete("Mon avion")               # la bataille garde l'avion
    panel.load_from_battle()
    assert panel.cas_combo.currentData() == {"manuel": plane}
    side.cas_planes = 100
    from engine.air import ground_attack
    manual = ground_attack(side)
    side.cas_design, side.cas_plane = None, base["id"]
    assert manual == ground_attack(side) and manual
