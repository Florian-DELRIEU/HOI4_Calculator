"""Combat naval : formules des defines et du wiki, puis batailles entières."""
import pytest

from engine import naval as nv
from engine.aircombat import PlaneModel
from engine.designer import generic_ships
from engine.effects import DoctrineChoice

SHIPS = {k: nv.ShipModel.from_design(d) for k, d in generic_ships().items()}


def group(name, count=1, **kw):
    model = nv.ShipModel.convoy() if name == "convoy" else SHIPS[name]
    return nv.ShipGroup(model, count, **kw)


def battle(a, b, **kw):
    a, b = (f if isinstance(f, nv.Fleet) else nv.Fleet(f) for f in (a, b))
    fight = nv.NavalBattle(a, b, seed=kw.pop("seed", 1), **kw)
    fight.update_positions()
    return fight


# --- toucher -----------------------------------------------------------

def test_hit_chance_uses_the_squared_profile_ratio():
    assert nv.hit_chance(70, "heavy", 0) == pytest.approx(0.1)
    assert nv.hit_chance(35, "heavy", 0) == pytest.approx(0.025)
    assert nv.hit_chance(500, "torpedo", 0.4) == pytest.approx(0.14)
    assert nv.hit_chance(100, "depth", 0) == pytest.approx(0.11)
    assert nv.hit_chance(1, "torpedo", 0) == nv.MIN_HIT


def test_low_organisation_and_crew_reduce_accuracy():
    assert nv.hit_chance(70, "heavy", 0, org=0) == pytest.approx(0.05)
    assert nv.hit_chance(70, "heavy", 0, crew=0) == pytest.approx(0.075)


def test_ship_profile():
    fight = battle([group("battleship_2")], [group("convoy")])
    ship, convoy = fight.sides[0].ships[0], fight.sides[1].ships[0]
    speed, seen = ship.stats["naval_speed"], ship.stats["surface_visibility"]
    assert ship.profile(fight) == pytest.approx(100 * seen / (0.5 * speed + 20))
    assert convoy.profile(fight) == 85


def test_night_and_full_screening_change_the_hit_chance():
    fleet = [group("battleship_2"), group("destroyer_2", 6)]
    day = battle(fleet, fleet)
    night = battle(fleet, fleet, conditions=nv.Conditions(start_hour=22))
    ship = day.sides[0].ships[0]
    control = ship.stats["naval_heavy_gun_hit_chance_factor"]
    assert day.hit_modifiers(ship, "heavy") == pytest.approx(control + 0.4)
    assert night.hit_modifiers(night.sides[0].ships[0], "heavy") == pytest.approx(control + 0.15)


# --- dégâts ------------------------------------------------------------

@pytest.mark.parametrize("ratio, damage, critical", [
    (2.5, 1, 2), (1, 1, 1), (0.8, .7, .75), (0.5, .4, .5), (0.2, .3, .1), (0.05, .1, 0)])
def test_piercing_thresholds(ratio, damage, critical):
    assert nv.piercing(ratio * 40, 40) == (damage, critical)


def test_unarmoured_target_takes_everything():
    assert nv.piercing(0, 0) == (1, 2)


def test_wiki_example_of_organisation_damage():
    """100 PV / 50 org. et quatre coups de 50 : 30/0, 30/15, 30/30, 30/45."""
    fight = battle([group("destroyer_2")], [group("destroyer_2")])
    target = fight.sides[1].ships[0]
    target.max_strength = target.strength = 100
    target.max_org = target.org = 50
    lost = []
    for _ in range(4):
        org = target.org
        fight.apply([[target, 50 * nv.TO_STRENGTH, 50, 0, None, "light", None]], fight.sides[0])
        lost.append(round(org - target.org, 6))
    assert lost == [0, 15, 30, 5]        # il ne restait que 5 points d'organisation
    assert target.sunk


def test_admiral_skill_and_experience():
    fight = battle(nv.Fleet([group("destroyer_2", experience=4)], attack=4, defence=2),
                   [group("destroyer_2", experience=0)])
    good, bad = (s.ships[0] for s in fight.sides)
    assert fight.damage_factor(good, "light") == pytest.approx(1 + 0.2 + 0.3)
    assert fight.defence_factor(good) == pytest.approx(1 - 0.1 - 0.2)
    assert fight.defence_factor(bad) == pytest.approx(1 - 0.05 + 0.1)


