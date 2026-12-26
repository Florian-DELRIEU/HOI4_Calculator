"""Compléments terrestres : doctrines, traits, préparation, appuis, pertes."""
import pytest

from engine import air, army, composition, modifiers
from engine.battle import Battle
from engine.designer import CHARS, Design, default_design
from engine.division import DivisionTemplate
from engine.effects import DoctrineChoice, Effects
from engine.equipment import fuel_factors
from engine.leader import Leader, trait_id
from engine.params import BattleParams


def template(battalions, supports=(), **kwargs):
    stats, recon = composition.aggregate(list(battalions), list(supports), "1939")
    return DivisionTemplate("Test", stats, battalions=list(battalions), recon=recon,
                            support_companies=list(supports), equipment="1939", **kwargs)


def battle(atk=("infantry",) * 9, deff=("infantry",) * 9, support=(), **params):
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
    # génie : attaque douce −50 % ; +10 % de doctrine -> × 0,6 et non × 0,55
    fx = Effects(units={"engineer": {"soft_attack": 0.1}})
    base = composition.effective_units([], ["engineer"])[0].soft
    assert composition.effective_units([], ["engineer"], effects=fx)[0].soft == (
        pytest.approx(base / 0.5 * 0.6))


def test_doctrine_flat_bonuses_and_strength_factor():
    fx = Effects(units={"category_light_infantry": {
        "max_organisation": 5, "max_strength": 1, "max_strength_factor": 0.1,
        "combat_width": -0.4, "supply_consumption": -1}})
    unit = composition.effective_units(["infantry"], [], effects=fx)[0]
    assert (unit.org, unit.width) == (65, 1.6)
    assert unit.hp == pytest.approx((25 + 1) * 1.1)
    assert unit.supply_use == composition.MIN_SUPPLY_USE


def test_doctrine_company_bonus_needs_the_company():
    fx = Effects(support=[{"source": "recon", "cible": "category_light_infantry",
                           "ajout": True, "stats": {"max_organisation": 5}}])
    assert composition.effective_units(["infantry"], [], effects=fx)[0].org == 60
    assert composition.effective_units(["infantry"], ["recon"], effects=fx)[0].org == 65


def test_division_refresh_is_reversible_and_keeps_manual_edits():
    division = template(["infantry"] * 9).spawn()
    division.stats.soft_attack += 10
    before = division.stats.copy()
    fx = Effects(units={"infantry": {"soft_attack": 0.1, "max_organisation": 10}})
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
    assert fx.mod("army_armor_attack_factor") == pytest.approx(0.08)
    assert fx.mod("breakthrough_factor") == pytest.approx(0.1)


def test_unit_type_bonus_follows_the_share_of_battalions():
    b = battle(atk=("medium_tank",) * 4 + ("infantry",) * 4)
    b.attacker.leader = Leader("G", traits=["panzer_leader"])
    b.refresh_units()
    assert entry(attack(b), "Traits et doctrines (type") == pytest.approx(16 * 0.5)


def test_terrain_trait_applies_to_the_attack():
    b = battle(terrain_id="mountain")
    before = entry(attack(b), "Terrain")
    b.attacker.leader = Leader("G", traits=["trait_mountaineer"])
    b.refresh_units()
    assert entry(attack(b), "Terrain") == pytest.approx(before + 10)


def test_old_trait_names_are_still_understood():
    assert trait_id("Engineer") == "trait_engineer"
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
    assert army.planning(5, none) == pytest.approx(0.10)
    assert army.planning(100, none) == pytest.approx(0.30)
    assert army.planning(100, none, Leader("G", planning_level=5)) == pytest.approx(0.40)
    assert army.planning_left(0.3, 24, none, manual=False) == pytest.approx(0.29)
    assert army.planning_left(0.3, 24, none, manual=True) == pytest.approx(0.27)


def test_entrenchment_by_days_counts_engineers():
    b = battle(support=("engineer",), preparation_days=30)
    # 5 de base + 2 du génie + 0,2 par bataillon d'infanterie légère
    assert b.entrenchment_of(b.defender.divisions[0]) == pytest.approx(5 + 2 + 9 * 0.2)
    b.params.preparation_days = 3
    assert b.entrenchment_of(b.defender.divisions[0]) == pytest.approx(3)


# --------------------------------------------------- appuis et logistique

