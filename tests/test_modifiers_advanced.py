"""Tests jalon 4 : météo, aviation, ravitaillement, érosion de fort."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest

from engine import modifiers
from engine.battle import Battle
from engine.leader import Leader
from engine.params import BattleParams
from tests.test_engine import _battle_with_divisions, make_template


def test_weather_deep_snow_penalties():
    battle = _battle_with_divisions(weather_id="deep_snow")
    battle.run_round()
    div = battle.attacker.frontline[0]
    atk = dict(modifiers.attack_entries(div, battle.attacker, battle))
    assert atk["Météo (Neige profonde)"] == pytest.approx(-40.0)
    # La percée de l'attaquant subit le modificateur breakthrough (−40 %)
    deff = dict(modifiers.defense_entries(div, battle.attacker, battle))
    assert deff["Météo (Neige profonde)"] == pytest.approx(-40.0)


def test_weather_flood_boosts_defender():
    battle = _battle_with_divisions(weather_id="flood")
    battle.run_round()
    div = battle.defender.frontline[0]
    entries = dict(modifiers.defense_entries(div, battle.defender, battle))
    assert entries["Météo (Inondation)"] == pytest.approx(50.0)


def test_enemy_air_superiority_terrain_mitigation():
    # En urbain, la supériorité aérienne ennemie est atténuée de 50 %
    battle = _battle_with_divisions(terrain_id="urban")
    battle.params.attacker.enemy_air_superiority = 0.35
    battle.run_round()
    div = battle.attacker.frontline[0]
    entries = dict(modifiers.defense_entries(div, battle.attacker, battle))
    assert entries["Supériorité aérienne ennemie"] == pytest.approx(-17.5)
    attack = dict(modifiers.attack_entries(div, battle.attacker, battle))
    assert "Supériorité aérienne ennemie" not in attack


def test_air_support_boosts_attack_and_defense():
    battle = _battle_with_divisions()
    battle.params.defender.air_support_bonus = 0.25
    battle.run_round()
    div = battle.defender.frontline[0]
    for entries in (modifiers.attack_entries, modifiers.defense_entries):
        assert dict(entries(div, battle.defender, battle))["Soutien aérien"] == 25.0


def _composed_battle(units, supports=(), **params):
    from engine.division import DivisionTemplate
    battle = Battle(BattleParams(**params), seed=1)
    for camp in (battle.attacker, battle.defender):
        template = DivisionTemplate(name="c", battalions=list(units),
                                    support_companies=list(supports))
        camp.add_division(template.spawn())
    return battle


def _entries(battle, side, function):
    camp = battle.camp(side)
    return dict(function(camp.divisions[0], camp, battle))


def test_unit_terrain_adds_to_terrain_penalty():
    battle = _composed_battle(["mountain"], terrain_id="mountain")
    atk = _entries(battle, "attacker", modifiers.attack_entries)
    assert atk["Terrain (Montagne), unités comprises"] == pytest.approx(-15.0)
    defense = _entries(battle, "defender", modifiers.defense_entries)
    assert defense["Terrain (Montagne), unités comprises"] == pytest.approx(10.0)


def test_unit_river_can_exceed_penalty_but_amphibious_cannot():
    battle = _composed_battle(["marines"], small_river=True, naval_invasion=True)
    atk = _entries(battle, "attacker", modifiers.attack_entries)
    assert "Petite rivière, unités comprises" not in atk          # −30 + 30 = 0
    assert "Débarquement amphibie, unités comprises" not in atk   # −50 + 50 = 0


def test_engineers_help_against_fort_and_river():
    battle = _composed_battle(["infantry"], ["engineer"], fort_level=2, small_river=True)
    atk = _entries(battle, "attacker", modifiers.attack_entries)
    assert atk["Fort niveau 2, unités comprises"] == pytest.approx(-20.0)
    breakthrough = _entries(battle, "attacker", modifiers.defense_entries)
    assert breakthrough["Fort niveau 2, unités comprises"] == pytest.approx(-5.0)
    assert breakthrough["Petite rivière, unités comprises"] == pytest.approx(-5.0)
    defense = _entries(battle, "defender", modifiers.defense_entries)
    assert defense["Défense du fort, unités comprises"] == pytest.approx(25.0)


def test_penalty_below_minus_100_does_not_flip_sign():
    assert modifiers.combine([("a", -130.0), ("b", -130.0)]) == modifiers.MIN_FACTOR


def test_supply_shortage_asymmetric():
    battle = _battle_with_divisions()
    battle.params.attacker.supply_shortage = 1.0
    battle.params.defender.supply_shortage = 1.0
    battle.run_round()
    atk_div = battle.attacker.frontline[0]
    def_div = battle.defender.frontline[0]
    atk_attack = dict(modifiers.attack_entries(atk_div, battle.attacker, battle))
    atk_defense = dict(modifiers.defense_entries(atk_div, battle.attacker, battle))
    def_attack = dict(modifiers.attack_entries(def_div, battle.defender, battle))
    def_defense = dict(modifiers.defense_entries(def_div, battle.defender, battle))
    assert atk_attack["Manque de ravitaillement"] == pytest.approx(-25.0)
    assert atk_defense["Manque de ravitaillement"] == pytest.approx(-65.0)
    assert def_attack["Manque de ravitaillement"] == pytest.approx(-35.0)
    assert def_defense["Manque de ravitaillement"] == pytest.approx(-15.0)


def test_paradrop_penalty_expires():
    battle = _battle_with_divisions()
    battle.run_round()
    div = battle.attacker.frontline[0]
    div.paradropped_rounds_left = 2
    entries = dict(modifiers.attack_entries(div, battle.attacker, battle))
    assert entries["Parachutage récent"] == pytest.approx(-30.0)
    battle.run_rounds(2)
    entries = dict(modifiers.attack_entries(div, battle.attacker, battle))
    assert "Parachutage récent" not in entries


def test_fort_erosion_reduces_level():
    battle = Battle(BattleParams(fort_level=2), seed=3)
    battle.attacker.add_division(make_template(soft=400).spawn())
    battle.defender.add_division(make_template(defense=400, org=500, hp=5000).spawn())
    battle.apply_fort_damage(1.1)
    assert battle.params.fort_level == 1
    battle.apply_fort_damage(3)
    assert battle.params.fort_level == 0


def test_fort_erodes_during_long_battle():
    battle = Battle(BattleParams(fort_level=1), seed=8)
    battle.attacker.add_division(make_template(soft=600, org=2000, hp=5000).spawn())
    battle.defender.add_division(make_template(defense=100, org=2000, hp=5000).spawn())
    battle.run_rounds(300)
    assert battle.params.fort_level == 0
    assert any("fortifications" in e for log in battle.logs for e in log.events)


# --------------------------------------------------- extra : température

def test_temperature_very_cold_penalty():
    battle = _battle_with_divisions(temperature_id="very_cold")
    battle.run_round()
    div = battle.attacker.frontline[0]
    entries = dict(modifiers.attack_entries(div, battle.attacker, battle))
    assert entries["Température (Très froid)"] == pytest.approx(-10.0)
    # S'applique aussi au défenseur (les deux camps subissent la température)
    div_def = battle.defender.frontline[0]
    entries_def = dict(modifiers.attack_entries(div_def, battle.defender, battle))
    assert entries_def["Température (Très froid)"] == pytest.approx(-10.0)


def test_temperature_extreme_cold_hits_breakthrough():
    battle = _battle_with_divisions(temperature_id="extreme_cold")
    battle.run_round()
    div = battle.attacker.frontline[0]
    entries = dict(modifiers.defense_entries(div, battle.attacker, battle))
    assert entries["Température (Froid extrême)"] == pytest.approx(-30.0)


def test_anti_air_reduces_air_superiority():
    assert modifiers.anti_air_reduction(0) == 0.0
    # x = 625 quand l'attaque aérienne vaut 625^(2/3) : moitié du maximum
    assert modifiers.anti_air_reduction(625 ** (2 / 3)) == pytest.approx(0.375)
    battle = _battle_with_divisions()
    battle.params.attacker.enemy_air_superiority = 0.35
    battle.run_round()
    div = battle.attacker.frontline[0]
    div.stats.air_attack = 625 ** (2 / 3)
    entries = dict(modifiers.defense_entries(div, battle.attacker, battle))
    assert entries["Supériorité aérienne ennemie"] == pytest.approx(-35 * 0.625)


def test_temperature_extreme_hot_penalty():
    battle = _battle_with_divisions(temperature_id="extreme_hot")
    battle.run_round()
    div = battle.attacker.frontline[0]
    entries = dict(modifiers.attack_entries(div, battle.attacker, battle))
    assert entries["Température (Chaleur extrême)"] == pytest.approx(-10.0)


def test_temperature_normal_has_no_effect():
    battle = _battle_with_divisions(temperature_id="normal")
    battle.run_round()
    div = battle.attacker.frontline[0]
    entries = dict(modifiers.attack_entries(div, battle.attacker, battle))
    assert "Température (Normale)" not in entries
    assert not any("Température" in label for label in entries)


# --------------------------------------- extra : débarquement progressif

def test_naval_invasion_simplified_stays_fixed_50_percent():
    battle = _battle_with_divisions(naval_invasion=True, naval_invasion_advanced=False)
    battle.run_rounds(10)
    div = battle.attacker.frontline[0]
    entries = dict(modifiers.attack_entries(div, battle.attacker, battle))
    assert entries["Débarquement amphibie"] == pytest.approx(-50.0)
    assert "Débarquement amphibie (progressif)" not in entries


def test_naval_invasion_progress_scales_attack_and_breakthrough():
    battle = _battle_with_divisions(naval_invasion=True, naval_invasion_advanced=True)
    assert battle.invasion_factors == (0.2, 1.5)
    battle.naval_invasion_round = 24
    assert battle.invasion_factors == pytest.approx((0.6, 1.25))
    battle.run_round()
    div = battle.attacker.frontline[0]
    entries = dict(modifiers.attack_entries(div, battle.attacker, battle))
    assert entries["Débarquement amphibie"] == pytest.approx(-50.0)
    assert entries["Avancée du débarquement"] == pytest.approx(-38.3333, abs=1e-3)
    battle.naval_invasion_round = 100
    assert battle.invasion_factors == (1.0, 1.0)


def test_multiple_combats_and_field_marshal():
    battle = _battle_with_divisions()
    battle.run_round()
    div = battle.attacker.frontline[0]
    battle.params.attacker.multiple_combats = True
    battle.attacker.field_marshal = Leader("M", attack_level=4)
    entries = dict(modifiers.attack_entries(div, battle.attacker, battle))
    assert entries["Plusieurs combats"] == -50.0
    assert entries["Compétence du maréchal"] == pytest.approx(5.0)


def test_reinforce_chance_uses_initiative_speed_and_side_bonus():
    battle = _battle_with_divisions()
    div = battle.attacker.divisions[0]
    div.stats.initiative, div.stats.speed = 0.2, 8.0
    battle.params.attacker.reinforce_rate = 0.05
    assert battle.attacker.reinforce_chance(div, battle) == pytest.approx(0.13)


def test_naval_invasion_advanced_only_progresses_while_flag_active():
    battle = _battle_with_divisions(naval_invasion=False, naval_invasion_advanced=True)
    battle.run_rounds(5)
    assert battle.naval_invasion_round == 0


# --------------------------------- extra : instantané d'environnement (logs)

def test_environment_snapshot_always_shows_terrain_weather_night():
    battle = _battle_with_divisions(terrain_id="urban", weather_id="rain", is_night=True)
    battle.run_round()
    snap = battle.logs[-1].environment
    assert "Terrain : Urbain" in snap
    assert "Météo : Pluie" in snap
    assert "Nuit : Oui" in snap


def test_environment_snapshot_night_off_shown_explicitly():
    battle = _battle_with_divisions(is_night=False)
    battle.run_round()
    assert "Nuit : Non" in battle.logs[-1].environment


def test_environment_snapshot_includes_naval_invasion_progressive_state():
    battle = _battle_with_divisions(naval_invasion=True, naval_invasion_advanced=True)
    battle.run_round()
    snap = battle.logs[-1].environment
    assert "Débarquement amphibie : progressif" in snap
    assert "tour 1/48" in snap


def test_environment_snapshot_includes_fort_integrity():
    battle = Battle(BattleParams(fort_level=2), seed=5)
    battle.attacker.add_division(make_template().spawn())
    battle.defender.add_division(make_template().spawn())
    battle.run_round()
    snap = battle.logs[-1].environment
    assert "Fort : niveau 2 (intégrité 100%)" in snap
