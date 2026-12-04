"""Étape 3 du plan MD : recalcul indépendant de toutes les unités et couverture.

Ce test ne réutilise ni ``engine.equipment`` ni ``tools/build_data.py`` : il
refait le calcul du jeu (somme des équipements requis × (1 + modificateurs de
l'unité)) depuis l'extraction brute, et le compare à ``data/battalions.json``.
"""
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SOURCE = json.loads((ROOT / "tools" / "sources" / "md_concepteur.json").read_text(encoding="utf-8"))
DATA = json.loads((ROOT / "data" / "battalions.json").read_text(encoding="utf-8"))["battalions"]
KEYS = {"soft": "soft_attack", "hard": "hard_attack", "air": "air_attack",
        "defense": "defense", "breakthrough": "breakthrough", "armor": "armor_value",
        "piercing": "ap_attack", "hardness": "hardness"}


def first_variant(archetype: str) -> dict:
    """Variante générique la plus ancienne (année du fichier, sinon de sa techno)."""
    eq = SOURCE["equipment"]
    candidates = []
    for eid, item in eq.items():
        if item.get("archetype") != archetype or item.get("designer"):
            continue
        year = item.get("year") if isinstance(item.get("year"), int) else SOURCE["tech_years"].get(eid)
        if year is not None:
            candidates.append((year, eid))
    year, eid = sorted(candidates)[0]
    return {**eq.get(archetype, {}).get("stats", {}), **eq[eid]["stats"]}


@pytest.mark.parametrize("unit", DATA, ids=[u["id"] for u in DATA])
def test_unit_recomputed_independently(unit):
    raw = SOURCE["units"][unit["jeu"]]
    mods = raw["stats"]
    chosen = {a: first_variant(a) for a in raw["need"]}
    for mine, game in KEYS.items():
        expected = max(sum(v.get(game, 0) for v in chosen.values()) * (1 + mods.get(game, 0)), 0)
        if mine == "hardness":
            expected = min(expected, 1)
        assert unit[mine] == pytest.approx(expected, abs=1e-6), mine
    transport = raw.get("transport")
    if transport in chosen:
        speed = chosen[transport].get("maximum_speed", 0)
    else:
        speeds = [v["maximum_speed"] for v in chosen.values() if "maximum_speed" in v]
        speed = min(speeds, default=0)
    assert unit["speed"] == pytest.approx(speed * (1 + mods.get("maximum_speed", 0)))
    assert unit["hp"] == mods["max_strength"] and unit["org"] == mods["max_organisation"]
    assert unit["width"] == mods.get("combat_width", 0)
    ic = sum(q * chosen[a].get("build_cost_ic", 0) for a, q in raw["need"].items())
    assert unit["ic_cost"] == pytest.approx(ic)


def test_every_land_unit_is_covered():
    """Toute unité terrestre de MD est dans le concepteur, sauf les exclusions
    motivées du plan (D5)."""
    excluded = re.compile(r"^hq_|^fake_intel_unit$|^zombie|^ALN_|walker|^space_artillery|^HACS_")
    present = {u["jeu"] for u in DATA}
    missing = {uid for uid in SOURCE["units"] if uid not in present and not excluded.search(uid)}
    assert missing == set()
    assert len(present) == 72


def test_no_designer_variant_is_used():
    used = {v["id"] for variants in json.loads(
        (ROOT / "data" / "equipment.json").read_text(encoding="utf-8"))["equipment"].values()
        for v in variants}
    designer = {e for e, item in SOURCE["equipment"].items() if item.get("designer")}
    assert not used & designer
