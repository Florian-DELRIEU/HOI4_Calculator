"""Compléments terrestres : doctrines, traits, préparation, appuis, pertes."""
import pytest

from engine import air, army, composition, modifiers
from engine.battle import Battle
from engine.division import DivisionTemplate
from engine.effects import DoctrineChoice, Effects
from engine.equipment import fuel_factors
from engine.leader import Leader, trait_id
from engine.params import BattleParams

YEAR = "1995"


def template(battalions, supports=(), equipment=YEAR, **kwargs):
    stats, recon = composition.aggregate(list(battalions), list(supports), equipment)
    return DivisionTemplate("Test", stats, battalions=list(battalions), recon=recon,
                            support_companies=list(supports), equipment=equipment, **kwargs)


def battle(atk=("L_Inf_Bat",) * 9, deff=("L_Inf_Bat",) * 9, support=(), **params):
    b = Battle(BattleParams(**params), seed=1, use_tactics=False)
    b.attacker.add_division(template(atk, support).spawn())
    b.defender.add_division(template(deff, support).spawn())
    b.refresh_units()
    return b


def entry(entries, label):
    return next((v for n, v in entries if n.startswith(label)), None)


def attack(b, camp=None):
    camp = camp or b.attacker
    return modifiers.attack_entries(camp.divisions[0], camp, b)


def defense(b, camp=None):
    camp = camp or b.defender
    return modifiers.defense_entries(camp.divisions[0], camp, b)


# --------------------------------------------------------------- doctrines

def test_doctrine_percentages_add_to_the_unit_own_modifiers():
    # génie : attaque douce −30 % ; +10 % de doctrine -> × 0,8 et non × 0,77
    fx = Effects(units={"L_Engi_Comp": {"soft_attack": 0.1}})
    base = composition.effective_units([], ["L_Engi_Comp"])[0].soft
    assert composition.effective_units([], ["L_Engi_Comp"], effects=fx)[0].soft == (
        pytest.approx(base / 0.7 * 0.8))


def test_doctrine_flat_bonuses_and_strength_factor():
    fx = Effects(units={"category_light_infantry": {
        "max_organisation": 5, "max_strength": 1, "max_strength_factor": 0.1,
        "combat_width": -0.4, "supply_consumption": -1}})
    unit = composition.effective_units(["L_Inf_Bat"], [], effects=fx)[0]
    assert unit.org == 46 + 5 and unit.width == pytest.approx(3 - 0.4)
    assert unit.hp == pytest.approx((20 + 1) * 1.1)
    # la consommation ne descend pas sous le plancher du jeu… ni ne part de zéro
    assert unit.supply_use == 0
    drone = composition.BATTALIONS["Drone_Recce_Comp"]
    assert 0 < drone.supply_use <= composition.MIN_SUPPLY_USE


def test_doctrine_company_bonus_needs_the_company():
    fx = Effects(support=[{"source": "L_Engi_Comp", "cible": "category_light_infantry",
                           "ajout": True, "stats": {"max_organisation": 5}}])
    assert composition.effective_units(["L_Inf_Bat"], [], effects=fx)[0].org == 46
    assert composition.effective_units(["L_Inf_Bat"], ["L_Engi_Comp"], effects=fx)[0].org == 51


def test_division_refresh_is_reversible_and_keeps_manual_edits():
    division = template(["L_Inf_Bat"] * 9).spawn()
    division.stats.soft_attack += 10
    before = division.stats.copy()
    fx = Effects(units={"L_Inf_Bat": {"soft_attack": 0.1, "max_organisation": 10}})
    division.current_org = before.organisation / 2
    division.refresh(fx)
    assert division.stats.soft_attack > before.soft_attack
    assert division.stats.organisation == before.organisation + 10
    assert division.org_ratio == pytest.approx(0.5, abs=1e-3)
    division.refresh(Effects())
    assert division.stats == before


def test_battle_applies_the_country_doctrine():
    b = battle()
    organisation = b.attacker.divisions[0].stats.organisation
    grand = next(iter(army.fx.grand_doctrines("land")))
    b.params.attacker.doctrines = {"land": {"grande": grand, "branches": {}}}
    b.refresh_units()
    expected = DoctrineChoice.from_dict(b.params.attacker.doctrines["land"]).effects()
    assert b.attacker.effects.mods == expected.mods
    assert b.defender.divisions[0].stats.organisation == organisation


