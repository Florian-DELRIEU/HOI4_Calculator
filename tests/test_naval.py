"""Combat naval : formules des defines et du wiki, puis batailles entières."""
import pytest

from engine import naval as nv
from engine.aircombat import PlaneModel
from engine.designer import NAVIRES, ready_models
from engine.effects import DoctrineChoice

SHIPS = {short: nv.ShipModel.from_design(ready_models(NAVIRES)[f"{name}]"]) for short, name in {
    "carrier": "Charles de Gaulle Class [FRA", "cruiser": "Slava Class [SOV",
    "frigate": "La Fayette Class [FRA", "sub": "Type 093 Class [CHI",
    "battleship": "Iowa Class [USA", "old": "Krivak I Class [SOV",
    "modern": "MEKO Anzac Class [GER"}.items()}
STRIKER = "CV_MR_Fighter3"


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
    # profils MD : missiles 150, torpilles 145, canons 200, grenades 24
    assert nv.hit_chance(150, "heavy", 0) == pytest.approx(0.1)
    assert nv.hit_chance(120, "heavy", 0) == pytest.approx(0.064)
    assert nv.hit_chance(500, "torpedo", 0.4) == pytest.approx(0.14)
    assert nv.hit_chance(100, "depth", 0) == pytest.approx(0.15)
    assert nv.hit_chance(1, "torpedo", 0) == nv.MIN_HIT


def test_low_organisation_and_crew_reduce_accuracy():
    assert nv.hit_chance(150, "heavy", 4, org=0) == pytest.approx(0.5 * 0.2)
    assert nv.hit_chance(150, "heavy", 0, crew=0) == pytest.approx(0.075)


def test_ship_profile():
    fight = battle([group("cruiser")], [group("convoy")])
    ship, convoy = fight.sides[0].ships[0], fight.sides[1].ships[0]
    speed, seen = ship.stats["naval_speed"], ship.stats["surface_visibility"]
    assert ship.profile(fight) == pytest.approx(100 * seen / (0.5 * speed + 20))
    assert convoy.profile(fight) == 85


def test_night_and_full_screening_change_the_hit_chance():
    fleet = [group("cruiser"), group("frigate", 6)]
    day = battle(fleet, fleet)
    night = battle(fleet, fleet, conditions=nv.Conditions(start_hour=22))
    ship = day.sides[0].ships[0]
    assert day.sides[0].screening == 1
    # escorte complète +20 %, nuit −25 %
    assert day.hit_modifiers(ship, "heavy") == pytest.approx(0.2)
    assert day.hit_modifiers(ship, "torpedo") == pytest.approx(0.4)
    assert night.hit_modifiers(night.sides[0].ships[0], "heavy") == pytest.approx(
        0.2 + nv.WEATHER["night"]["naval_hit_chance"])


# --- dégâts ------------------------------------------------------------

@pytest.mark.parametrize("ratio, damage, critical", [
    (2.5, 1, 2), (1, 1, 1), (0.8, .7, .75), (0.5, .4, .5), (0.2, .3, .1), (0.05, .1, 0)])
def test_piercing_thresholds(ratio, damage, critical):
    assert nv.piercing(ratio * 40, 40) == (damage, critical)


def test_unarmoured_target_takes_everything():
    assert nv.piercing(0, 0) == (1, 2)


def test_wiki_example_of_organisation_damage():
    """100 PV / 50 org. et quatre coups de 50 : 30/0, 30/15, 30/30, 30/45."""
    fight = battle([group("frigate")], [group("frigate")])
    target = fight.sides[1].ships[0]
    target.max_strength = target.strength = 100
    target.max_org = target.org = 50
    lost = []
    for _ in range(4):
        org = target.org
        fight.apply([[target, 30, 50, 0, None, "light", None]], fight.sides[0])
        lost.append(round(org - target.org, 6))
    assert lost == [0, 15, 30, 5]        # il ne restait que 5 points d'organisation
    assert target.sunk


