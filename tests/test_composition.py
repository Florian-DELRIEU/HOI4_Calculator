"""Tests de l'agrégation par bataillons (CDC §6.1) contre les fichiers du jeu."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest

from engine import composition
from engine.composition import (BATTALIONS, LINE_BATTALIONS, SUPPORT_COMPANIES,
                                BattalionDef, aggregate, is_artillery, validate)
from engine.division import DivisionTemplate
from persistence.battalions import CustomBattalionStore

ROOT = Path(__file__).resolve().parent.parent


def test_battalion_tables_loaded():
    required = {"infantry", "bicycle", "mountain", "marines", "paratrooper",
                "cavalry", "motorized", "mechanized", "anti_tank", "anti_air",
                "artillery", "rocket_artillery", "light_tank", "medium_tank",
                "heavy_tank", "modern_tank",
                "light_td", "light_spg", "light_spaa"}
    assert required <= set(LINE_BATTALIONS)
    required_supports = {"recon", "engineer", "field_hospital", "logistics",
                         "maintenance", "military_police", "signal",
                         "support_artillery", "support_anti_tank", "support_anti_air",
                         "support_rocket_artillery",
                         "super_heavy_tank", "super_heavy_td", "super_heavy_spg",
                         "super_heavy_spaa", "land_cruiser"}
    assert required_supports <= set(SUPPORT_COMPANIES)


def test_widths_and_hp_match_game_files():
    # Largeurs : inf/blindés 2, artillerie 3, AT/AA 1, soutien 0
    assert BATTALIONS["infantry"].width == 2
    assert BATTALIONS["light_tank"].width == 2
    assert BATTALIONS["artillery"].width == 3
    assert BATTALIONS["anti_tank"].width == 1
    assert BATTALIONS["anti_air"].width == 1
    assert BATTALIONS["light_spg"].width == 2       # 3 dans d'anciennes versions
    assert BATTALIONS["engineer"].width == 0
    # PV (max_strength)
    assert BATTALIONS["mechanized"].hp == 30
    assert BATTALIONS["infantry"].hp == 25
    assert BATTALIONS["cavalry"].hp == 25
    assert BATTALIONS["motorized"].hp == 27.5
    assert BATTALIONS["paratrooper"].hp == 22
    assert BATTALIONS["mountain"].hp == 20
    assert BATTALIONS["marines"].hp == 20
    assert BATTALIONS["medium_tank"].hp == 2
    assert BATTALIONS["artillery"].hp == 1.6
    assert BATTALIONS["recon"].hp == 2
    assert BATTALIONS["military_police"].hp == 1
    assert BATTALIONS["support_artillery"].hp == 0.2


def test_aggregate_classic_7_2():
    stats, recon = aggregate(["infantry"] * 7 + ["artillery"] * 2, [])
    assert stats.hp == pytest.approx(7 * 25 + 2 * 1.6)          # 178.2
    assert stats.organisation == pytest.approx((7 * 60) / 9, abs=0.01)
    assert stats.soft_attack == pytest.approx(7 * 3 + 2 * 26)   # 73
    assert stats.width == 7 * 2 + 2 * 3                          # 20
    assert stats.speed == 4.0
    assert stats.hardness == 0.0
    assert recon == 0.0


def test_armor_and_piercing_use_40_60():
    """C1 : ARMOR_VS_AVERAGE = PEN_VS_AVERAGE = 0,4 (defines du jeu)."""
    stats, _ = aggregate(["infantry", "medium_tank"], [])
    assert stats.armor == pytest.approx(0.4 * 60 + 0.6 * 30)
    assert stats.piercing == pytest.approx(0.4 * 61 + 0.6 * 31)
    stats, _ = aggregate(["medium_tank"] * 6 + ["mechanized"] * 3, [])
    assert stats.armor == pytest.approx(50.0)       # test de l'audit


def test_aggregate_speed_is_slowest_unit():
    stats, _ = aggregate(["motorized", "heavy_tank"], [])
    assert stats.speed == 5.0
    # compagnies marquées affects_speed = no : sans effet
    assert aggregate(["motorized"], ["engineer"])[0].speed == 12.0
    assert aggregate(["motorized"], ["support_artillery", "logistics"])[0].speed == 12.0


def test_recon_companies_slow_the_division():
    """C2 : sans affects_speed = no, une compagnie compte dans la vitesse."""
    assert aggregate(["motorized"] * 6, ["recon"])[0].speed == pytest.approx(6.4)
    assert aggregate(["motorized"] * 6, ["motorized_recon"])[0].speed == 12
    assert aggregate(["light_tank"] * 4, ["armored_car_recon"])[0].speed == 9
    # la compagnie suit sa génération d'équipement
    assert aggregate(["light_tank"] * 4, ["light_tank_recon"], "1936")[0].speed == 12
    assert aggregate(["motorized"] * 3, ["super_heavy_tank"])[0].speed == 4.0


def test_aggregate_supports_contribute_stats_not_width():
    base, _ = aggregate(["infantry"] * 4, [])
    with_art, recon = aggregate(["infantry"] * 4, ["support_artillery", "recon"])
    assert with_art.width == base.width
    # artillerie de soutien 13, ×1,10 grâce à la reco (catégorie artillerie)
    assert with_art.soft_attack == pytest.approx(base.soft_attack + 13 * 1.1 + 0.3)
    assert recon == 1.0
    with_signal, _ = aggregate(["infantry"] * 4, ["signal"])
    assert with_signal.initiative == pytest.approx(0.10)


def test_aggregate_org_includes_supports():
    stats, _ = aggregate(["infantry"] * 4, ["engineer"])
    assert stats.organisation == pytest.approx((4 * 60 + 20) / 5)


def test_company_effects_on_line_battalions():
    """C5 : battalion_mult des compagnies."""
    assert aggregate(["infantry"] * 7 + ["artillery"] * 2, ["recon"])[0].soft_attack \
        == pytest.approx(7 * 3 + 2 * 26 * 1.1 + 0.3)
    assert aggregate(["infantry"] * 9, ["field_hospital"])[0].hp == pytest.approx(249.5)
    # bonus cumulés : hôpital +10 %, brigade d'hélicoptères +3 %
    assert aggregate(["infantry"] * 3, ["field_hospital", "helicopter_brigade"])[0].hp \
        == pytest.approx(75 * 1.13 + 2 + 2)
    assert aggregate(["light_tank"] * 3, ["light_tank_recon"])[0].hard_attack \
        == pytest.approx((3 * 4 + 1.6) * 1.1)
    # pionniers : +15 % de percée aux marines (la compagnie est elle-même classée marines)
    assert aggregate(["marines"] * 3, ["pioneers"])[0].breakthrough \
        == pytest.approx((3 * 2.6 + BATTALIONS["pioneers"].breakthrough) * 1.15)
    # ajout plat : +0,02 d'initiative par bataillon d'infanterie légère
    assert aggregate(["infantry"] * 3, ["long_range_patrol"])[0].initiative \
        == pytest.approx(0.06)


def test_validation_limits():
    assert validate(["infantry"] * 26, []) != []
    assert validate(["infantry"], ["engineer"] * 6) != []
    assert validate(["engineer"], []) != []          # soutien en ligne interdit
    assert validate(["infantry"], ["infantry"]) != []  # ligne en soutien interdit
    assert validate(["infantry"], ["engineer", "engineer"]) != []  # doublon
    assert validate(["infantry"] * 10, ["engineer", "recon"]) == []
    with pytest.raises(ValueError):
        aggregate(["infantry"] * 26, [])


def test_artillery_ratio_trigger():
    assert is_artillery("artillery")
    assert is_artillery("rocket_artillery")
    assert is_artillery("light_spg")
    assert not is_artillery("infantry")
    template = DivisionTemplate(name="T", battalions=["infantry"] * 8 + ["artillery"] * 2)
    assert template.artillery_ratio() == pytest.approx(0.2)


def test_template_recalculate_roundtrip():
    from persistence.divisions import template_from_dict, template_to_dict
    template = DivisionTemplate(name="Composée",
                                battalions=["infantry"] * 6 + ["artillery"] * 2,
                                support_companies=["engineer", "signal"])
    stats, recon = aggregate(template.battalions, template.support_companies)
    template.stats = stats
    template.recon = recon
    data = template_to_dict(template)
    assert data["Bataillons"] == template.battalions
    assert data["Compagnies de soutien"] == template.support_companies
    loaded = template_from_dict(data)
    assert loaded.battalions == template.battalions
    assert loaded.stats.hp == template.stats.hp


# ------------------------------------------------ données issues du jeu

def test_battalion_data_integrity():
    assert len(LINE_BATTALIONS) == 43
    assert len(SUPPORT_COMPANIES) == 54
    for b in BATTALIONS.values():
        if b.line:
            assert b.width > 0 and b.categorie_colonne != "support", b.id
        else:
            assert b.width == 0 and b.categorie_colonne == "support", b.id
        assert b.hp > 0 and b.nom and b.jeu and b.need, b.id
    # chaque famille d'exclusion compte au moins deux compagnies de soutien
    families: dict[str, list[str]] = {}
    for b in SUPPORT_COMPANIES.values():
        for family in composition.exclusion_families(b):
            families.setdefault(family, []).append(b.id)
    assert all(len(ids) >= 2 for ids in families.values()), families


def test_data_files_are_in_sync_with_extraction():
    """data/battalions.json et data/equipment.json = ce que produit
    tools/build_data.py depuis tools/sources/vanilla_concepteur.json."""
    sys.path.insert(0, str(ROOT / "tools"))
    import build_data
    units, equipment = build_data.build()
    with open(ROOT / "data" / "battalions.json", encoding="utf-8") as f:
        assert json.load(f)["battalions"] == units
    with open(ROOT / "data" / "equipment.json", encoding="utf-8") as f:
        assert json.load(f) == equipment


def test_super_heavy_and_land_cruiser_are_support_companies():
    for uid in ("super_heavy_tank", "super_heavy_td", "super_heavy_spg",
                "super_heavy_spaa", "land_cruiser"):
        assert uid in SUPPORT_COMPANIES and uid not in LINE_BATTALIONS
        assert SUPPORT_COMPANIES[uid].slows_division


def test_unit_stats_match_game_files():
    """C6 : valeurs recalculées depuis l'équipement × modificateurs (1.20.1)."""
    assert BATTALIONS["armored_car"].armor == 3
    assert (BATTALIONS["armored_car"].hp, BATTALIONS["armored_car"].org) == (5, 20)
    assert BATTALIONS["mechanized"].hardness == pytest.approx(0.6)
    assert BATTALIONS["anti_tank"].hardness == pytest.approx(0.1)
    lt = BATTALIONS["light_tank_recon"]           # −60 % propres, pas ceux de la cavalerie
    assert (lt.soft, lt.hard, lt.defense, lt.breakthrough, lt.armor) \
        == pytest.approx((5.2, 1.6, 1.6, 10.4, 4))
    assert BATTALIONS["motorized_recon"].defense == pytest.approx(18.2)
    assert BATTALIONS["assault_battalion"].defense == 20
    assert BATTALIONS["light_spg"].soft == pytest.approx(34 * 1.05)
    assert BATTALIONS["medium_td"].piercing == pytest.approx(88 * 1.15)
    assert BATTALIONS["artillery"].ic_cost == pytest.approx(24 * 3.5)