# ------------------------------------------------------- général, maréchal

def test_marshal_passes_general_traits_at_half():
    # panzer_leader : trait de général ; aggressive_assaulter : trait de maréchal
    fx = army.marshal_effects(["panzer_leader", "aggressive_assaulter"])
    assert fx.mod("army_armor_attack_factor") == pytest.approx(0.05)
    assert fx.mod("breakthrough_factor") == pytest.approx(0.1)


def test_unit_type_bonus_follows_the_share_of_battalions():
    b = battle(atk=("armor_Bat",) * 4 + ("L_Inf_Bat",) * 4)
    b.attacker.leader = Leader("G", traits=["panzer_leader"])
    b.refresh_units()
    assert entry(attack(b), "Traits et doctrines (type") == pytest.approx(10 * 0.5)


def test_terrain_trait_applies_to_the_attack():
    b = battle(terrain_id="mountain")
    before = entry(attack(b), "Terrain")
    b.attacker.leader = Leader("G", traits=["trait_mountaineer"])
    b.refresh_units()
    assert entry(attack(b), "Terrain") == pytest.approx(before + 10)


def test_old_trait_names_are_still_understood():
    assert trait_id("Engineer") == "trait_engineer"
    assert trait_id("Officier des blindés") == "panzer_leader"
    assert Leader("G", traits=["Panzer Leader"]).has_trait("panzer_leader")
    assert Leader.from_dict({"traits": ["Maison"]}).traits == ["Maison"]


# ------------------------------------------------------------- préparation

def test_planning_applies_to_attack_and_breakthrough():
    b = battle(planning_bonus=0.3)
    assert entry(attack(b), "Bonus de plan") == pytest.approx(30)
    assert entry(defense(b, b.attacker), "Bonus de plan") == pytest.approx(30)


def test_entrenchment_applies_to_attack_and_defense():
    b = battle(entrenchment=5)
    assert entry(attack(b, b.defender), "Retranchement") == pytest.approx(10)
    assert entry(defense(b), "Retranchement") == pytest.approx(10)


def test_planning_by_days_and_decay():
    none = Effects()
    assert army.planning(3, none) == pytest.approx(0.06)
    assert army.planning(100, none) == pytest.approx(0.10)
    assert army.planning(100, none, Leader("G", planning_level=5)) == pytest.approx(0.20)
    assert army.planning_left(0.3, 24, none, manual=False) == pytest.approx(0.29)
    assert army.planning_left(0.3, 24, none, manual=True) == pytest.approx(0.27)


def test_entrenchment_by_days_counts_engineers():
    b = battle(support=("L_Engi_Comp",), preparation_days=30)
    # 10 de base + 2 du génie ; son « +75 % » porte sur l'apport de l'infanterie, nul
    assert b.entrenchment_of(b.defender.divisions[0]) == pytest.approx(10 + 2)
    b.params.preparation_days = 3
    assert b.entrenchment_of(b.defender.divisions[0]) == pytest.approx(3)


# --------------------------------------------------- appuis et logistique

def test_shore_bombardment_is_capped():
    b = battle()
    b.params.defender.shore_heavy_attack = 200
    b.params.defender.shore_light_attack = 40
    assert entry(attack(b), "Bombardement") == pytest.approx(-(200 * 0.001 + 40 * 0.85))
    b.params.defender.shore_light_attack = 5000
    assert entry(attack(b), "Bombardement") == pytest.approx(-75)


def test_fuel_penalty_starts_under_a_quarter():
    assert fuel_factors(0.25) == (1.0, 1.0)
    assert fuel_factors(0.0) == pytest.approx((0.1, 0.7))
    tanks = template(["armor_Bat"] * 5).spawn()
    full = tanks.stats.copy()
    tanks.refresh(Effects(), fuel=0.0)
    assert tanks.stats.soft_attack == pytest.approx(full.soft_attack * 0.1)
    assert tanks.stats.speed == pytest.approx(full.speed * 0.7)
    foot = template(["L_Inf_Bat"] * 5).spawn()
    foot.refresh(Effects(), fuel=0.0)
    assert foot.stats.soft_attack == template(["L_Inf_Bat"] * 5).stats.soft_attack