def test_critical_part_lowers_statistics():
    fight = battle([group("battleship_2")], [group("battleship_2")])
    ship = fight.sides[0].ships[0]
    before = ship.stat("hg_attack")
    ship.damaged_parts["destroyed_ammo_storage"] = 1
    assert ship.stat("hg_attack") == pytest.approx(before * 0.3)


# --- positionnement et escorte -----------------------------------------

def test_screening_needs_three_screens_per_capital():
    fight = battle([group("battleship_2", 2), group("destroyer_2", 3)], [group("battleship_2", 5)])
    assert fight.sides[0].screening == pytest.approx(0.5)
    assert nv.screening(1.0, 0.0) == pytest.approx(0.5)
    assert nv.screening(3.0, 0.5) == 1.0


def test_convoys_and_carriers_need_their_own_escort():
    fight = battle([group("carrier_2", 1), group("convoy", 4), group("heavy_cruiser_2", 1),
                    group("destroyer_2", 8)], [group("destroyer_2", 14)])
    side = fight.sides[0]
    assert side.screening == pytest.approx(min(8 / (3 * 2 + 0.5 * 4), 1))
    assert side.carrier_screening == pytest.approx(1 / (1 + 0.25 * 4))


def test_larger_fleet_loses_positioning():
    fight = battle([group("destroyer_2", 9)], [group("destroyer_2", 3)])
    assert fight.sides[0].positioning == pytest.approx(1 - 0.25 * 2)
    assert fight.sides[1].positioning == 1
    small = battle([group("destroyer_2", 3)], [group("destroyer_2", 1)])
    assert small.sides[0].positioning == 1          # moins de 4 navires : aucun malus


def test_admiral_maneuver_offsets_penalties():
    """+2,5 % de positionnement et +1 % de vitesse de fuite par point."""
    fjords = nv.Conditions(terrain="water_fjords")
    fight = battle(nv.Fleet([group("destroyer_2", 3)], maneuver=4), [group("destroyer_2", 3)],
                   conditions=fjords)
    assert fight.sides[0].positioning == pytest.approx(1 - 0.15 + 4 * 0.025)
    assert fight.sides[1].positioning == pytest.approx(1 - 0.15)
    assert fight.sides[0].effects.mod("naval_retreat_speed") == pytest.approx(0.04)


def test_better_radar_only_offsets_penalties():
    fight = battle([group("destroyer_4", 4)], [group("destroyer_1", 4)],
                   conditions=nv.Conditions(terrain="water_fjords"))
    assert fight.sides[0].positioning == pytest.approx(min(1 - 0.15 + 0.2, 1))
    assert fight.sides[1].positioning == pytest.approx(1 - 0.15)


# --- cibles ------------------------------------------------------------

def test_guns_reach_only_the_first_groups():
    fight = battle([group("battleship_2")],
                   [group("destroyer_2"), group("battleship_2"), group("carrier_2")])
    heavy, light = fight.gun_targets(fight.sides[0].ships[0])
    assert {s.kind for s in heavy} == {"destroyer", "battleship"}
    assert {s.kind for s in light} == {"destroyer"}


def test_torpedoes_are_stopped_by_full_screening():
    fight = battle([group("submarine_2")], [group("battleship_2"), group("destroyer_2", 8)])
    sub = fight.sides[0].ships[0]
    assert fight.sides[1].screening == pytest.approx(1)
    for _ in range(50):
        assert {t.kind for t in fight.torpedo_targets(sub)} == {"destroyer"}
    sub.side.fleet.sub_risk = nv.MEDIUM_RISK
    assert fight.torpedo_targets(sub) == []


def test_low_risk_submarines_hunt_convoys_only():
    fight = battle(nv.Fleet([group("submarine_2")], sub_risk=nv.LOW_RISK),
                   [group("battleship_2"), group("convoy", 40)])
    seen = [t.kind for _ in range(50) for t in fight.torpedo_targets(fight.sides[0].ships[0])]
    assert set(seen) == {"convoy"}