# Lignes du tableau C6 de l'audit : l'audit donnait les valeurs de la 1.14.1 ;
# le concepteur suit la 1.20.1 (recalculées depuis les fichiers du jeu).
C6_VALUES_1_20_1 = [
    ("light_spg", "width", 2), ("medium_spg", "width", 2),
    ("heavy_spg", "width", 2), ("modern_spg", "width", 2),
    ("light_spg", "soft", 35.7), ("medium_spg", "soft", 44.1),
    ("heavy_spg", "soft", 57.75), ("modern_spg", "soft", 84),
    ("light_spg", "breakthrough", 0.5), ("medium_spg", "breakthrough", 0.75),
    ("light_td", "piercing", 52.5), ("medium_td", "piercing", 101.2),
    ("heavy_td", "piercing", 100.8), ("modern_td", "piercing", 173.25),
    ("light_td", "breakthrough", 0.25), ("medium_td", "breakthrough", 0.325),
    ("heavy_td", "breakthrough", 0.25),
    ("light_spaa", "air", 17.25), ("medium_spaa", "air", 25.3),
    ("heavy_spaa", "air", 19.55), ("modern_spaa", "air", 57.5),
    ("medium_spaa", "breakthrough", 0.625), ("modern_spaa", "breakthrough", 1),
    ("light_tank_recon", "soft", 5.2), ("light_tank_recon", "hard", 1.6),
    ("light_tank_recon", "defense", 1.6), ("light_tank_recon", "breakthrough", 10.4),
    ("light_tank_recon", "armor", 4), ("motorized_recon", "defense", 18.2),
    ("anti_tank", "hardness", 0.1), ("armored_car", "hp", 5), ("armored_car", "org", 20),
    ("assault_battalion", "defense", 20),
    ("artillery", "ic_cost", 84), ("rocket_artillery", "ic_cost", 96),
    ("anti_air", "ic_cost", 144), ("motorized_anti_tank", "ic_cost", 234),
    ("motorized_anti_air", "ic_cost", 234), ("motorized_artillery", "ic_cost", 174),
    ("truck_rocket_artillery", "ic_cost", 186), ("motorized_rocket_artillery", "ic_cost", 232),
    ("light_td", "ic_cost", 320), ("medium_td", "ic_cost", 480), ("modern_td", "ic_cost", 1120),
    ("light_spg", "ic_cost", 320), ("medium_spg", "ic_cost", 480), ("modern_spg", "ic_cost", 1120),
    ("light_spaa", "ic_cost", 400), ("medium_spaa", "ic_cost", 480),
    ("heavy_spaa", "ic_cost", 1000), ("modern_spaa", "ic_cost", 1120),
    ("armored_car", "ic_cost", 180), ("camelry", "ic_cost", 64.5), ("amtrac", "ic_cost", 443),
    ("signal", "ic_cost", 105), ("military_police", "ic_cost", 57.2),
    ("military_police", "training_days", 120),
]