def test_supply_shortage_caps_organisation():
    b = battle()
    b.params.attacker.supply_shortage = 1.0
    b._supply_limits()
    assert b.attacker.divisions[0].org_ratio == pytest.approx(0.35, abs=1e-3)
    assert b.defender.divisions[0].org_ratio == 1.0


def test_single_division_in_several_combats():
    b = battle()
    b.attacker.divisions[0].multiple_combats = True
    assert entry(attack(b), "Plusieurs combats") == -50
    assert entry(attack(b, b.defender), "Plusieurs combats") is None


def test_air_doctrine_improves_ground_support():
    b = battle()
    fx = Effects(units={"category_CAS": {"air_ground_attack": 0.1}},
                 mods={"ground_attack_factor": 0.05})
    side = b.params.attacker
    assert air.ground_attack(side, fx) == pytest.approx(air.ground_attack(side) * 1.15)


# ------------------------------------------------------------------ pertes

def test_losses_recovery_and_capture():
    b = battle(support=("combat_maintenance_company",))
    attacker, defender = b.attacker.divisions[0], b.defender.divisions[0]
    attacker.current_hp = attacker.stats.hp * 0.9
    defender.current_hp = defender.stats.hp * 0.5
    b.result = "attacker"
    report = b.casualty_report()
    winner, loser = report["attacker"], report["defender"]
    men = sum(u.manpower for u in attacker.template.units())
    assert winner["hommes_perdus"] == pytest.approx(men * 0.1 * 0.665, abs=1)
    rifles = "Small Arms 1995"
    assert loser["equipement"][rifles]["perdu"] == pytest.approx(2000 * 0.5 * 0.665, abs=0.1)
    assert loser["equipement"][rifles]["recupere"] == 0
    # fiabilité 90 % × 1,10 grâce à la maintenance ; 40 % × fiabilité²
    assert winner["equipement"][rifles]["recupere"] == pytest.approx(
        2000 * 0.0665 * 0.4 * (0.9 * 1.1) ** 2, abs=0.1)
    assert winner["capture"][rifles] == pytest.approx(
        665 * (0.05 + 0.05), abs=0.1)


# ------------------------------------------------- matériel et sauvegardes

def test_each_camp_can_have_its_own_equipment_year():
    b = battle(atk=("armor_Bat",) * 4, deff=("armor_Bat",) * 4)
    old = b.defender.divisions[0].stats.soft_attack
    b.params.attacker.equipment_year = 2015
    b.refresh_units()
    modern = template(("armor_Bat",) * 4, equipment="2015").spawn()
    assert b.attacker.divisions[0].stats.soft_attack == modern.stats.soft_attack > old
    assert b.defender.divisions[0].stats.soft_attack == old


def test_equipment_doctrine_improves_the_weapons():
    archetype = "infantry_weapons_type"
    fx = Effects(equipment={archetype: {"soft_attack": 0.1}})
    base = composition.effective_units(["L_Inf_Bat"], [], YEAR)[0]
    better = composition.effective_units(["L_Inf_Bat"], [], YEAR, effects=fx)[0]
    assert base.soft < better.soft <= base.soft * 1.1 + 1e-6


def test_saved_battle_restores_doctrine_and_state(tmp_path):
    from persistence.battles import battle_from_dict, battle_to_dict
    b = battle()
    grand = next(iter(army.fx.grand_doctrines("land")))
    b.params.attacker.doctrines = {"land": {"grande": grand, "branches": {}}}
    b.attacker.divisions[0].multiple_combats = True
    b.run_rounds(5)
    copy, _ = battle_from_dict(battle_to_dict(b))
    old, new = b.attacker.divisions[0], copy.attacker.divisions[0]
    assert new.stats == old.stats and new.multiple_combats
    assert (new.current_hp, new.current_org) == (old.current_hp, old.current_org)
    assert b.run_round().attacks == copy.run_round().attacks