def test_admiral_skill_and_experience():
    fight = battle(nv.Fleet([group("frigate", experience=4)], attack=4, defence=2),
                   [group("frigate", experience=0)])
    good, bad = (s.ships[0] for s in fight.sides)
    assert fight.damage_factor(good, "light") == pytest.approx(
        (1 + 4 * 0.03 + 0.3 * 3 / 8) * (1 - 0.8 * 0.3))      # positionnement de base : 70 %
    assert fight.defence_factor(good) == pytest.approx(1 - 2 * 0.03 - 0.2 * 3 / 8)
    assert fight.defence_factor(bad) == pytest.approx(1 - 0.03 + 0.1)


def test_admiral_maneuver_and_coordination():
    fight = battle(nv.Fleet([group("frigate", 3)], maneuver=5, coordination=4),
                   [group("frigate", 3)])
    assert fight.sides[0].positioning == pytest.approx(0.7 + 5 * 0.02)
    ship, other = (s.ships[0] for s in fight.sides)
    assert (fight.hit_modifiers(ship, "heavy") - fight.hit_modifiers(other, "heavy")
            == pytest.approx(4 * 0.05))


def test_critical_part_lowers_statistics():
    fight = battle([group("cruiser")], [group("cruiser")])
    ship = fight.sides[0].ships[0]
    before = ship.stat("hg_attack")
    ship.damaged_parts["destroyed_ammo_storage"] = 1
    assert ship.stat("hg_attack") == pytest.approx(before * 0.3)


# --- positionnement et escorte -----------------------------------------

def test_screening_needs_screens_for_each_capital():
    fight = battle([group("cruiser", 2), group("frigate", 3)], [group("cruiser", 5)])
    # 1,5 escorteur par navire capital, −15 % à 70 % de positionnement
    assert fight.sides[0].screening == pytest.approx(3 / (1.5 * 2) * 0.85)
    assert nv.screening(1.0, 0.0) == pytest.approx(0.5)
    assert nv.screening(3.0, 0.5) == 1.0


def test_convoys_and_carriers_need_their_own_escort():
    fight = battle([group("carrier", 1), group("convoy", 4), group("cruiser", 1),
                    group("frigate", 8)], [group("frigate", 14)])
    side = fight.sides[0]
    assert side.screening == pytest.approx(min(8 / (1.5 * 2 + 0.25 * 4), 1))
    assert side.carrier_screening == pytest.approx(
        1 / (1.5 + 0.1 * 4) * (1 - 0.5 * (1 - side.positioning)))


def test_larger_fleet_loses_positioning():
    fight = battle([group("frigate", 9)], [group("frigate", 3)])
    assert fight.sides[0].positioning == pytest.approx(0.7 - 0.25 * 2)
    assert fight.sides[1].positioning == pytest.approx(0.7)
    small = battle([group("frigate", 3)], [group("frigate", 1)])
    assert small.sides[0].positioning == pytest.approx(0.7)          # moins de 4 navires : aucun malus


def test_better_radar_improves_positioning():
    fight = battle([group("modern", 4)], [group("old", 4)],
                   conditions=nv.Conditions(terrain="water_fjords"))
    assert fight.sides[0].positioning == pytest.approx(
        0.7 - 0.15 + min(33 * nv.DETECTION_FACTOR, nv.MAX_DETECTION_BONUS))
    assert fight.sides[1].positioning == pytest.approx(0.7 - 0.15)


# --- cibles ------------------------------------------------------------

def test_guns_reach_only_the_first_groups():
    fight = battle([group("cruiser")],
                   [group("frigate"), group("cruiser"), group("carrier")])
    heavy, light = fight.gun_targets(fight.sides[0].ships[0])
    assert {s.kind for s in heavy} == {"frigate", "cruiser"}
    assert {s.kind for s in light} == {"frigate"}