@pytest.mark.parametrize("uid, stat, value", C6_VALUES_1_20_1)
def test_c6_rows_follow_version_1_20_1(uid, stat, value):
    assert getattr(BATTALIONS[uid], stat) == pytest.approx(value)


def test_extraction_is_version_1_20_and_defines_match_the_engine():
    from engine.equipment import FUEL_HOURS
    sys.path.insert(0, str(ROOT / "tools"))
    import build_data
    source = json.loads(build_data.SOURCE.read_text(encoding="utf-8"))
    assert "1.20" in source["version"]
    defines = source["defines"]
    assert defines["ARMOR_VS_AVERAGE"] == composition.ARMOR_VS_AVERAGE
    assert defines["PEN_VS_AVERAGE"] == composition.PEN_VS_AVERAGE
    assert defines["MAX_DIVISION_BRIGADE_WIDTH"] == composition.GRID_COLS
    assert defines["MAX_DIVISION_BRIGADE_HEIGHT"] == composition.GRID_ROWS
    assert defines["MAX_DIVISION_SUPPORT_HEIGHT"] == composition.MAX_SUPPORT_COMPANIES
    assert defines["MAX_REGIMENTAL_SUPPORT_WIDTH"] == composition.MAX_REGIMENTAL_SUPPORTS
    assert defines["FUEL_CAPACITY_DEFAULT_HOURS"] == FUEL_HOURS
    assert BATTALIONS["motorized"].fuel_capacity == pytest.approx(1.2 * 96)


