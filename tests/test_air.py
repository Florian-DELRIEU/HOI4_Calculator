"""Appui au sol (avions dans la bataille terrestre)."""
from __future__ import annotations

from engine import air
from engine.params import BattleParams, SideParams
from engine.rng import CombatRNG
from engine.settings import SETTINGS
from tests.test_tactics import make_battle


def test_max_planes_and_bonus_scale_with_enemy_width_and_terrain():
    battle = make_battle()
    battle.run_round()                              # déploie les divisions
    camp, enemy = battle.attacker, battle.defender
    for division in enemy.frontline:
        division.stats.width = 20 / len(enemy.frontline)
    battle.params.terrain_id = "forest"           # aviation ennemie −10 %
    limit = air.max_planes(battle, camp)
    # 2 avions par point de largeur dans Millennium Dawn
    assert limit == int(2 * 20 * (1 - battle.params.terrain.enemy_air_mitigation))
    battle.params.attacker.cas_planes = limit // 2
    assert air.support_bonus(battle, camp) == 0.45 / 2
    battle.params.attacker.cas_planes = 500
    assert air.support_bonus(battle, camp) == 0.45


def test_anti_air_reduces_damage_up_to_90_percent():
    battle = make_battle()
    battle.run_round()
    for division in battle.defender.divisions:
        division.stats.air_attack = 2.0
    assert abs(air.anti_air_damage_reduction(battle.defender) - 2 * 0.02 * 4) < 1e-9
    for division in battle.defender.divisions:
        division.stats.air_attack = 100.0
    assert air.anti_air_damage_reduction(battle.defender) == 0.9


def test_cas_damage_is_on_by_default():
    assert SETTINGS.cas_damage_enabled is True


def test_anti_air_shoots_down_planes_at_the_documented_rate():
    rng = CombatRNG(1)
    n = 60000
    lost = sum(air.shot_down(1000, 8.0, rng) for _ in range(n)) / n
    # 2 % × (0,5 % × 8) / 2 × 1000
    assert abs(lost - 0.02 * 0.04 / 2 * 1000) < 0.06
    assert air.shot_down(1000, 0.0, rng) == 0


def test_cas_pass_damages_an_enemy_division():
    battle = make_battle()
    battle.run_round()                              # déploie les divisions
    battle.params.attacker.cas_planes = 60
    before = sum(d.current_hp for d in battle.defender.frontline)
    events: list[str] = []
    air.resolve_cas(battle, battle.attacker, battle.rng, events)
    assert sum(d.current_hp for d in battle.defender.frontline) < before
    assert "appui au sol" in events[0]


def test_cas_params_survive_dict_roundtrip():
    params = BattleParams(attacker=SideParams(cas_planes=40, cas_plane="cas2"))
    other = BattleParams.from_dict(params.to_dict())
    assert (other.attacker.cas_planes, other.attacker.cas_plane) == (40, "cas2")