def test_torpedoes_are_stopped_by_full_screening():
    fight = battle([group("sub")], [group("cruiser"), group("frigate", 8)])
    sub = fight.sides[0].ships[0]
    assert fight.sides[1].screening == pytest.approx(1)
    for _ in range(50):
        assert {t.kind for t in fight.torpedo_targets(sub)} == {"frigate"}
    sub.side.fleet.sub_risk = nv.MEDIUM_RISK
    assert fight.torpedo_targets(sub) == []


def test_low_risk_submarines_hunt_convoys_only():
    fight = battle(nv.Fleet([group("sub")], sub_risk=nv.LOW_RISK),
                   [group("cruiser"), group("convoy", 40)])
    seen = [t.kind for _ in range(50) for t in fight.torpedo_targets(fight.sides[0].ships[0])]
    assert set(seen) == {"convoy"}


def test_only_revealed_submarines_can_be_attacked():
    fight = battle([group("sub")], [group("sub")])
    assert fight.revealed_subs(fight.sides[0]) == []
    assert len(fight.revealed_subs(fight.sides[1])) == 1      # camp repéré : visible 16 h
    fight.hour = 16
    assert fight.revealed_subs(fight.sides[1]) == []


def test_reveal_formula_of_1_20():
    assert nv.reveal_chance(10, 25) == pytest.approx(0.65 / 75)
    assert nv.reveal_chance(10, 25, firing=True) == pytest.approx(0.65 * 1.1 / 75)
    assert nv.reveal_chance(10, 25, positioning=0) == 1.0      # visibilité × 4


def test_activation_order():
    fight = battle([group("carrier"), group("cruiser"), group("frigate"),
                    group("sub")], [group("frigate")])
    expected = {0: {"carrier"}, 4: {"carrier", "cruiser", "attack_submarine"},
                6: {"carrier", "cruiser", "attack_submarine", "frigate"}}
    for hour, kinds in expected.items():
        fight.hour = hour
        assert {s.kind for s in fight.sides[0].ships if fight.active(s)} == kinds


# --- aviation ----------------------------------------------------------

def test_anti_air_formulas():
    assert nv.aa_reduction(10, 100) == pytest.approx(0.35 * 20 ** 0.2)
    assert nv.aa_reduction(1e6, 1e6) == 0.9
    assert nv.aa_chance(50) == pytest.approx(4 * 0.4)
    assert nv.aa_chance(90) == pytest.approx(4 * 0.01)


def test_deck_overcapacity():
    assert nv.deck_efficiency(100, 100) == 1
    assert nv.deck_efficiency(110, 100) == pytest.approx(0.6)
    assert nv.deck_efficiency(110, 100, relief=-0.5) == pytest.approx(0.8)
    assert nv.deck_efficiency(10, 0) == 0


def test_carriers_launch_fewer_planes_at_night():
    wing = nv.DeckWing(PlaneModel.generic(STRIKER), 48)      # 4 ponts de 12 avions
    fleet = [group("carrier", wings=[wing])]
    day = battle(fleet, [group("frigate")])
    night = battle(fleet, [group("frigate")], conditions=nv.Conditions(start_hour=23))
    assert day.sortie_efficiency(day.sides[0].ships[0]) == pytest.approx(0.5)
    assert night.sortie_efficiency(night.sides[0].ships[0]) == pytest.approx(0.5 * 0.75)


def test_planes_go_down_with_their_carrier():
    wing = nv.DeckWing(PlaneModel.generic(STRIKER), 50)
    fight = battle([group("carrier", wings=[wing])], [group("frigate")])
    ship = fight.sides[0].ships[0]
    fight.apply([[ship, 1e6, 0, 0, None, "avions", None]], fight.sides[1])
    assert ship.sunk and ship.wings[0].lost == 50 and wing.lost == 0


def test_kamikazes_do_not_come_back():
    wing = nv.DeckWing(PlaneModel.generic("naval_plane3"), 20, kamikaze=True)
    fight = battle(nv.Fleet(external=[wing]), [group("frigate", 5)],
                   conditions=nv.Conditions(start_hour=12))
    fight.air_phase()
    assert fight.sides[0].external[0].count == 0
    assert fight.sides[0].damage["avions"] > 0