def test_game_units_are_all_covered():
    """C10 : toute unité terrestre des fichiers du jeu est dans le concepteur,
    hors liste d'exclusions explicite."""
    sys.path.insert(0, str(ROOT / "tools"))
    import build_data
    source = json.loads(build_data.SOURCE.read_text(encoding="utf-8"))
    game_ids = {uid for uid in source["units"] if not uid.startswith("hq_")}
    mapped = {game for game, _ in build_data.UNITS.values()}
    assert game_ids - mapped - set(build_data.EXCLUDED) == set()
    assert mapped - game_ids == set()


# ------------------------------------------------------- concepteur (grille)

def test_exclusive_support_families():
    assert validate(["infantry"], ["engineer", "armored_engineer"]) != []
    assert validate(["infantry"], ["recon", "armored_car_recon"]) != []
    assert validate(["infantry"], ["engineer", "recon", "signal"]) == []
    assert composition.blocked_by("pioneers", ["recon", "engineer"]) == "engineer"
    assert composition.blocked_by("pioneers", ["recon"]) is None
    assert composition.blocked_by("engineer", ["engineer"]) is None   # doublon : autre règle


def test_helicopter_companies():
    """Stats et same_support_type des fichiers du jeu."""
    recon = BATTALIONS["helicopter_recon"]
    assert (recon.soft, recon.hard, recon.defense, recon.breakthrough, recon.armor,
            recon.recon) == pytest.approx((3, 0.5, 26, 10, 4, 2))
    brigade = BATTALIONS["helicopter_brigade"]
    assert (brigade.defense, brigade.breakthrough, brigade.armor, brigade.piercing) == (6, 8, 4, 11)
    # la brigade bloque les autres compagnies d'hélicoptères, qui se cumulent entre elles
    for other in ("helicopter_recon", "helicopter_med_evac", "helicopter_transports"):
        assert validate(["infantry"], ["helicopter_brigade", other]) != []
    assert validate(["infantry"], ["helicopter_recon", "helicopter_med_evac",
                                   "helicopter_transports"]) == []
    assert validate(["infantry"], ["field_hospital", "helicopter_med_evac"]) != []
    assert validate(["infantry"], ["logistics", "helicopter_transports"]) != []
    assert validate(["infantry"], ["recon", "helicopter_recon"]) != []
    assert composition.blocked_by("helicopter_brigade", ["helicopter_med_evac"]) \
        == "helicopter_med_evac"


