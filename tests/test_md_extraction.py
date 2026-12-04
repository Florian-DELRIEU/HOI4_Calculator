"""Étape 1 du plan MD : extraction des fichiers du jeu et de Millennium Dawn."""
import json
from pathlib import Path

import pytest

SOURCE = Path(__file__).resolve().parent.parent / "tools" / "sources" / "md_concepteur.json"


@pytest.fixture(scope="module")
def source():
    return json.loads(SOURCE.read_text(encoding="utf-8"))


def test_versions(source):
    assert source["mod_version"] == "2.0.3"
    assert source["game_version"].startswith("1.20")


def test_units_and_equipment(source):
    units = source["units"]
    assert len(units) == 106
    assert len([u for u in units if not u.startswith("hq_")]) == 89
    needed = {a for u in units.values() for a in u["need"]}
    assert needed <= set(source["equipment"])          # aucun équipement manquant
    inf = units["L_Inf_Bat"]
    assert inf["group"] == "infantry" and inf["stats"]["combat_width"] == 3
    assert inf["transport"] == "cnc_equipment_type"


def test_merged_defines(source):
    n = source["defines"]["NMilitary"]
    assert n["PEN_VS_AVERAGE"] == 0.425                  # surcharge MD
    assert n["ARMOR_VS_AVERAGE"] == 0.4
    assert n["LAND_COMBAT_STR_DICE_SIZE"] == 4           # MD (vanilla 2)
    assert n["COMBAT_STACKING_START"] == 5               # vanilla, non surchargé
    assert len(n["UNIT_EXP_LEVELS"]) == 9
    assert n["PIERCING_THRESHOLD_DAMAGE_VALUES"][-1] == 0.5
    assert n["REGIMENTAL_SUPPORT_REQUIRED_BATTALIONS"] == [1, 3, 5]


def test_names_and_countries(source):
    assert source["variant_names"]["MBT_4"]["FRA"] == "AMX-56 Leclerc"
    assert source["names"]["L_Inf_Bat"] == "Infanterie légère"
    assert source["countries"]["FRA"] == "France"


def test_other_tables(source):
    assert sum(1 for k, _ in source["tactics"] if k and k.startswith("tactic_")) == 95
    assert "aggressive_assaulter" in source["traits"]
    assert "MD_generic" in source["ai_templates"]
    assert source["weather"] and source["acclimatation"] and source["terrain"]


def test_designer_chassis_flagged_and_tech_years(source):
    eq = source["equipment"]
    assert eq["medium_tank_chassis_1"].get("designer")
    assert not eq["MBT_4"].get("designer")
    # les chars de reconnaissance n'ont pas d'année : celle de leur technologie
    assert "year" not in eq["Rec_tank_1"]
    assert source["tech_years"]["Rec_tank_1"] == 1985


def test_leader_traits_from_unit_leader():
    """data/leader_traits.json : traits tirés de common/unit_leader de MD."""
    path = Path(__file__).resolve().parent.parent / "data" / "leader_traits.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    traits = data["traits"]
    assert "common/unit_leader" in data["_comment"]
    assert len(traits) >= 100 and len(traits) == len(set(traits))
    assert "Attaquant agressif" in traits
