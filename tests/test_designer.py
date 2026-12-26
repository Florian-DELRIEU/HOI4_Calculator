"""Concepteurs : valeurs relevées dans les fichiers du jeu (1.20.2.1)."""
from __future__ import annotations

import pytest

from engine.designer import (AVIONS, CHARS, DOMAINS, NAVIRES, Design, default_design,
                             generic_ships)
from persistence.designs import DesignStore, plane_choices, resolve_plane


def small_fighter(**modules) -> Design:
    return Design(AVIONS, "small_plane_airframe_1", "Test", {
        "fixed_main_weapon_slot": "light_mg_4x", "engine_type_slot": "engine_1_1x", **modules})


def test_fighter_adds_modules_to_airframe():
    design = small_fighter()
    stats = design.stats()
    assert design.kind == "fighter"
    assert stats["build_cost_ic"] == pytest.approx(5 + 12 + 2.2)
    assert stats["thrust"] == 11
    # 0,5 d'agilité par point de poussée au-dessus du poids
    assert stats["air_agility"] == pytest.approx(40 + 0.5 * (11 - stats["weight"]))
    assert design.problems() == []


def test_torpedo_only_counts_during_naval_missions():
    design = small_fighter(fixed_main_weapon_slot="torpedo_mounting")
    assert design.kind == "naval_bomber"
    assert design.stats()["naval_strike_attack"] == 1
    mission = design.stats("naval_bomber")
    assert mission["naval_strike_attack"] == 1 + 12
    assert mission["naval_strike_targetting"] == 1 + 4


def test_required_slot_and_thrust_are_checked():
    assert any("obligatoire" in p for p in small_fighter(engine_type_slot="").problems())
    heavy = small_fighter(fixed_main_weapon_slot="torpedo_mounting_3")
    assert any("Poussée" in p for p in heavy.problems())


def test_role_depends_on_airframe():
    """Une torpille sur une cellule moyenne reste un bombardier tactique."""
    design = Design(AVIONS, "medium_plane_airframe_1",
                    modules={"fixed_main_weapon_slot": "torpedo_mounting"})
    assert design.kind == "tactical_bomber"
    design.modules["fixed_main_weapon_slot"] = "heavy_mg_4x"
    assert design.kind == "heavy_fighter"
    assert design.stats()["air_superiority"] == 1.25


def test_generic_battleship_uses_default_modules():
    ship = generic_ships()["battleship_1"]
    stats = ship.stats()
    assert ship.kind == "battleship"
    assert stats["hg_attack"] == 28          # deux batteries lourdes I
    assert stats["armor_value"] == 30
    assert stats["lg_armor_piercing"] == pytest.approx(6.25)   # moyenne de deux batteries
    assert generic_ships()["battle_cruiser_1"].kind == "battle_cruiser"
    assert generic_ships()["heavy_cruiser_1"].kind == "heavy_cruiser"
    assert generic_ships()["light_cruiser_1"].kind == "light_cruiser"


def test_tank_role_rules():
    tank = default_design(CHARS, "medium_tank_chassis_1")
    tank.modules["main_armament_slot"] = "tank_anti_air_cannon"
    assert any("impose un rôle" in p for p in tank.problems())
    tank.role = "anti_air"
    assert tank.problems() == []
    assert tank.stats()["hardness"] == 0.65


def test_tank_armor_upgrade_levels():
    tank = default_design(CHARS, "medium_tank_chassis_1")
    before = tank.raw_stats()["armor_value"]
    tank.upgrades["tank_nsb_armor_upgrade"] = 4
    assert tank.raw_stats()["armor_value"] == before + 10


def test_every_default_design_computes():
    for domain in DOMAINS:
        for frame in DOMAINS[domain]["cellules"]:
            assert default_design(domain, frame).stats()


def test_store_roundtrip_and_plane_choices(tmp_path):
    store = DesignStore(tmp_path / "conceptions.json")
    store.save(small_fighter())
    assert store.get(AVIONS, "Test").stats() == small_fighter().stats()
    label, reference = plane_choices(store)[0]
    assert label == "★ Test"
    assert resolve_plane(reference).role == "fighter"
    store.delete(AVIONS, "Test")
    assert store.list_designs() == []


def test_ship_catalogue_covers_every_class():
    kinds = {d.kind for d in generic_ships().values()}
    assert kinds == {"destroyer", "light_cruiser", "heavy_cruiser", "battle_cruiser",
                     "battleship", "carrier", "submarine"}
    assert all(d.domain == NAVIRES for d in generic_ships().values())


def test_hull_statistics_come_from_the_archetype():
    from engine.designer import DOMAINS
    frames = DOMAINS["navires"]["cellules"]
    heavy = frames["ship_hull_heavy_1"]["stats"]
    assert (heavy["naval_speed"], heavy["manpower"]) == (20, 4000)
    assert frames["ship_hull_cruiser_modern_aa"]["stats"]["sub_detection"] == 1