def test_one_battalion_category_per_column():
    """C3 : une seule catégorie de colonne par colonne."""
    slots = [None] * 25
    slots[0], slots[1] = "infantry", "medium_tank"
    problems = composition.validate_grid(slots, [])
    assert len(problems) == 1 and "mélangées" in problems[0]
    slots[1] = "mountain"                          # même catégorie (infantry)
    assert composition.validate_grid(slots, []) == []
    slots[5] = "artillery"                         # autre colonne : permis
    assert composition.validate_grid(slots, []) == []
    assert BATTALIONS["motorized"].categorie_colonne == "mobile"
    assert BATTALIONS["light_spg"].categorie_colonne == "armor_combat_support"


def test_regimental_supports():
    slots = composition.slots_from_list(["infantry"] * 3 + ["artillery"] * 2)
    assert composition.regimental_problem(slots, 0, "field_guns") is None
    # moins de 3 bataillons dans la colonne 2
    assert "3 bataillons" in composition.regimental_problem(slots, 1, "field_guns")
    # soutien de chasseurs de chars : seulement sous des colonnes blindées/mobiles d'appui
    assert "catégorie" in composition.regimental_problem(slots, 0, "light_td_support")
    with_fire, _ = aggregate(["infantry"] * 3, [], "basic", ["fire_support"])
    base, _ = aggregate(["infantry"] * 3, [])
    assert with_fire.hp == pytest.approx(base.hp + 0.6)
    assert with_fire.width == base.width
    # sans effet sur la vitesse
    assert aggregate(["motorized"] * 3, [], "basic", ["mot_fire_support"])[0].speed == 12
    # un soutien régimentaire ne va pas dans les emplacements de division
    assert validate(["infantry"] * 3, ["field_guns"]) != []