def test_only_revealed_submarines_can_be_attacked():
    fight = battle([group("submarine_2")], [group("submarine_2")])
    assert fight.revealed_subs(fight.sides[0]) == []
    assert len(fight.revealed_subs(fight.sides[1])) == 1      # camp repéré : visible 12 h
    fight.hour = 12
    assert fight.revealed_subs(fight.sides[1]) == []


def test_reveal_formula_of_1_20():
    assert nv.reveal_chance(10, 25) == pytest.approx(0.65 / 75)
    assert nv.reveal_chance(10, 25, firing=True) == pytest.approx(0.65 * 1.1 / 75)
    assert nv.reveal_chance(10, 25, positioning=0) == pytest.approx(0.65 / 50)


def test_activation_order():
    fight = battle([group("carrier_2"), group("battleship_2"), group("destroyer_2"),
                    group("submarine_2")], [group("destroyer_2")])
    expected = {0: {"carrier"}, 6: {"carrier", "battleship", "submarine"},
                8: {"carrier", "battleship", "submarine", "destroyer"}}
    for hour, kinds in expected.items():
        fight.hour = hour
        assert {s.kind for s in fight.sides[0].ships if fight.active(s)} == kinds


# --- aviation ----------------------------------------------------------

def test_anti_air_formulas():
    assert nv.aa_reduction(10, 100) == pytest.approx(0.18 * 35 ** 0.225)
    assert nv.aa_reduction(1e6, 1e6) == 0.75
    assert nv.aa_chance(20) == pytest.approx(0.2 * 0.5)
    assert nv.aa_chance(90) == pytest.approx(0.2 * 0.01)


def test_deck_overcapacity():
    assert nv.deck_efficiency(100, 100) == 1
    assert nv.deck_efficiency(110, 100) == pytest.approx(0.8)
    assert nv.deck_efficiency(110, 100, relief=-0.5) == pytest.approx(0.9)
    assert nv.deck_efficiency(10, 0) == 0


def test_submarine_hangar_holds_three_planes():
    assert nv.PLANES_PER_SUB_SIZE == 3


def test_carriers_do_not_launch_at_night():
    wing = nv.DeckWing(PlaneModel.generic("cv_nav_bomber_equipment_1"), 50)
    fleet = [group("carrier_2", wings=[wing])]
    day = battle(fleet, [group("destroyer_2")])
    night = battle(fleet, [group("destroyer_2")], conditions=nv.Conditions(start_hour=23))
    assert day.sortie_efficiency(day.sides[0].ships[0]) == pytest.approx(0.5)
    assert night.sortie_efficiency(night.sides[0].ships[0]) == 0


def test_planes_go_down_with_their_carrier():
    wing = nv.DeckWing(PlaneModel.generic("cv_nav_bomber_equipment_1"), 50)
    fight = battle([group("carrier_2", wings=[wing])], [group("destroyer_2")])
    ship = fight.sides[0].ships[0]
    fight.apply([[ship, 1e6, 0, 0, None, "avions", None]], fight.sides[1])
    assert ship.sunk and ship.wings[0].lost == 50 and wing.lost == 0


def test_kamikazes_do_not_come_back():
    wing = nv.DeckWing(PlaneModel.generic("nav_bomber_equipment_1"), 20, kamikaze=True)
    fight = battle(nv.Fleet(external=[wing]), [group("destroyer_2", 5)],
                   conditions=nv.Conditions(start_hour=12))
    fight.air_phase()
    assert fight.sides[0].external[0].count == 0
    assert fight.sides[0].damage["avions"] > 0


def test_external_planes_are_limited_by_enemy_strength():
    wing = nv.DeckWing(PlaneModel.generic("nav_bomber_equipment_1"), 1000)
    fight = battle(nv.Fleet(external=[wing]), [group("battleship_2", 2)])
    flights = fight._launch(fight.sides[0], False, True)
    strength = 2 * fight.sides[1].ships[0].max_strength
    assert sum(f.count for f, _, _ in flights) == pytest.approx(strength * 0.05, abs=1)
    fight.hour = 24
    flights = fight._launch(fight.sides[0], False, True)
    assert sum(f.count for f, _, _ in flights) == pytest.approx(strength * 0.06, abs=1)