def test_shore_bombardment_is_capped():
    b = battle()
    b.params.defender.shore_heavy_attack = 200
    b.params.defender.shore_light_attack = 40
    assert entry(attack(b), "Bombardement") == pytest.approx(-(200 * 0.05 + 40 * 0.025))
    b.params.defender.shore_heavy_attack = 5000
    assert entry(attack(b), "Bombardement") == pytest.approx(-33)


def test_railway_gun_reduces_forts_and_entrenchment():
    b = battle(fort_level=4, entrenchment=10)
    b.params.attacker.railway_gun = "railway_gun"
    assert entry(attack(b), "Fort") == pytest.approx(-60 * (1 - 0.25 * 1.333))
    assert entry(defense(b), "Retranchement") == pytest.approx(20 * 0.8)
    assert entry(defense(b), "Canon") == pytest.approx(-10)


def test_fuel_penalty_starts_under_a_quarter():
    assert fuel_factors(0.25) == (1.0, 1.0)
    assert fuel_factors(0.0) == pytest.approx((0.1, 0.4))
    tanks = template(["medium_tank"] * 5).spawn()
    full = tanks.stats.copy()
    tanks.refresh(Effects(), fuel=0.0)
    assert tanks.stats.soft_attack == pytest.approx(full.soft_attack * 0.1)
    assert tanks.stats.speed == pytest.approx(full.speed * 0.4)
    foot = template(["infantry"] * 5).spawn()
    foot.refresh(Effects(), fuel=0.0)
    assert foot.stats.soft_attack == template(["infantry"] * 5).stats.soft_attack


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
    fx = Effects(units={"category_cas": {"air_ground_attack": 0.1}},
                 mods={"ground_attack_factor": 0.05})
    side = b.params.attacker
    assert air.ground_attack(side, fx) == pytest.approx(air.ground_attack(side) * 1.15)


# ------------------------------------------------------------------ pertes

def test_losses_recovery_and_capture():
    b = battle(support=("maintenance",))
    attacker, defender = b.attacker.divisions[0], b.defender.divisions[0]
    attacker.current_hp = attacker.stats.hp * 0.9
    defender.current_hp = defender.stats.hp * 0.5
    b.result = "attacker"
    report = b.casualty_report()
    winner, loser = report["attacker"], report["defender"]
    men = sum(u.manpower for u in attacker.template.units())
    assert winner["hommes_perdus"] == pytest.approx(men * 0.1 * 0.7, abs=1)
    rifles = "infantry_equipment_2"     # modèle de 1939
    assert loser["equipement"][rifles]["perdu"] == pytest.approx(900 * 0.5 * 0.7, abs=0.1)
    assert loser["equipement"][rifles]["recupere"] == 0
    # fiabilité 90 % × 1,05 grâce à la maintenance ; 40 % × fiabilité²
    assert winner["equipement"][rifles]["recupere"] == pytest.approx(
        900 * 0.07 * 0.4 * (0.9 * 1.05) ** 2, abs=0.1)
    assert winner["capture"][rifles] == pytest.approx(900 * 0.35 * 0.05, abs=0.1)


# ----------------------------------------------------------- chars conçus

def tank(role="") -> Design:
    design = default_design(CHARS, "medium_tank_chassis_1")
    design.name, design.role = "Mon char", role
    return design


def test_custom_tank_replaces_the_generic_model():
    design = tank()
    designs = {design.equipment_archetype(): design.to_dict()}
    unit = composition.effective_units(["medium_tank"], [], "1939", designs=designs)[0]
    stats = design.stats()
    assert unit.armor == pytest.approx(stats["armor_value"], abs=1e-3)
    assert unit.breakthrough == pytest.approx(stats["breakthrough"] * 1.15, abs=1e-3)


def test_tank_role_decides_the_equipment():
    assert tank().equipment_archetype() == "medium_tank_chassis"
    assert tank("anti_tank").equipment_archetype() == "medium_tank_destroyer_chassis"
    assert tank("flame").equipment_archetype() == "medium_tank_flame_chassis"
    assert composition.to_design(["medium_flame_tank", "medium_tank"]) == [
        "medium_tank_flame_chassis"]


def test_flame_tanks_and_engineers_unlock_their_tactics():
    from engine.tactics import TacticContext
    b = battle(support=("engineer", "medium_flame_tank"))
    context = TacticContext(b.attacker, b)
    assert context.has_flag("has_engineers") and context.has_flag("has_flame_tanks")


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