def test_grid_slot_helpers():
    slots = composition.slots_from_list(["infantry", "artillery"])
    assert len(slots) == composition.MAX_LINE_BATTALIONS == 25
    # chaque catégorie commence une nouvelle colonne
    assert slots[0] == "infantry" and slots[5] == "artillery"
    slots = composition.slots_from_list(["infantry"] * 7 + ["artillery"] * 2)
    assert slots[:7] == ["infantry"] * 7 and slots[10:12] == ["artillery"] * 2
    sparse = [None] * 25
    sparse[7], sparse[20] = "infantry", "medium_tank"
    assert composition.list_from_slots(sparse) == ["infantry", "medium_tank"]


def test_design_info_sums():
    info = composition.design_info(["infantry"] * 2, ["engineer"])
    assert info.manpower == 2 * 1000 + 300
    assert info.training_days == 120
    assert info.ic_cost == pytest.approx(2 * 100 * 0.43 + 10 * 0.43 + 30 * 4)


def test_terrain_modifiers():
    """C8 : moyenne des bataillons de ligne + somme des compagnies."""
    mods = composition.terrain_modifiers(["medium_tank"], [])
    assert mods["forest"] == {"attack": -0.3, "movement": -0.4}
    mods = composition.terrain_modifiers(["infantry", "infantry", "artillery"], ["engineer"])
    assert mods["forest"]["attack"] == pytest.approx(-0.2 / 3, abs=1e-4)
    assert mods["river"]["defence"] == pytest.approx(0.25)     # génie


def test_grid_persistence_roundtrip_and_legacy():
    from persistence.divisions import template_from_dict, template_to_dict
    grid = [None] * 25
    grid[0], grid[5], grid[10] = "infantry", "artillery", "medium_tank"
    template = DivisionTemplate(name="Grille", battalions=["infantry", "artillery", "medium_tank"],
                                grid=grid, support_companies=["engineer"],
                                regimental=["field_guns", None, None, None, None])
    data = template_to_dict(template)
    assert data["Grille"] == grid
    assert data["Soutien regimentaire"] == ["field_guns", None, None, None, None]
    loaded = template_from_dict(data)
    assert loaded.grid == grid and loaded.regimental == template.regimental
    assert loaded.battalions == ["infantry", "artillery", "medium_tank"]
    # ancien fichier sans « Grille » : lu tel quel, grille reconstruite à l'écriture
    legacy = {"Nom de Template": "Ancien", "Bataillons": ["infantry"] * 3}
    old = template_from_dict(legacy)
    assert old.grid == [] and old.battalions == ["infantry"] * 3 and old.regimental == []
    assert template_to_dict(old)["Grille"][:4] == ["infantry"] * 3 + [None]
    assert "Soutien regimentaire" not in template_to_dict(old)


def test_saved_templates_match_their_composition():
    """Les templates d'exemple composés en bataillons redonnent leurs stats
    enregistrées et respectent la règle des colonnes."""
    from persistence.divisions import DivisionStore
    checked = 0
    for t in DivisionStore(ROOT / "saves" / "divisions").list_templates():
        if not (t.battalions or t.support_companies):
            continue
        grid = t.grid or composition.slots_from_list(t.battalions)
        assert composition.validate_grid(grid, t.support_companies, t.regimental) == [], t.name
        stats, recon = aggregate(t.battalions, t.support_companies, t.equipment,
                                 [r for r in t.regimental if r])
        for attr in ("hp", "organisation", "soft_attack", "hard_attack", "defense",
                     "breakthrough", "armor", "piercing", "hardness", "width",
                     "speed", "initiative", "air_attack"):
            assert getattr(t.stats, attr) == pytest.approx(getattr(stats, attr), abs=0.02), \
                f"{t.name} : {attr}"
        assert t.recon == pytest.approx(recon), t.name
        checked += 1
    assert checked >= 10


