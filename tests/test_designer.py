"""Concepteurs : valeurs relevées dans les fichiers de Millennium Dawn 2.0.3."""
from __future__ import annotations

import pytest

from engine.designer import AVIONS, DOMAINS, NAVIRES, Design, default_design, ready_models
from persistence.designs import DesignStore, plane_choices, resolve_plane, ship_choices

FRIGATE = "La Fayette Class [FRA]"


def model(domain: str, name: str) -> Design:
    return Design.from_dict(ready_models(domain)[name].to_dict())      # copie modifiable


def test_frigate_adds_its_modules():
    """Classe La Fayette : somme des modules, puis pourcentages cumulés."""
    ship = model(NAVIRES, FRIGATE)
    stats = ship.stats()
    assert ship.kind == "frigate"
    # coque 184, trois lanceurs 5, canon 30, réservoir 10, défense rapprochée 5
    assert stats["max_strength"] == 244
    # munitions 24 ; lanceurs 3 × 15 %, radar 15 %, conduite de tir 15 %
    assert stats["hg_attack"] == pytest.approx(24 * 1.75)
    assert stats["anti_air_attack"] == pytest.approx((2.4 + 2.5 + 0.75) * 2.4)


def test_weapons_only_count_during_their_mission():
    plane = model(AVIONS, "Rafale C [FRA]")
    assert plane.kind == "interceptor" and not plane.carrier
    assert {"air_superiority", "cas", "naval_bomber"} <= set(plane.missions())
    assert "naval_strike_attack" not in plane.stats("air_superiority")
    assert plane.stats("naval_bomber")["naval_strike_attack"] > 0
    assert plane.stats("cas")["air_ground_attack"] > plane.stats()["air_ground_attack"]


def test_thrust_does_not_give_agility():
    """THRUST_WEIGHT_AGILITY_FACTOR vaut 0 dans le mod (0,5 dans le jeu)."""
    from engine.designer import THRUST_WEIGHT_AGILITY_FACTOR
    assert THRUST_WEIGHT_AGILITY_FACTOR == 0


def test_required_slot_and_thrust_are_checked():
    plane = model(AVIONS, "Mirage 2000-5F [FRA]")
    assert plane.problems() == []
    plane.modules["engine_type_slot"] = ""
    problems = plane.problems()
    assert any("obligatoire" in p for p in problems)
    assert any("Poussée" in p for p in problems)


def test_module_forbidden_in_a_slot():
    ship = model(NAVIRES, FRIGATE)
    ship.modules["fixed_ship_radar_slot"] = "module_100mm_battery"
    assert any("interdit" in p for p in ship.problems())


@pytest.mark.parametrize("domain, count", [(AVIONS, 169), (NAVIRES, 304)])
def test_every_model_of_the_mod_is_valid(domain, count):
    models = ready_models(domain)
    assert len(models) == count
    assert [n for n, d in models.items() if d.problems()] == []
    assert all(d.stats() for d in models.values())


def test_every_default_design_computes():
    for domain in DOMAINS:
        for frame in DOMAINS[domain]["cellules"]:
            assert default_design(domain, frame).stats()


def test_ship_classes():
    from engine.naval import CLASSES
    kinds = {d.kind for d in ready_models(NAVIRES).values()}
    assert kinds <= set(CLASSES)
    assert {"carrier", "helicopter_operator", "cruiser", "destroyer", "frigate",
            "corvette", "attack_submarine", "missile_submarine"} <= kinds


def test_store_roundtrip_and_choices(tmp_path):
    store = DesignStore(tmp_path / "conceptions.json")
    plane = model(AVIONS, "Rafale C [FRA]")
    plane.name = "Mon Rafale"
    store.save(plane)
    assert store.get(AVIONS, "Mon Rafale").stats() == plane.stats()
    label, reference = plane_choices(store)[0]
    assert label == "★ Mon Rafale"
    assert resolve_plane(reference).role == "interceptor"
    # conceptions du joueur, 169 modèles nommés et génériques sans concepteur
    assert len(plane_choices(store)) > 200 and len(ship_choices(store)) == 305
    store.delete(AVIONS, "Mon Rafale")
    assert store.list_designs() == []
