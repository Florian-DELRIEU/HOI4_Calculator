"""Combat aérien : chaque formule du wiki, avec les constantes du jeu."""
from __future__ import annotations

import math

import pytest

from engine import aircombat as ac
from engine.rng import CombatRNG


def wing(count=100, mission=ac.SUPERIORITY, carrier=False, level=1, **stats) -> ac.Wing:
    base = {"air_attack": 20, "air_defence": 10, "air_agility": 50, "maximum_speed": 500,
            "air_superiority": 1, **stats}
    role = "fighter" if mission in ac.FIGHTER_MISSIONS else "cas"
    base["archetype"] = "MR_Fighter_Equipment"
    return ac.Wing(ac.PlaneModel("Test", role, carrier, base), count, mission, level)


def test_equal_planes_damage():
    # 100 × 20 × 0,3 = 600 ; × 0,01 × 1,1 / 10 = 0,66 avion
    assert ac.planes_destroyed(100, wing(), wing()) == pytest.approx(0.66)


def test_agility_and_speed_change_damage():
    agile = wing(air_agility=100)
    assert ac.planes_destroyed(100, wing(), agile) == pytest.approx((600 - 420) * 0.0011)
    fast = wing(maximum_speed=600)
    # +45 % × 0,2 et +2,5 % par tranche de 100 km/h
    assert ac.planes_destroyed(100, fast, wing()) == pytest.approx((600 + 54 + 90) * 0.0011)


def test_carrier_combat_and_minimum():
    a, b = wing(carrier=True), wing(carrier=True)
    assert ac.planes_destroyed(100, a, b) == pytest.approx(3.6)
    assert ac.planes_destroyed(0.01, wing(air_attack=1), wing(air_defence=90)) == 0.001


def test_no_defence_means_everything_is_shot_down():
    assert ac.planes_destroyed(1, wing(), wing(count=30, air_defence=0)) == 30


def test_detection_sources_add_up_then_night_and_weather():
    side = ac.AirSide([wing(20)], radar=0.5, occupation=1.0)
    assert ac.detection(side) == pytest.approx(0.05 + 0.425 + 0.195)
    assert ac.detection(side, night=True) == pytest.approx(0.67 * 0.9)
    assert ac.detection(side, weather="weather_rain_light") == pytest.approx(
        0.67 * (1 + ac.weather_modifier("weather_rain_light", "air_detection")))
    bombers = ac.AirSide([wing(20, ac.CAS)], occupation=0.0)
    assert ac.detection(bombers) == pytest.approx(0.0975)   # moitié pour les non-chasseurs


def test_disruption_escort_and_share():
    fighter, bomber = wing(maximum_speed=400), wing(mission=ac.CAS, maximum_speed=400)
    value = ac.disruption(10, fighter, bomber, 0.5)
    assert value == pytest.approx(10 * 1.1 * 1.5 * 6)
    assert ac.escort_cover(10, fighter, 0.5) == pytest.approx(
        2 * 10 * 1.1 * (1 + 50 / 999) * (1 + 20 / 999) * 1.5)
    resistance = 10 * 100 * (1 + 0.5 * 10 / 999) * (1 + 0.5 * 20 / 999) * 1.1
    assert ac.disrupted_share(value, bomber) == pytest.approx(math.sqrt(value / resistance))


def test_only_three_planes_attack_each_visible_enemy():
    side = ac.AirSide([wing(1000)])
    enemy = ac.AirSide([wing(100)])
    phase = ac._attack(side, enemy, 0.5, 1.0, False)
    assert sum(phase.engaged.values()) == pytest.approx(150)


def test_cas_is_twice_as_visible_and_escorts_fully():
    side = ac.AirSide([wing(3000)])
    fighters, cas = wing(100), wing(100, ac.CAS)
    phase = ac._attack(side, ac.AirSide([fighters, cas]), 0.25, 1.0, False)
    # 100 chasseurs visibles + 50 avions d'appui → 450 attaquants, 2/3 sur les chasseurs
    assert sum(phase.engaged.values()) == pytest.approx(450)
    assert phase.damage[id(fighters)] == pytest.approx(2 * phase.damage[id(cas)], rel=1e-6)


def test_interceptors_stay_grounded_without_bombers():
    a, b = ac.AirSide([wing(500, ac.INTERCEPTION)]), ac.AirSide([wing(500)])
    assert ac._attack(a, b, 1.0, 1.0, False).engaged == {}
    assert ac._attack(b, a, 1.0, 1.0, False).engaged == {}
    b.wings.append(wing(100, ac.CAS))
    assert ac._attack(a, b, 1.0, 1.0, False).engaged


def test_state_anti_air_average():
    """4 % de chance au niveau 5, moitié du maximum en moyenne."""
    rng, lost, n = CombatRNG(1), 0, 20000
    for _ in range(n):
        lost += ac.state_anti_air(wing(10000, ac.STRATEGIC), ac.AirSide(state_aa=5), rng)
    assert lost / n == pytest.approx(0.04 * 0.01 * 10000 / 10 / 2, rel=0.1)
    assert ac.state_anti_air(wing(1000, ac.STRATEGIC), ac.AirSide(), rng) == 0


def test_experience_bounds():
    assert wing(level=ac.AIR_LEVELS - 1).get("air_attack") == pytest.approx(24)
    assert wing(level=0).get("air_agility") == pytest.approx(42.5)
    assert wing(level=1).get("air_attack") == 20


def test_simulation_is_reproducible_and_three_combats_a_day():
    def run():
        a = ac.AirSide([wing(500), wing(200, ac.CAS)])
        b = ac.AirSide([wing(400, air_attack=30)])
        return ac.simulate(a, b, 2, seed=3), a.total(), b.total()
    first, second = run(), run()
    assert len(first[0]) == 6 and [r.night for r in first[0]] == [False, False, True] * 2
    assert first == second
    assert first[1] < 700 and first[2] < 400


def test_bombers_lose_effectiveness_when_disrupted():
    a = ac.AirSide([wing(100, ac.CAS)])
    result = ac.combat(a, ac.AirSide([wing(1000)]), CombatRNG(1))
    assert result.effective[0][ac.CAS] < 60


def test_mission_type_efficiency_improves_the_plane():
    from engine.effects import Effects
    def flown(**mods):
        side = ac.AirSide([wing()], effects=Effects().add({"mods": mods}))
        return side.wings[0]
    better = flown(air_superiority_efficiency=0.1)
    for stat in ("air_attack", "air_agility", "air_defence"):
        assert better.get(stat) == pytest.approx(1.1 * flown().get(stat))
    assert better.mission_efficiency() == 1
    # un bonus d'une autre mission ou d'escorte ne change rien
    other = flown(air_cas_efficiency=0.1, air_escort_efficiency=0.5)
    assert other.stats == flown().stats
    assert flown(air_mission_efficiency=0.05).mission_efficiency() == pytest.approx(1.05)


def test_mission_type_efficiency_improves_the_plane():
    from engine.effects import Effects
    def flown(**mods):
        side = ac.AirSide([wing()], effects=Effects().add({"mods": mods}))
        return side.wings[0]
    better = flown(air_superiority_efficiency=0.1)
    for stat in ("air_attack", "air_agility", "air_defence"):
        assert better.get(stat) == pytest.approx(1.1 * flown().get(stat))
    assert better.mission_efficiency() == 1
    # un bonus d'une autre mission ou d'escorte ne change rien
    other = flown(air_cas_efficiency=0.1, air_escort_efficiency=0.5)
    assert other.stats == flown().stats
    assert flown(air_mission_efficiency=0.05).mission_efficiency() == pytest.approx(1.05)
