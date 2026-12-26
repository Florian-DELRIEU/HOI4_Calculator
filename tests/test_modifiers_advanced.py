"""Tests jalon 4 : météo, aviation, ravitaillement, érosion de fort."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest

from engine import modifiers
from engine.battle import FORT_INTEGRITY_PER_LEVEL, Battle
from engine.params import BattleParams
from tests.test_engine import _battle_with_divisions, make_template


def test_weather_deep_snow_penalties():
    battle = _battle_with_divisions(weather_id="ground_snow_high")   # weather_ground_snow_high
    battle.run_round()
    div = battle.attacker.frontline[0]
    atk = dict(modifiers.attack_entries(div, battle.attacker, battle))
    assert atk["Météo (Neige profonde)"] == pytest.approx(-40.0)
    # La percée de l'attaquant subit le modificateur breakthrough (−30 %)
    deff = dict(modifiers.defense_entries(div, battle.attacker, battle))
    assert deff["Météo (Neige profonde)"] == pytest.approx(-30.0)


def test_weather_flood_boosts_defender():
    battle = _battle_with_divisions(weather_id="flooded")
    battle.run_round()
    div = battle.defender.frontline[0]
    entries = dict(modifiers.defense_entries(div, battle.defender, battle))
    assert entries["Météo (Inondation)"] == pytest.approx(50.0)


def test_enemy_air_superiority_terrain_mitigation():
    # En urbain (MD), la supériorité aérienne ennemie est atténuée de 75 %
    battle = _battle_with_divisions(terrain_id="urban")
    battle.params.attacker.enemy_air_superiority = 0.35
    battle.run_round()
    div = battle.attacker.frontline[0]
    entries = dict(modifiers.defense_entries(div, battle.attacker, battle))
    assert "Supériorité aérienne ennemie" not in dict(
        modifiers.attack_entries(div, battle.attacker, battle))
    assert entries["Supériorité aérienne ennemie"] == pytest.approx(-35.0 * 0.25)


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
    assert entries["Parachutage récent"] == pytest.approx(-15.0)      # PARADROP_PENALTY MD
    battle.run_rounds(2)
    entries = dict(modifiers.attack_entries(div, battle.attacker, battle))
    assert "Parachutage récent" not in entries


def test_fort_erosion_reduces_level():
    battle = Battle(BattleParams(fort_level=2), seed=3)
    battle.attacker.add_division(make_template(soft=400).spawn())
    battle.defender.add_division(make_template(defense=400, org=500, hp=5000).spawn())
    battle.apply_fort_damage(FORT_INTEGRITY_PER_LEVEL * 1.1)
    assert battle.params.fort_level == 1
    battle.apply_fort_damage(FORT_INTEGRITY_PER_LEVEL * 3)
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


def test_temperature_extreme_hot_penalty():
    battle = _battle_with_divisions(temperature_id="extreme_hot")
    battle.run_round()
    div = battle.attacker.frontline[0]
    entries = dict(modifiers.attack_entries(div, battle.attacker, battle))
    assert entries["Température (Chaleur extrême)"] == pytest.approx(-10.0)
    # « très chaud » n'a aucun effet de combat dans les fichiers (attrition seulement)
    battle = _battle_with_divisions(temperature_id="very_hot")
    battle.run_round()
    div = battle.attacker.frontline[0]
    assert not any("Température" in k for k in dict(modifiers.attack_entries(div, battle.attacker, battle)))


def test_temperature_extreme_cold_hits_breakthrough():
    battle = _battle_with_divisions(temperature_id="extreme_cold")
    battle.run_round()
    div = battle.attacker.frontline[0]
    deff = dict(modifiers.defense_entries(div, battle.attacker, battle))
    assert deff["Température (Froid extrême)"] == pytest.approx(-30.0)


def test_temperature_normal_has_no_effect():
    battle = _battle_with_divisions(temperature_id="normal")
    battle.run_round()
    div = battle.attacker.frontline[0]
    entries = dict(modifiers.attack_entries(div, battle.attacker, battle))
    assert "Température (Normale)" not in entries
    assert not any("Température" in label for label in entries)


# --------------------------------------- extra : débarquement progressif

def test_naval_invasion_simplified_stays_fixed_penalty():
    battle = _battle_with_divisions(naval_invasion=True, naval_invasion_advanced=False)
    battle.run_rounds(10)
    div = battle.attacker.frontline[0]
    entries = dict(modifiers.attack_entries(div, battle.attacker, battle))
    assert entries["Débarquement amphibie"] == pytest.approx(-35.0)   # AMPHIBIOUS_LANDING_PENALTY MD
    assert "Avancée du débarquement" not in entries


def test_naval_invasion_advances_over_48_hours():
    battle = _battle_with_divisions(naval_invasion=True, naval_invasion_advanced=True)
    battle.run_round()
    div = battle.attacker.frontline[0]
    entries = dict(modifiers.attack_entries(div, battle.attacker, battle))
    # × 0,2 à l'arrivée, × 1 après 48 h (INVASION_*), en plus de la pénalité fixe
    assert entries["Débarquement amphibie"] == pytest.approx(-35.0)
    assert entries["Avancée du débarquement"] == pytest.approx(-80.0 * 47 / 48)


def test_naval_invasion_advanced_decays_to_zero():
    battle = _battle_with_divisions(naval_invasion=True, naval_invasion_advanced=True)
    battle.run_rounds(48)
    div = battle.attacker.frontline[0]
    entries = dict(modifiers.attack_entries(div, battle.attacker, battle))
    assert "Avancée du débarquement" not in entries
    # Ne descend pas sous 0 après la résorption complète
    battle.run_rounds(10)
    entries = dict(modifiers.attack_entries(div, battle.attacker, battle))
    assert "Avancée du débarquement" not in entries


def test_naval_invasion_advanced_only_progresses_while_flag_active():
    battle = _battle_with_divisions(naval_invasion=False, naval_invasion_advanced=True)
    battle.run_rounds(5)
    assert battle.naval_invasion_round == 0


# --------------------------------- extra : instantané d'environnement (logs)

def test_environment_snapshot_always_shows_terrain_weather_night():
    battle = _battle_with_divisions(terrain_id="urban", weather_id="rain_light", is_night=True)
    battle.run_round()
    snap = battle.logs[-1].environment
    assert "Terrain : Ville" in snap        # nom MD de « urban »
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
    assert f"Fort : niveau 2 (intégrité 100%)" in snap