# ------------------------------------------------ bataillons personnalisés

@pytest.fixture
def custom_path(tmp_path, monkeypatch):
    """Redirige la persistance des bataillons personnalisés vers un fichier
    temporaire et restaure l'état officiel à la fin."""
    path = tmp_path / "battalions_custom.json"
    monkeypatch.setattr(composition, "CUSTOM_BATTALIONS_PATH", path)
    yield path
    # Supprimer le fichier AVANT de recharger : le monkeypatch du chemin n'est
    # annulé qu'après ce teardown, reload() relirait sinon les unités de test.
    path.unlink(missing_ok=True)
    composition.reload()


def _custom_battalion(bid="custom_infanterie_elite", line=True):
    return BattalionDef(
        id=bid, nom="Infanterie d'élite", group="infanterie" if line else "soutien",
        line=line, width=2 if line else 0, hp=30, org=80, soft=8, hard=1, air=0,
        defense=40, breakthrough=5, armor=0, piercing=2, hardness=0.0, speed=4,
        custom=True)


def test_custom_battalion_upsert_merges_into_tables(custom_path):
    store = CustomBattalionStore(custom_path)
    store.upsert(_custom_battalion())
    assert "custom_infanterie_elite" in composition.LINE_BATTALIONS
    b = composition.BATTALIONS["custom_infanterie_elite"]
    assert b.custom is True and b.nom == "Infanterie d'élite"
    assert b.categorie_colonne == "infantry"       # déduite du groupe
    stats, _ = composition.aggregate(["custom_infanterie_elite"] * 5, [])
    assert stats.hp == 150
    assert stats.soft_attack == 40


def test_custom_battalion_persistence_roundtrip(custom_path):
    store = CustomBattalionStore(custom_path)
    store.upsert(_custom_battalion())
    assert custom_path.exists()
    reloaded = composition.load_custom()
    assert reloaded["custom_infanterie_elite"].defense == 40


def test_custom_support_company(custom_path):
    store = CustomBattalionStore(custom_path)
    store.upsert(_custom_battalion(bid="custom_soutien", line=False))
    assert "custom_soutien" in composition.SUPPORT_COMPANIES
    assert "custom_soutien" not in composition.LINE_BATTALIONS


def test_custom_battalion_delete(custom_path):
    store = CustomBattalionStore(custom_path)
    store.upsert(_custom_battalion())
    assert store.delete("custom_infanterie_elite") is True
    assert "custom_infanterie_elite" not in composition.BATTALIONS
    assert store.delete("inexistant") is False


def test_custom_does_not_break_official(custom_path):
    store = CustomBattalionStore(custom_path)
    store.upsert(_custom_battalion())
    assert composition.BATTALIONS["infantry"].custom is False


def test_custom_battalion_is_not_rescaled(custom_path):
    CustomBattalionStore(custom_path).upsert(_custom_battalion(bid="infantry"))
    assert composition.BATTALIONS["infantry"].custom is True
    assert aggregate(["infantry"], [], "1942")[0] == aggregate(["infantry"], [], "basic")[0]


# ------------------------------------------------- générations d'équipement

def test_default_equipment_leaves_stats_unchanged():
    stats, _ = aggregate(["infantry"] * 4, [])
    explicit, _ = aggregate(["infantry"] * 4, [], "basic")
    assert stats == explicit
    assert stats.soft_attack == 12 and stats.defense == 80 and stats.breakthrough == 8


@pytest.mark.parametrize("gen, soft, hard, defense, brk, pierc", [
    ("1936", 6, 1, 22, 3, 4),
    ("1939", 9, 1.5, 28, 4, 5),
    ("1942", 12, 2, 34, 5, 10),
])
def test_infantry_stats_match_equipment(gen, soft, hard, defense, brk, pierc):
    stats, _ = aggregate(["infantry"], [], gen)
    assert stats.soft_attack == pytest.approx(soft)
    assert stats.hard_attack == pytest.approx(hard)
    assert stats.defense == pytest.approx(defense)
    assert stats.breakthrough == pytest.approx(brk)
    assert stats.piercing == pytest.approx(pierc)
    assert (stats.hp, stats.organisation, stats.width) == (25, 60, 2)