def test_external_planes_are_limited_by_enemy_strength():
    wing = nv.DeckWing(PlaneModel.generic("naval_plane3"), 1000)
    fight = battle(nv.Fleet(external=[wing]), [group("cruiser", 2)])
    flights = fight._launch(fight.sides[0], False, True)
    strength = 2 * fight.sides[1].ships[0].max_strength
    assert sum(f.count for f, _, _ in flights) == pytest.approx(strength * 0.025, abs=1)
    fight.hour = 24
    flights = fight._launch(fight.sides[0], False, True)
    assert sum(f.count for f, _, _ in flights) == pytest.approx(strength * 0.05, abs=1)


def test_port_strike_hurts_ships_only():
    wing = nv.DeckWing(PlaneModel.generic("naval_plane3"), 200)
    result = nv.port_strike(nv.Fleet(external=[wing]), nv.Fleet([group("cruiser", 3)]),
                            days=6, seed=3)
    assert [r.hour for r in result.reports[:2]] == [0, 16]     # une frappe toutes les 16 h
    assert result.reports[-1].strength[1] < 1


# --- batailles ---------------------------------------------------------

def test_battle_is_reproducible():
    def fleet():
        return nv.Fleet([group("cruiser"), group("frigate", 4)], retreat=0.6)
    runs = [nv.NavalBattle(fleet(), fleet(), seed=5).run() for _ in range(2)]
    assert [r.strength for r in runs[0].reports] == [r.strength for r in runs[1].reports]


def test_stronger_fleet_wins():
    strong = nv.Fleet([group("cruiser", 4), group("modern", 12)])
    weak = nv.Fleet([group("cruiser", 1), group("old", 3)])
    result = nv.NavalBattle(strong, weak, nv.Conditions(max_days=30), seed=2).run()
    assert result.winner == 0 and result.cost_lost(1) > result.cost_lost(0)


def test_no_retreat_before_the_minimum_duration():
    fleet = nv.Fleet([group("frigate", 3)], withdraw_at=1)
    fight = nv.NavalBattle(fleet, nv.Fleet([group("frigate", 3)]), seed=1)
    for _ in range(nv.MIN_DURATION):
        fight.step()
    assert not any(s.escaping for s in fight.sides[0].ships)


def test_doctrine_reaches_ships():
    choice = DoctrineChoice("blue_water", {"capital_ships": ("lords_of_the_sea", 5)})
    plain = battle([group("battleship")], [group("frigate")]).sides[0].ships[0]
    trained = battle(nv.Fleet([group("battleship")], doctrine=choice),
                     [group("frigate")]).sides[0].ships[0]
    # +0,15 d'organisation, puis +15 % de l'étape de la doctrine
    assert trained.max_org == pytest.approx((plain.max_org + 0.15) * 1.15)
    assert trained.stats["armor_value"] == pytest.approx(plain.stats["armor_value"] * 1.15)
    assert trained.stats["naval_heavy_gun_hit_chance_factor"] == pytest.approx(0.15)


# --- particularités de Millennium Dawn ---------------------------------

def test_multirole_deck_planes_strike_or_escort():
    plane = PlaneModel.generic(STRIKER)
    assert nv.duties(plane) == (nv.STRIKE, nv.FIGHT)
    assert not nv.DeckWing(plane, 12).fighter
    assert nv.DeckWing(plane, 12, duty=nv.FIGHT).fighter


def test_suicide_drones_are_spent_by_their_strike():
    wing = nv.DeckWing(PlaneModel.generic("kamikaze_drone_2"), 20)
    fight = battle(nv.Fleet(external=[wing]), [group("cruiser", 5)],
                   conditions=nv.Conditions(start_hour=12))
    fight.air_phase()
    assert fight.sides[0].external[0].count == 0


