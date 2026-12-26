"""Tests du système de tactiques (jalon 2)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest

from engine.battle import Battle
from engine.division import DivisionStats, DivisionTemplate
from engine.leader import Leader, LeaderAbility
from engine.params import BattleParams
from engine.tactics import (PREFERRED_SKILL_REQUIRED, ActiveTactic, TacticContext, TacticDef,
                            TacticManager, TacticRegistry, eval_condition)
from tests.test_engine import make_template


def doctrine(grand, sub):
    """Doctrine terrestre avec une sous-doctrine entièrement acquise."""
    from engine import effects as fx
    track = next(t for t, _ in fx.slots(grand)
                 if sub in fx.subdoctrines(t.partition("#")[0]))
    return {fx.LAND: {"grande": grand, "branches": {track: [sub, 9]}}}


@pytest.fixture(scope="module")
def registry():
    return TacticRegistry(custom_path=None)


def make_battle(atk_leader=None, def_leader=None, seed=5, n_div=2, **params):
    battle = Battle(BattleParams(**params), attacker_leader=atk_leader,
                    defender_leader=def_leader, seed=seed)
    for _ in range(n_div):
        battle.attacker.add_division(make_template().spawn())
        battle.defender.add_division(make_template().spawn())
    return battle


# ------------------------------------------------------------- registre

def test_registry_loads_official_tables(registry):
    """Tactiques de Millennium Dawn (combat_tactics.txt) : 92 retenues."""
    official = [t for t in registry.tactics.values() if not t.custom]
    assert len({t.name for t in official}) == 92
    # une tactique listant plusieurs phases existe dans chacune
    keys = {k for k in registry.tactics if k[0] == "Repli tactique"}
    assert {k[2] for k in keys} == {"main", "thunder_run", "deep_battle"}


def test_registry_all_phases_covered(registry):
    from engine.tactics import PHASE_LABELS
    phases = {t.phase for t in registry.tactics.values()}
    assert phases == set(PHASE_LABELS)
    assert len(PHASE_LABELS) == 10 and "default" in PHASE_LABELS   # reconnaissance


def test_custom_tactic_persistence(tmp_path):
    path = tmp_path / "custom.json"
    reg = TacticRegistry(custom_path=path)
    n_before = len(reg.tactics)
    custom = TacticDef(name="Ma Tactique", side="attacker", phase="default",
                       weight=6, attacker_damage=0.42)
    reg.add_custom(custom)
    assert path.exists()

    reg2 = TacticRegistry(custom_path=path)
    assert len(reg2.tactics) == n_before + 1
    loaded = reg2.tactics[("Ma Tactique", "attacker", "default")]
    assert loaded.custom and loaded.attacker_damage == 0.42

    assert reg2.remove_custom(("Ma Tactique", "attacker", "default"))
    assert len(TacticRegistry(custom_path=path).tactics) == n_before


# --------------------------------------------------------- déclencheurs

def test_trigger_skill_and_traits():
    battle = make_battle(atk_leader=Leader("A", level=4),
                         def_leader=Leader("D"))
    ctx = TacticContext(battle.attacker, battle)
    assert eval_condition({"skill_gt": 3}, ctx)
    assert not eval_condition({"skill_gt": 4}, ctx)
    assert eval_condition({"skill_advantage_gt": 3}, ctx)
    assert not eval_condition({"trait": "Trickster"}, ctx)
    battle.attacker.leader.traits.append("Trickster")
    assert eval_condition({"trait": "Trickster"}, ctx)


def test_trigger_river_terrain_flags():
    battle = make_battle(small_river=True, terrain_id="urban")
    ctx = TacticContext(battle.attacker, battle)
    assert eval_condition({"river": True}, ctx)
    assert eval_condition({"terrain": "urban"}, ctx)
    # un drapeau absent des paramètres du camp est toujours faux
    assert not eval_condition({"flag": "is_japan"}, ctx)
    assert eval_condition({"not": {"flag": "is_japan"}}, ctx)


def test_trigger_hardness():
    battle = Battle(BattleParams(), seed=1)
    tank = make_template(hardness=0.8)
    battle.attacker.add_division(tank.spawn())
    battle.defender.add_division(make_template().spawn())
    ctx = TacticContext(battle.attacker, battle)
    assert eval_condition({"hardness_gt": 0.5}, ctx)
    assert not eval_condition({"hardness_gt": 0.9}, ctx)


def test_unknown_condition_disables_tactic():
    battle = make_battle()
    ctx = TacticContext(battle.attacker, battle)
    assert not eval_condition({"condition_inconnue": 1}, ctx)


# ------------------------------------------------------------ initiative

def test_initiative_deterministic_defender_wins_ties(registry):
    manager = TacticManager(registry)
    battle = make_battle()   # compétences égales (0/0)
    from engine.logs import RoundLog
    log = RoundLog(round=1)
    battle.round = 1
    manager.reselect(battle, log)
    assert any("Initiative : Défenseur" in e for e in log.events)


def test_initiative_recon_bonus(registry):
    manager = TacticManager(registry)
    battle = make_battle(atk_leader=Leader("A", attack_level=2),
                         def_leader=Leader("D", attack_level=3))
    # Sans recon, le défenseur gagne (3 > 2). Avec recon, l'attaquant
    # obtient RECON_SKILL_IMPACT (MD : +2,5) → 4,5 > 3.
    recon_div = make_template()
    recon_div.recon = 2.0
    battle.attacker.add_division(recon_div.spawn())
    from engine.logs import RoundLog
    log = RoundLog(round=1)
    battle.round = 1
    manager.reselect(battle, log)
    assert any("Initiative : Attaquant" in e for e in log.events)


def test_manual_override(registry):
    manager = TacticManager(registry)
    battle = make_battle()
    battle.battle_phase = "main"
    battle.attacker.manual_tactic = "Attaque de front"
    from engine.logs import RoundLog
    log = RoundLog(round=1)
    battle.round = 1
    manager.reselect(battle, log)
    tactic = battle.active_tactics["attacker"]
    assert tactic.name == "Attaque de front" and tactic.forced


def test_counter_cancels_effects(registry):
    manager = TacticManager(registry)
    battle = make_battle()
    battle.battle_phase = "main"
    battle.attacker.manual_tactic = "Attaque (engagement)"          # contrée par…
    battle.defender.manual_tactic = "Contre-attaque (engagement)"   # …la contre-attaque
    from engine.logs import RoundLog
    log = RoundLog(round=1)
    battle.round = 1
    manager.reselect(battle, log)
    atk = battle.active_tactics["attacker"]
    deff = battle.active_tactics["defender"]
    assert atk.countered and not deff.countered
    assert atk.damage_factor_for("attacker") == 1.0


def test_tactic_damage_factors():
    tactic = ActiveTactic(TacticDef(name="X", side="attacker",
                                    attacker_damage=0.25, defender_damage=-0.15))
    assert tactic.damage_factor_for("attacker") == pytest.approx(1.25)
    assert tactic.damage_factor_for("defender") == pytest.approx(0.85)


def test_phase_change_via_forced_tactic(registry):
    manager = TacticManager(registry)
    battle = make_battle(small_river=True,
                         atk_leader=Leader("A", attack_level=5, defense_level=0))
    battle.battle_phase = "main"
    battle.attacker.manual_tactic = "Prise du pont"
    from engine.logs import RoundLog
    log = RoundLog(round=1)
    battle.round = 1
    manager.reselect(battle, log)
    assert battle.battle_phase == "seize_bridge"
    # À la re-sélection suivante, les tactiques viennent de la phase en cours
    battle.attacker.manual_tactic = None
    log2 = RoundLog(round=13)
    battle.round = 13
    manager.reselect(battle, log2)
    assert battle.active_tactics["attacker"].tactic.phase == "seize_bridge"


def test_reselection_every_24_rounds():
    """TACTIC_SWAP_FREQUENCEY de Millennium Dawn : 24 h."""
    battle = make_battle(n_div=4)
    battle.run_rounds(25)
    reselect_rounds = [log.round for log in battle.logs
                       if any("Tactique Attaquant" in e for e in log.events)]
    assert reselect_rounds == [1, 25]


def test_battle_runs_with_tactics_end_to_end():
    battle = make_battle(seed=99)
    battle.run_rounds(24)
    assert battle.active_tactics["attacker"] is not None
    assert battle.active_tactics["defender"] is not None
    assert battle.round == 24 or battle.is_over


def test_preferred_tactic_weight(registry):
    from engine.rules import RULES
    battle = make_battle(atk_leader=Leader(
        "A", level=PREFERRED_SKILL_REQUIRED, preferred_tactic="Attaque de reconnaissance"))
    ctx = TacticContext(battle.attacker, battle)
    tactic = registry.tactics[("Attaque de reconnaissance", "attacker", "default")]
    base = TacticManager._weight(tactic, ctx, battle.defender)   # camp sans préférence
    boosted = TacticManager._weight(tactic, ctx, battle.attacker)
    assert boosted == pytest.approx(base * (1 + RULES.preferred_tactic_weight))
    battle.attacker.leader.level -= 1            # préférence réservée au niveau 5
    assert TacticManager._weight(tactic, ctx, battle.attacker) == base


def test_weight_rules_add(registry):
    """« modifier = { add = 2  has_trait = aggressive_assaulter } »."""
    tactic = registry.tactics[("Reconnaissance agressive", "attacker", "default")]
    battle = make_battle(atk_leader=Leader("A", traits=["Attaquant agressif"]))
    ctx = TacticContext(battle.attacker, battle)
    assert TacticManager._weight(tactic, ctx, battle.attacker) == pytest.approx(4 + 2)
    other = TacticContext(battle.defender, battle)            # général sans ce trait
    assert TacticManager._weight(tactic, other, battle.defender) == pytest.approx(4)


def test_doctrine_unlocks_tactics(registry):
    """Tactiques « active = no » : seulement avec la doctrine qui les débloque."""
    battle = make_battle()
    ctx = TacticContext(battle.attacker, battle)
    tactic = registry.tactics[("Percée offensive", "attacker", "main")]
    assert tactic.locked and not ctx.is_unlocked(tactic.name)
    battle.params.attacker.doctrines = doctrine("combined_arms", "thunder_run")
    battle.refresh_units()
    assert ctx.is_unlocked(tactic.name)
    battle.params.attacker.doctrines = {}
    battle.refresh_units()
    assert not ctx.is_unlocked(tactic.name)
    battle.params.attacker.unlocked_tactics = [tactic.name]     # coché par le joueur
    assert ctx.is_unlocked(tactic.name)


def test_old_vanilla_flags_ignored_in_saves():
    """Les options vanilla retirées (is_japan…) n'existent plus, mais une
    ancienne sauvegarde qui les contient se charge sans erreur."""
    from engine.params import SideParams
    old = {"coordination": 0.1, "is_japan": True, "masterful_blitz": True,
           "has_flame_tanks": True, "has_engineers": True}
    side = SideParams.from_dict(old)
    assert side.coordination == 0.1
    for gone in ("is_japan", "masterful_blitz", "has_flame_tanks", "has_engineers"):
        assert not hasattr(side, gone)
        assert gone not in side.to_dict()
    params = BattleParams.from_dict({"attacker": old, "defender": old})
    assert params.attacker.coordination == 0.1


# ------------------------------------------------- bataille longue (étape 6)

def test_long_battle_goes_through_several_phases():
    """Armor division (thunder_run) contre L inf brigade (static_defense), graine
    fixe : en 200 tours au plus la bataille traverse au moins 3 phases de tactiques."""
    from persistence.divisions import DivisionStore
    store = DivisionStore()
    armor, light = store.get("Armor division"), store.get("L inf brigade")
    assert armor is not None and light is not None
    params = BattleParams(terrain_id="forest")
    params.attacker.doctrines = doctrine("shock_and_awe", "dedicated_thunder_run")
    params.defender.doctrines = doctrine("shock_and_awe", "dedicated_static_defense")
    battle = Battle(params, seed=12345)
    for _ in range(4):
        battle.attacker.add_division(armor.spawn())
    for _ in range(16):
        battle.defender.add_division(light.spawn())
    logs = battle.run_rounds(200)
    assert len(logs) > 150
    phases = []
    for log in logs:
        if not phases or phases[-1] != log.phase:
            phases.append(log.phase)
    assert len(set(phases)) >= 3, phases
    assert {"default", "main"} <= set(phases)


# ------------------------------------------------------------ capacités

def test_leader_ability_activation_and_expiry():
    battle = make_battle()
    battle.run_round()
    ability = LeaderAbility(name="Assaut renforcé", attack_bonus=20.0,
                            duration_rounds=2, uses_per_battle=1)
    events = []
    assert battle.attacker.activate_ability(ability, events)
    assert not battle.attacker.activate_ability(ability, events)   # plus d'usage
    from engine import modifiers
    div = battle.attacker.frontline[0]
    entries = dict(modifiers.attack_entries(div, battle.attacker, battle))
    assert entries["Capacité : Assaut renforcé"] == 20.0
    battle.run_rounds(2)
    assert not battle.attacker.active_abilities   # expirée


def test_ability_org_restore():
    battle = make_battle()
    battle.run_rounds(6)
    div = battle.attacker.frontline[0]
    div.current_org = 10.0
    ability = LeaderAbility(name="Dernier carré", org_restore=15.0)
    battle.attacker.activate_ability(ability, [])
    assert div.current_org == 25.0
