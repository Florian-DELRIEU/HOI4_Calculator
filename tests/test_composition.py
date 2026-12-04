"""Concepteur de divisions Millennium Dawn : agrégation, grille, règles."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest

from engine import composition
from engine.composition import (BATTALIONS, LINE_BATTALIONS, SUPPORT_COMPANIES,
                                BattalionDef, aggregate, is_artillery, validate)
from engine.division import DivisionTemplate
from engine.rules import RULES
from persistence.battalions import CustomBattalionStore

ROOT = Path(__file__).resolve().parent.parent


def regimental_units():
    return {k: b for k, b in SUPPORT_COMPANIES.items() if b.regimental}


# ------------------------------------------------------------ données

def test_unit_counts():
    assert len(LINE_BATTALIONS) == 29
    assert len(SUPPORT_COMPANIES) - len(regimental_units()) == 13
    assert len(regimental_units()) == 30


def test_unit_structure_matches_files():
    inf = BATTALIONS["L_Inf_Bat"]
    assert (inf.width, inf.hp, inf.org) == (3, 20, 46)
    assert inf.categorie_colonne == "infantry" and inf.transport == "cnc_equipment_type"
    tank = BATTALIONS["armor_Bat"]
    assert (tank.width, tank.hp, tank.org) == (4, 8, 17)
    assert tank.categorie_colonne == "armor"
    assert BATTALIONS["Arty_Bat"].artillery and not inf.artillery
    assert BATTALIONS["L_Engi_Comp"].width == 1          # compagnie avec largeur (MD)


def test_excluded_units_are_absent():
    for uid in ("hq_infantry", "fake_intel_unit", "zombies", "ALN_gravis",
                "light_walker_tank_battalion", "space_artillery_support_company", "HACS_Mech"):
        assert uid not in BATTALIONS, uid


# ------------------------------------------------------------ agrégation

def test_aggregate_sums_and_averages():
    stats, recon = aggregate(["L_Inf_Bat"] * 6, ["L_Engi_Comp"])
    inf, eng = BATTALIONS["L_Inf_Bat"], BATTALIONS["L_Engi_Comp"]
    assert stats.hp == pytest.approx(6 * inf.hp + eng.hp)
    assert stats.organisation == pytest.approx((6 * inf.org + eng.org) / 7, abs=0.01)
    assert stats.width == 6 * 3 + 1          # la compagnie du génie compte
    assert stats.defense == pytest.approx(6 * inf.defense + eng.defense)
    assert recon == 0


def test_armor_and_piercing_weights():
    stats, _ = aggregate(["armor_Bat", "L_Inf_Bat"], [])
    tank, inf = BATTALIONS["armor_Bat"], BATTALIONS["L_Inf_Bat"]
    assert stats.armor == pytest.approx(0.4 * tank.armor + 0.6 * (tank.armor + inf.armor) / 2)
    assert stats.piercing == pytest.approx(
        0.425 * tank.piercing + 0.575 * (tank.piercing + inf.piercing) / 2,
        abs=0.01)                                            # PEN_VS_AVERAGE MD


def test_speed_rules():
    mech = BATTALIONS["Mech_Inf_Bat"].speed
    assert aggregate(["Mech_Inf_Bat"] * 3, [])[0].speed == mech
    # une compagnie à pied (affects_speed non désactivé) ralentit la division
    slow = BATTALIONS["combat_service_support_company"]
    assert slow.slows_division and slow.speed < mech
    assert aggregate(["Mech_Inf_Bat"] * 3, ["combat_service_support_company"])[0].speed == slow.speed
    # les soutiens régimentaires n'influent pas sur la vitesse
    assert aggregate(["Mech_Inf_Bat"] * 3, [], "basic", ["Mech_Recce_Comp"])[0].speed == mech


def test_company_effects():
    """battalion_mult : +10 % d'attaque douce de l'artillerie (reco rangers)."""
    base, _ = aggregate(["L_Inf_Bat"] * 3 + ["Arty_Bat"] * 2, [])
    with_recon, _ = aggregate(["L_Inf_Bat"] * 3 + ["Arty_Bat"] * 2, ["L_Ranger_Recce_Comp"])
    arty, ranger = BATTALIONS["Arty_Bat"], BATTALIONS["L_Ranger_Recce_Comp"]
    assert with_recon.soft_attack == pytest.approx(
        base.soft_attack + 2 * arty.soft * 0.1 + ranger.soft, abs=0.01)
    # transmissions : +10 % d'organisation des unités de première ligne
    org, _ = aggregate(["L_Inf_Bat"] * 3, ["communications_company"])
    comms = BATTALIONS["communications_company"]
    assert org.organisation == pytest.approx((3 * 46 * 1.1 + comms.org) / 4, abs=0.01)


def test_validation_and_exclusive_families():
    assert validate(["L_Inf_Bat"] * 26, []) != []
    assert validate(["L_Inf_Bat"], ["L_Engi_Comp"] * 6) != []
    assert validate(["L_Engi_Comp"], []) != []              # soutien en ligne interdit
    assert validate(["L_Inf_Bat"], ["L_Inf_Bat"]) != []       # ligne en soutien interdit
    assert validate(["L_Inf_Bat"], ["L_Engi_Comp", "H_Engi_Comp"]) != []   # famille « engineer »
    assert validate(["L_Inf_Bat"] * 6, ["L_Engi_Comp", "communications_company"]) == []
    assert validate(["L_Inf_Bat"] * 3, ["AT_company"]) != []  # régimentaire hors de sa place
    with pytest.raises(ValueError):
        aggregate(["L_Inf_Bat"] * 26, [])


def test_artillery_ratio_trigger():
    assert is_artillery("Arty_Bat") and not is_artillery("L_Inf_Bat")
    template = DivisionTemplate(name="T", battalions=["L_Inf_Bat"] * 8 + ["Arty_Bat"] * 2)
    assert template.artillery_ratio() == pytest.approx(0.2)


# ------------------------------------------------------------ grille

def test_one_category_per_column():
    slots = [None] * 25
    slots[0], slots[1] = "L_Inf_Bat", "armor_Bat"
    problems = composition.validate_grid(slots, [])
    assert len(problems) == 1 and "mélangées" in problems[0]
    slots[1] = "L_Inf_Bat"
    assert composition.validate_grid(slots, []) == []
    slots[5] = "armor_Bat"                                    # autre colonne
    assert composition.validate_grid(slots, []) == []


def test_regimental_rows_need_1_3_5_battalions():
    """3 rangées sous chaque colonne, ouvertes à partir de 1, 3 puis 5 bataillons."""
    assert composition.REGIMENTAL_ROWS == 3
    assert composition.REGIMENTAL_REQUIRED == (1, 3, 5)
    slots = composition.slots_from_list(["L_Inf_Bat"] * 2)
    rows = composition.REGIMENTAL_ROWS
    assert composition.regimental_problem(slots, 0 * rows + 0, "AT_company") is None   # rangée 1
    assert "3 bataillons" in composition.regimental_problem(slots, 0 * rows + 1, "AT_company")
    slots = composition.slots_from_list(["L_Inf_Bat"] * 3)
    assert composition.regimental_problem(slots, 0 * rows + 1, "AT_company") is None   # rangée 2
    assert "5 bataillons" in composition.regimental_problem(slots, 0 * rows + 2, "AT_company")
    # catégorie de colonne refusée par la compagnie
    slots = composition.slots_from_list(["armor_Bat"] * 3)
    assert "catégorie" in composition.regimental_problem(slots, 0, "AT_company")


def test_regimental_support_counts_but_does_not_widen():
    base, _ = aggregate(["L_Inf_Bat"] * 3, [])
    with_at, _ = aggregate(["L_Inf_Bat"] * 3, [], "basic", ["AT_company"])
    assert with_at.width == base.width
    assert with_at.hp == pytest.approx(base.hp + BATTALIONS["AT_company"].hp)


def test_grid_slot_helpers():
    slots = composition.slots_from_list(["L_Inf_Bat"] * 7 + ["Arty_Bat"] * 2)
    assert slots[:7] == ["L_Inf_Bat"] * 7 and slots[10:12] == ["Arty_Bat"] * 2
    sparse = [None] * 25
    sparse[7], sparse[20] = "L_Inf_Bat", "armor_Bat"
    assert composition.list_from_slots(sparse) == ["L_Inf_Bat", "armor_Bat"]


def test_terrain_modifiers():
    mods = composition.terrain_modifiers(["L_Inf_Bat"], [])
    assert mods["forest"] == BATTALIONS["L_Inf_Bat"].terrain["forest"]


# ------------------------------------------------- équipement par année

def test_generations_follow_variant_years():
    assert composition.EQUIPMENT_GENERATIONS["basic"]["year"] == 1965
    table = composition.EQUIPMENT_TABLE["medium_tank_chassis"]

    def chosen(gen):
        return composition.chosen_variants([BATTALIONS["armor_Bat"]], gen)["medium_tank_chassis"]["id"]
    assert chosen("1995") == "MBT_4" and chosen("2005") == "MBT_4"
    assert chosen("2015") == "MBT_5"
    assert {v["id"] for v in table} >= {"MBT_1", "MBT_4", "MBT_5"}
    # les stats suivent l'année
    assert aggregate(["armor_Bat"], [], "2015")[0].soft_attack \
        > aggregate(["armor_Bat"], [], "1995")[0].soft_attack


def test_tech_year_dates_recon_tanks():
    """D12 : Rec_tank_* sans année prennent celle de leur technologie."""
    years = [(v["id"], v["year"]) for v in composition.EQUIPMENT_TABLE["medium_tank_destroyer_chassis"]]
    assert years[:3] == [("Rec_tank_0", 1965), ("Rec_tank_1", 1985), ("Rec_tank_2", 2005)]
    assert "L_arm_Bat" in LINE_BATTALIONS


def test_country_names_are_display_only():
    names = composition.equipment_names(["armor_Bat"], [], "1995", "FRA")
    assert "AMX-56 Leclerc (CCP 1995)" in names
    assert "CCP 1995" in composition.equipment_names(["armor_Bat"], [], "1995", "")
    assert composition.normalize_country("XXX") == ""


def test_persistence_roundtrip():
    from persistence.divisions import template_from_dict, template_to_dict
    template = DivisionTemplate(name="T", battalions=["L_Inf_Bat"] * 3, equipment="2005",
                                country="FRA", regimental=["AT_company"] + [None] * 14)
    data = template_to_dict(template)
    assert (data["Equipement"], data["Pays"]) == ("2005", "FRA")
    loaded = template_from_dict(data)
    assert (loaded.equipment, loaded.country, loaded.regimental) == \
        ("2005", "FRA", template.regimental)
    assert "Pays" not in template_to_dict(DivisionTemplate(name="Base"))
    assert template_from_dict({"Nom de Template": "X", "Equipement": "zzz"}).equipment == "basic"


def test_unknown_equipment_is_rejected():
    with pytest.raises(ValueError):
        aggregate(["L_Inf_Bat"], [], "1999")
    assert composition.normalize_equipment("1999") == "basic"


# ------------------------------------------------- exemples et fichiers

def test_example_templates_are_valid_and_up_to_date():
    from persistence.divisions import DivisionStore
    templates = [t for t in DivisionStore(ROOT / "saves" / "divisions").list_templates()
                 if t.folder.startswith("MD")]
    assert len(templates) == 30
    for t in templates:
        assert composition.validate_grid(t.grid, t.support_companies, t.regimental) == [], t.name
        stats, recon = aggregate(t.battalions, t.support_companies, t.equipment,
                                 [r for r in t.regimental if r])
        assert t.stats == stats and t.recon == pytest.approx(recon), t.name


def test_data_files_are_in_sync_with_extraction():
    sys.path.insert(0, str(ROOT / "tools"))
    import build_data
    result = build_data.build()
    for name in ("battalions", "equipment", "rules", "countries", "tactics", "terrains",
                 "weather", "temperature", "leader_traits", "experience", "doctrines",
                 "examples"):
        with open(ROOT / "data" / f"{name}.json", encoding="utf-8") as f:
            on_disk = json.load(f)
        expected = result[name]
        assert (on_disk["battalions"] if name == "battalions" else on_disk) == expected, name


def test_rules_match_the_mod():
    assert RULES.str_dice == 4 and RULES.engagement_width_per_width == 3
    assert RULES.first_target_share == pytest.approx(0.29)
    assert RULES.hit_chance_defended == pytest.approx(0.2)
    assert RULES.reinforce_chance == pytest.approx(0.05)
    assert RULES.tactic_swap_hours == 24 and RULES.recon_skill_impact == 2.5
    assert len(RULES.piercing_thresholds) == 11
    assert RULES.pen_vs_average == pytest.approx(0.425)


def test_experience_levels_rule():
    """D8 : bonus du niveau i = (i − 1) × EXPERIENCE_COMBAT_FACTOR."""
    from engine.division import DEFAULT_EXPERIENCE, EXPERIENCE_BONUS
    bonuses = list(EXPERIENCE_BONUS.values())
    assert len(bonuses) == 10
    assert bonuses[0] == pytest.approx(-5) and bonuses[1] == 0 and bonuses[-1] == pytest.approx(40)
    assert EXPERIENCE_BONUS[DEFAULT_EXPERIENCE] == 0
    # la même règle redonne les valeurs vanilla avec 0,25 et 4 seuils
    assert [(i - 1) * 25 for i in range(5)] == [-25, 0, 25, 50, 75]


def test_terrains_from_files():
    from engine.gamedata import TERRAINS
    assert (TERRAINS["plains"].combat_width, TERRAINS["plains"].extra_width_per_direction) == (144, 72)
    assert TERRAINS["mountain"].attack_modifier == pytest.approx(-0.2)
    assert TERRAINS["urban"].defense_modifier == pytest.approx(0.3)
    assert "supercity" in TERRAINS


# ------------------------------------------------ bataillons personnalisés

@pytest.fixture
def custom_path(tmp_path, monkeypatch):
    path = tmp_path / "battalions_custom.json"
    monkeypatch.setattr(composition, "CUSTOM_BATTALIONS_PATH", path)
    yield path
    path.unlink(missing_ok=True)
    composition.reload()


def _custom_battalion(bid="custom_infanterie_elite", line=True):
    return BattalionDef(
        id=bid, nom="Infanterie d'élite", group="infantry" if line else "soutien",
        line=line, width=2 if line else 0, hp=30, org=80, soft=8, hard=1, air=0,
        defense=40, breakthrough=5, armor=0, piercing=2, hardness=0.0, speed=4,
        custom=True)


def test_custom_battalion_upsert_merges_into_tables(custom_path):
    CustomBattalionStore(custom_path).upsert(_custom_battalion())
    b = composition.BATTALIONS["custom_infanterie_elite"]
    assert b.custom and b.categorie_colonne == "infantry"
    stats, _ = composition.aggregate(["custom_infanterie_elite"] * 5, [])
    assert (stats.hp, stats.soft_attack) == (150, 40)


def test_custom_support_company_and_delete(custom_path):
    store = CustomBattalionStore(custom_path)
    store.upsert(_custom_battalion(bid="custom_soutien", line=False))
    assert "custom_soutien" in composition.SUPPORT_COMPANIES
    assert store.delete("custom_soutien") is True
    assert "custom_soutien" not in composition.BATTALIONS


def test_custom_battalion_is_not_rescaled(custom_path):
    CustomBattalionStore(custom_path).upsert(_custom_battalion(bid="L_Inf_Bat"))
    assert composition.BATTALIONS["L_Inf_Bat"].custom
    assert aggregate(["L_Inf_Bat"], [], "2015")[0] == aggregate(["L_Inf_Bat"], [], "basic")[0]


# ------------------------------------------------ calibrage

def test_better_equipment_shortens_battles():
    from engine.battle import Battle
    from engine.params import BattleParams

    battalions = ["L_Inf_Bat"] * 6

    def median_duration(gen):
        stats, recon = aggregate(battalions, [], gen)
        tpl = DivisionTemplate(name="T", stats=stats, recon=recon,
                               battalions=battalions, equipment=gen)
        rounds = []
        for seed in range(15):
            b = Battle(BattleParams(), seed=seed, use_tactics=False)
            b.attacker.add_division(tpl.spawn())
            b.defender.add_division(tpl.spawn())
            b.run_rounds(3000)
            assert b.is_over
            rounds.append(b.round)
        return sorted(rounds)[len(rounds) // 2]

    assert median_duration("2025") < median_duration("basic")