def test_every_model_can_fight():
    """Aucun navire du mod ne manque de données : une heure de combat chacun."""
    for design in ready_models(NAVIRES).values():
        ship = nv.ShipGroup(nv.ShipModel.from_design(design))
        fight = nv.NavalBattle(nv.Fleet([ship]), nv.Fleet([group("frigate")]), seed=1)
        fight.hour = nv.ALL_ACTIVATION
        fight.step()


def test_sortie_efficiency_above_one_offsets_an_overcrowded_deck():
    fight = battle([group("carrier", wings=[nv.DeckWing(PlaneModel.generic(STRIKER), 10)])],
                   [group("battleship")])
    ship = fight.sides[0].ships[0]
    size = ship.stats["carrier_size"] * nv.PLANES_PER_SIZE
    ship.wings[0].count = round(size * 1.1)            # pont légèrement surchargé
    deck = nv.deck_efficiency(ship.wings[0].count, size)
    base = fight.sortie_efficiency(ship)
    fight.sides[0].effects.mods["sortie_efficiency"] = (
        fight.sides[0].effects.mods.get("sortie_efficiency", 0) + 2 - base / deck)
    assert deck < 1
    assert fight.sortie_efficiency(ship) == pytest.approx(min(2 * deck, 1))


def test_a_critical_hits_a_part_or_does_regular_damage(monkeypatch):
    fight = battle([group("battleship")], [group("battleship")])
    side, target = fight.sides[0], fight.sides[1].ships[0]
    monkeypatch.setattr(fight.rng, "chance", lambda p: True)
    part = next(iter(nv.PARTS))
    monkeypatch.setattr(fight, "_critical_part", lambda t: part)
    hit = fight._impact(side, target, 10, 10, True, 1, "torpedo", to_strength=1)
    assert hit[1] == pytest.approx(10 * nv.PARTS[part].get("str_damage_multiplier", 1))
    monkeypatch.setattr(fight, "_critical_part", lambda t: None)
    hit = fight._impact(side, target, 10, 10, True, 1, "torpedo", to_strength=1)
    assert hit[1] == pytest.approx(10 * nv.TORPEDO_CRITICAL_DAMAGE)


def test_sortie_efficiency_above_one_offsets_an_overcrowded_deck():
    fight = battle([group("carrier", wings=[nv.DeckWing(PlaneModel.generic(STRIKER), 10)])],
                   [group("battleship")])
    ship = fight.sides[0].ships[0]
    size = ship.stats["carrier_size"] * nv.PLANES_PER_SIZE
    ship.wings[0].count = round(size * 1.1)            # pont légèrement surchargé
    deck = nv.deck_efficiency(ship.wings[0].count, size)
    base = fight.sortie_efficiency(ship)
    fight.sides[0].effects.mods["sortie_efficiency"] = (
        fight.sides[0].effects.mods.get("sortie_efficiency", 0) + 2 - base / deck)
    assert deck < 1
    assert fight.sortie_efficiency(ship) == pytest.approx(min(2 * deck, 1))


def test_a_critical_hits_a_part_or_does_regular_damage(monkeypatch):
    fight = battle([group("battleship")], [group("battleship")])
    side, target = fight.sides[0], fight.sides[1].ships[0]
    monkeypatch.setattr(fight.rng, "chance", lambda p: True)
    part = next(iter(nv.PARTS))
    monkeypatch.setattr(fight, "_critical_part", lambda t: part)
    hit = fight._impact(side, target, 10, 10, True, 1, "torpedo", to_strength=1)
    assert hit[1] == pytest.approx(10 * nv.PARTS[part].get("str_damage_multiplier", 1))
    monkeypatch.setattr(fight, "_critical_part", lambda t: None)
    hit = fight._impact(side, target, 10, 10, True, 1, "torpedo", to_strength=1)
    assert hit[1] == pytest.approx(10 * nv.TORPEDO_CRITICAL_DAMAGE)