def test_equipment_keeps_unit_specific_modifiers():
    irr, _ = aggregate(["irregular_infantry"], [], "1939")    # −5 % soft, −15 % déf.
    assert irr.soft_attack == pytest.approx(9 * 0.95)
    assert irr.defense == pytest.approx(28 * 0.85)
    mnt, _ = aggregate(["mountain"], [], "1939")              # +30 % percée
    assert mnt.breakthrough == pytest.approx(4 * 1.3)


def test_motorized_is_infantry_plus_truck():
    stats, _ = aggregate(["motorized"], [], "1939")
    assert (stats.soft_attack, stats.defense, stats.breakthrough) == (9, 28, 9)
    assert stats.speed == 12.0 and stats.hardness == pytest.approx(0.1)


def test_every_family_follows_its_generation():
    """C7 : toutes les familles d'équipement, compagnies comprises."""
    assert aggregate(["anti_tank"] * 2 + ["infantry"] * 4, [], "1942")[0].piercing \
        == pytest.approx(58)                      # test de l'audit (antichar II, 1940)
    assert aggregate(["anti_tank"], [], "1939")[0].piercing == 60
    assert aggregate(["anti_tank"], [], "1943")[0].piercing == 125
    assert aggregate(["medium_tank"], [], "1941")[0].armor == 80
    assert aggregate(["mechanized"], [], "1936")[0].defense == 22 + 26   # méca I, la plus ancienne
    # compagnie de soutien : même équipement, malus propre à la compagnie
    sup = aggregate(["infantry"], ["support_artillery"], "1942")[0].soft_attack
    assert sup - aggregate(["infantry"], [], "1942")[0].soft_attack == pytest.approx(34 * 0.5)
    eng = aggregate(["infantry"], ["engineer"], "1942")[0].defense
    assert eng > aggregate(["infantry"], ["engineer"], "basic")[0].defense
    # le coût IC suit l'équipement retenu
    assert composition.design_info(["medium_tank"], [], "1941").ic_cost == 50 * 13


def test_artillery_generations_match_equipment():
    for gen, soft, defense, brk in (("basic", 26, 11, 10), ("1936", 26, 11, 10),
                                    ("1939", 30, 15, 13), ("1942", 34, 19, 16)):
        stats, _ = aggregate(["artillery"], [], gen)
        assert (stats.soft_attack, stats.defense, stats.breakthrough) \
            == pytest.approx((soft, defense, brk)), gen


def test_unknown_equipment_is_rejected():
    with pytest.raises(ValueError):
        aggregate(["infantry"], [], "1999")
    assert composition.normalize_equipment("1999") == "basic"
    assert composition.normalize_equipment(None) == "basic"


def test_equipment_persistence_roundtrip_and_legacy():
    from persistence.divisions import template_from_dict, template_to_dict
    template = DivisionTemplate(name="Équipée", battalions=["infantry"], equipment="1939")
    data = template_to_dict(template)
    assert data["Equipement"] == "1939"
    assert template_from_dict(data).equipment == "1939"
    assert "Equipement" not in template_to_dict(DivisionTemplate(name="Base"))
    assert template_from_dict({"Nom de Template": "Ancien"}).equipment == "basic"
    assert template_from_dict({"Nom de Template": "X", "Equipement": "zzz"}).equipment == "basic"


def test_better_equipment_shortens_battles():
    """Garde-fou de calibrage : à composition égale, une génération plus
    récente raccourcit nettement les combats (mêmes graines)."""
    from engine.battle import Battle
    from engine.params import BattleParams

    battalions = ["infantry"] * 7 + ["artillery"] * 2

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

    basic, y1936, y1942 = median_duration("basic"), median_duration("1936"), median_duration("1942")
    assert y1942 < y1936 < basic
    assert y1936 < 0.85 * basic and y1942 < 0.6 * basic