def test_port_strike_hurts_ships_only():
    wing = nv.DeckWing(PlaneModel.generic("nav_bomber_equipment_2"), 200)
    result = nv.port_strike(nv.Fleet(external=[wing]), nv.Fleet([group("battleship_2", 3)]),
                            days=6, seed=3)
    assert len(result.reports) == 9               # une frappe toutes les 16 heures
    assert result.reports[-1].strength[1] < 1


# --- batailles ---------------------------------------------------------

def test_battle_is_reproducible():
    def fleet():
        return nv.Fleet([group("battleship_2"), group("destroyer_2", 4)], retreat=0.6)
    runs = [nv.NavalBattle(fleet(), fleet(), seed=5).run() for _ in range(2)]
    assert [r.strength for r in runs[0].reports] == [r.strength for r in runs[1].reports]


def test_stronger_fleet_wins():
    strong = nv.Fleet([group("battleship_4", 4), group("destroyer_4", 12)])
    weak = nv.Fleet([group("battleship_1", 1), group("destroyer_1", 3)])
    result = nv.NavalBattle(strong, weak, nv.Conditions(max_days=30), seed=2).run()
    assert result.winner == 0 and result.cost_lost(1) > result.cost_lost(0)


def test_no_retreat_before_the_minimum_duration():
    fleet = nv.Fleet([group("destroyer_2", 3)], withdraw_at=1)
    fight = nv.NavalBattle(fleet, nv.Fleet([group("destroyer_2", 3)]), seed=1)
    for _ in range(nv.MIN_DURATION):
        fight.step()
    assert not any(s.escaping for s in fight.sides[0].ships)


def test_doctrine_reaches_ships():
    choice = DoctrineChoice("new_base_strike", {"carriers": ("carrier_battlegroups", 5)})
    plain = battle([group("carrier_2")], [group("destroyer_2")]).sides[0].ships[0]
    trained = battle(nv.Fleet([group("carrier_2")], doctrine=choice),
                     [group("destroyer_2")]).sides[0].ships[0]
    assert trained.max_org == plain.max_org + 20 + 60
    assert trained.stats["anti_air_attack"] == pytest.approx(
        plain.stats["anti_air_attack"] * 1.35)


def test_sortie_efficiency_above_one_offsets_an_overcrowded_deck():
    fight = battle([group("carrier_2", wings=[nv.DeckWing(PlaneModel.generic("cv_nav_bomber_equipment_1"), 10)])],
                   [group("battleship_2")])
    ship = fight.sides[0].ships[0]
    size = ship.stats["carrier_size"] * nv.PLANES_PER_SIZE
    ship.wings[0].count = round(size * 1.25)           # pont surchargé de 25 %
    deck = nv.deck_efficiency(ship.wings[0].count, size)
    base = fight.sortie_efficiency(ship)
    fight.sides[0].effects.mods["sortie_efficiency"] = (
        fight.sides[0].effects.mods.get("sortie_efficiency", 0) + 2 - base / deck)
    assert deck < 1
    assert fight.sortie_efficiency(ship) == pytest.approx(min(2 * deck, 1))


def test_a_critical_hits_a_part_or_does_regular_damage(monkeypatch):
    fight = battle([group("battleship_2")], [group("battleship_2")])
    side, target = fight.sides[0], fight.sides[1].ships[0]
    monkeypatch.setattr(fight.rng, "chance", lambda p: True)
    part = next(iter(nv.PARTS))
    monkeypatch.setattr(fight, "_critical_part", lambda t: part)
    hit = fight._impact(side, target, 10, 10, True, 1, "torpedo", to_strength=1)
    assert hit[1] == pytest.approx(10 * nv.PARTS[part].get("str_damage_multiplier", 1))
    monkeypatch.setattr(fight, "_critical_part", lambda t: None)
    hit = fight._impact(side, target, 10, 10, True, 1, "torpedo", to_strength=1)
    assert hit[1] == pytest.approx(10 * nv.TORPEDO_CRITICAL_DAMAGE)
