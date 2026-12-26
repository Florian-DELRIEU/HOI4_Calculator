"""Combat naval, heure par heure, et frappes aériennes en mer.

Constantes NNavy et NAir du jeu et du mod (``engine/defines.py``),
classes, avaries, terrains et météo de ``data/naval.json``, ordre des étapes du
wiki officiel (« Naval battle »). Chaque heure : positionnement, escorte,
repérage des sous-marins, frappes aériennes, tirs simultanés, retraite.

Points que ni les fichiers ni le wiki ne précisent, tranchés ici :

* les modificateurs de chance de toucher (météo, nuit, escorte, conduite de
  tir) s'additionnent ; l'organisation et l'équipage se multiplient ensuite ;
* la vitesse d'évasion : les defines la disent « par jour », ce qui ferait durer
  une fuite cinq jours ; elle est appliquée par heure (``escape_unit``) ;
* les convois cherchent à fuir dès que la durée minimale est écoulée ;
* plusieurs avaries d'un même type s'additionnent, jusqu'à −100 %.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from engine import aircombat as ac
from engine.defines import AIR, NAVY, skill_effects
from engine.designer import Design
from engine.effects import NAVY as ADMIRAL
from engine.effects import DoctrineChoice, Effects, merge, trait_effects, trait_skills
from engine.gamedata import BONUS, NAVAL, SHIP_LEVELS
from engine.rng import CombatRNG

CLASSES, PARTS = NAVAL["classes"], NAVAL["avaries"]
TERRAINS, WEATHER = NAVAL["terrains"], NAVAL["meteo"]
CLASS_NAMES = {k: v["nom"] for k, v in CLASSES.items()}



def _classes(kind: str) -> tuple[str, ...]:
    """Classes de navires d'un type donné (``type`` dans ``common/units``)."""
    return tuple(k for k, v in CLASSES.items() if kind in v["type"])


# le porte-hélicoptères est un porte-avions pour le jeu ; un navire à la fois
# porte-avions et capital compte comme porte-avions
CARRIERS, SUBMARINES, SCREENS = (_classes(k) for k in ("carrier", "submarine", "screen_ship"))
CAPITALS = tuple(k for k in _classes("capital_ship") if k not in CARRIERS)
CONVOY = "convoy"
LINES = (SCREENS, CAPITALS, (*CARRIERS, CONVOY))   # de la plus exposée à la plus protégée

# durée et rythme
CARRIER_ACTIVATION = NAVY["CARRIER_ONLY_COMBAT_ACTIVATE_TIME"]
CAPITAL_ACTIVATION = NAVY["CAPITAL_ONLY_COMBAT_ACTIVATE_TIME"]
ALL_ACTIVATION = NAVY["ALL_SHIPS_ACTIVATE_TIME"]
MIN_DURATION = NAVY["COMBAT_MIN_DURATION"]
INITIAL_DURATION = NAVY["COMBAT_INITIAL_DURATION"]
COOLDOWNS = dict(zip(("heavy", "torpedo", "light"), NAVY["BASE_GUN_COOLDOWNS"]))
MIN_COOLDOWN = NAVY["MIN_GUN_COOLDOWN"]
MAX_HOURS = 24 * 30
ADMIRAL_SKILLS = ("attack", "defense", "maneuvering", "coordination")

# toucher
BASE_HIT = NAVY["COMBAT_BASE_HIT_CHANCE"]
MIN_HIT = NAVY["COMBAT_MIN_HIT_CHANCE"]
PROFILES = {**dict(zip(("heavy", "torpedo", "light"), NAVY["GUN_HIT_PROFILES"])),
            "depth": NAVY["DEPTH_CHARGES_HIT_PROFILE"]}
MIN_PROFILE = NAVY["MIN_HIT_PROFILE_MULT"]
CONVOY_PROFILE = NAVY["CONVOY_HIT_PROFILE"]
LOW_ORG_HIT = NAVY["COMBAT_LOW_ORG_HIT_CHANCE_PENALTY"]
LOW_MANPOWER_HIT = NAVY["COMBAT_LOW_MANPOWER_HIT_CHANCE_PENALTY"]
DEPTH_HIT = NAVY["DEPTH_CHARGES_HIT_CHANCE_MULT"]
DEPTH_DAMAGE = NAVY["DEPTH_CHARGES_DAMAGE_MULT"]

# dégâts
DAMAGE_RANDOMNESS = NAVY["COMBAT_DAMAGE_RANDOMNESS"]
TO_STRENGTH = NAVY["COMBAT_DAMAGE_TO_STR_FACTOR"]
TO_ORG = NAVY["COMBAT_DAMAGE_TO_ORG_FACTOR"]
# (rapport perforation / blindage, dégâts, critique)
PIERCING = tuple(zip(NAVY["NAVY_PIERCING_THRESHOLDS"],
                     NAVY["NAVY_PIERCING_THRESHOLD_DAMAGE_VALUES"],
                     NAVY["NAVY_PIERCING_THRESHOLD_CRITICAL_VALUES"]))
BASE_CRITICAL = NAVY["COMBAT_BASE_CRITICAL_CHANCE"]
TORPEDO_CRITICAL = NAVY["COMBAT_TORPEDO_CRITICAL_CHANCE"]
CRITICAL_DAMAGE = NAVY["COMBAT_CRITICAL_DAMAGE_MULT"]
TORPEDO_CRITICAL_DAMAGE = NAVY["COMBAT_TORPEDO_CRITICAL_DAMAGE_MULT"]
PART_CHANCE = NAVY["CHANCE_TO_DAMAGE_PART_ON_CRITICAL_HIT"]
CREW_LOSS = NAVY["MANPOWER_LOSS_RATIO_ON_STR_LOSS"]
MIN_CREW = NAVY["MIN_MANPOWER_RATIO_TO_DROP"]
CREW_LOST_ON_SINK = NAVY["MANPOWER_LOSS_RATIO_ON_SUNK"]

# positionnement et escorte
BASE_POSITIONING = NAVY["BASE_POSITIONING"]
DETECTION_FACTOR = NAVY["RELATIVE_SURFACE_DETECTION_TO_POSITIONING_FACTOR"]
MAX_DETECTION_BONUS = NAVY["MAX_POSITIONING_BONUS_FROM_SURFACE_DETECTION"]
SHIP_RATIO_PENALTY = NAVY["HIGHER_SHIP_RATIO_POSITIONING_PENALTY_FACTOR"]
MAX_SHIP_RATIO_PENALTY = NAVY["MAX_POSITIONING_PENALTY_FROM_HIGHER_SHIP_RATIO"]
MIN_SHIPS_FOR_PENALTY = NAVY["MIN_SHIPS_FOR_HIGHER_SHIP_RATIO_PENALTY"]
CARRIER_RATIO_PENALTY = NAVY["HIGHER_CARRIER_RATIO_POSITIONING_PENALTY_FACTOR"]
MAX_CARRIER_PENALTY = NAVY["MAX_CARRIER_RATIO_POSITIONING_PENALTY_FACTOR"]
JOIN_PENALTY = NAVY["POSITIONING_PENALTY_FOR_SHIPS_JOINED_COMBAT_AFTER_IT_STARTS"]
MAX_JOIN_PENALTY = NAVY["MAX_POSITIONING_PENALTY_FOR_NEWLY_JOINED_SHIPS"]
JOIN_DECAY = NAVY["POSITIONING_PENALTY_HOURLY_DECAY_FOR_NEWLY_JOINED_SHIPS"]
LOW_POSITION_DAMAGE = NAVY["DAMAGE_PENALTY_ON_MINIMUM_POSITIONING"]
LOW_POSITION_SCREENING = NAVY["SCREENING_EFFICIENCY_PENALTY_ON_MINIMUM_POSITIONING"]
LOW_POSITION_AA = NAVY["AA_EFFICIENCY_PENALTY_ON_MINIMUM_POSITIONING"]
LOW_POSITION_REVEAL = NAVY["SUBMARINE_REVEAL_ON_MINIMUM_POSITIONING"]
SCREENS_PER_CAPITAL = NAVY["SCREEN_RATIO_FOR_FULL_SCREENING_FOR_CAPITALS"]
SCREENS_PER_CONVOY = NAVY["SCREEN_RATIO_FOR_FULL_SCREENING_FOR_CONVOYS"]
CAPITALS_PER_CARRIER = NAVY["CAPITAL_RATIO_FOR_FULL_SCREENING_FOR_CARRIERS"]
CAPITALS_PER_CONVOY = NAVY["CAPITAL_RATIO_FOR_FULL_SCREENING_FOR_CONVOYS"]
SCREENED = BONUS["escorte"]
SCREENED_CARRIER = BONUS["escorte_porte_avions"]

# sous-marins
SUB_STEALTH = NAVY["SUBMARINE_BASE_STEALTH_VALUE"]
SUB_DETECTION = NAVY["SUBMARINE_REVEAL_DETECTION_MULTIPLIER"]
SUB_TORPEDO_DETECTION = NAVY["SUBMARINE_REVEAL_TORPEDO_FIRING_DETECTION_MULTIPLIER"]
SUB_HIDE_HOURS = NAVY["SUBMARINE_HIDE_TIMEOUT"]
SUB_REVEALED_AT_START = NAVY["SUBMARINE_REVEALED_TIMEOUT"]
LOW_RISK, MEDIUM_RISK, HIGH_RISK = 1, 2, 3

# retraite
RETREAT_CHANCE = NAVY["COMBAT_RETREAT_DECISION_CHANCE"]
CAPITAL_RETREAT = NAVY["CAPITAL_SHIP_COMBAT_RETREAT_MULT"]
ESCAPE_BASE = NAVY["BASE_ESCAPE_SPEED"]
ESCAPE_SPEED = NAVY["SPEED_TO_ESCAPE_SPEED"]
ESCAPE_PER_DAY = NAVY["ESCAPE_SPEED_PER_COMBAT_DAY"]
MAX_ESCAPE_DAYS = NAVY["MAX_ESCAPE_SPEED_FROM_COMBAT_DURATION"]
ESCAPE_SUB = NAVY["ESCAPE_SPEED_SUB_BASE"]
ESCAPE_HIDDEN_SUB = NAVY["ESCAPE_SPEED_HIDDEN_SUB"]
RETREAT_LEVELS = {"Jamais": 0.0, "Tardive (40 %)": 0.4, "Normale (60 %)": 0.6,
                  "Précoce (90 %)": 0.9}         # REPAIR_AND_RETURN_PRIO_*_COMBAT

PRIDE = -BONUS["orgueil"]["critical_receive_chance"]

# aviation
CARRIER_STRIKE_HOURS = 2 * AIR["CARRIER_HOURS_DELAY_AFTER_EACH_COMBAT"]
EXTERNAL_STRIKE_HOURS = 2 * AIR["HOURS_DELAY_AFTER_EACH_COMBAT"]
PORT_STRIKE_HOURS = EXTERNAL_STRIKE_HOURS * AIR["PORT_STRIKES_DELAY_MULTIPLIER"]
SORTIE_BASE = NAVY["BASE_CARRIER_SORTIE_EFFICIENCY"]
PLANES_PER_SIZE = AIR["CARRIER_SIZE_STAT_INCREMENT"]
PLANES_PER_SUB_SIZE = AIR["SUBMARINE_CARRIER_SIZE_STAT_INCREMENT"]
OVERCAPACITY = AIR["CAPACITY_PENALTY"]
STACK_LIMIT = NAVY["NAVAL_COMBAT_PLANE_MIN_STACKING_PENALTY"]
STACK_PENALTY = NAVY["NAVAL_COMBAT_PLANE_STACKING_PENALTY_EFFECT"]
EXTERNAL_RATIO = AIR["NAVAL_COMBAT_EXTERNAL_PLANES_JOIN_RATIO"]
EXTERNAL_PER_DAY = AIR["NAVAL_COMBAT_EXTERNAL_PLANES_JOIN_RATIO_PER_DAY"]
EXTERNAL_MIN = AIR["NAVAL_COMBAT_EXTERNAL_PLANES_MIN_CAP"]
PORT_RATIO = AIR["NAVAL_STRIKE_BASE_STR_TO_PLANES_RATIO"]
AIR_TARGETING = AIR["NAVAL_STRIKE_TARGETTING_TO_AMOUNT"]
AIR_TO_ORG = AIR["NAVAL_STRIKE_DAMAGE_TO_ORG"]
CARRIER_STRIKE_MULTIPLIER = AIR["NAVAL_STRIKE_CARRIER_MULTIPLIER"]
KAMIKAZE_DAMAGE = AIR["AIR_NAVAL_KAMIKAZE_DAMAGE_MULT"]
KAMIKAZE_AA = AIR["BASE_KAMIKAZE_DAMAGE"]
KAMIKAZE_LOSSES = AIR["AIR_NAVAL_KAMIKAZE_LOSSES_MULT"]
AA_CHANCE = NAVY["ANTI_AIR_TARGETTING_TO_CHANCE"]
AA_TARGETING = NAVY["ANTI_AIR_TARGETING"]
AGILITY_TO_AA = AIR["AIR_AGILITY_TO_NAVAL_STRIKE_AGILITY"]
AA_KILLS = NAVY["ANTI_AIR_ATTACK_TO_AMOUNT"]
AA_REDUCTION = NAVY["ANTI_AIR_MULT_ON_INCOMING_AIR_DAMAGE"]
AA_POWER = NAVY["ANTI_AIR_POW_ON_INCOMING_AIR_DAMAGE"]
FLEET_AA = NAVY["SHIP_TO_FLEET_ANTI_AIR_RATIO"]
MAX_AA_REDUCTION = NAVY["MAX_ANTI_AIR_REDUCTION_EFFECT_ON_INCOMING_AIR_DAMAGE"]
AIR_WEIGHTS = {kind: NAVY[f"NAVAL_COMBAT_AIR_{name}_TARGET_SCALE"] for kinds, name in (
    (SUBMARINES, "SUB"), (SCREENS, "SCREEN"), (CAPITALS, "CAPITAL"), (CARRIERS, "CARRIER"),
    ((CONVOY,), "CONVOY")) for kind in kinds}
WEAK_TARGET = NAVY["NAVAL_COMBAT_AIR_STRENGTH_TARGET_SCORE"]
LOW_AA_TARGET = NAVY["NAVAL_COMBAT_AIR_LOW_AA_TARGET_SCORE"]

# carburant épuisé
NO_FUEL_ATTACK = NAVY["OUT_OF_FUEL_ATTACK_FACTOR"]
NO_FUEL_TORPEDO = NAVY["OUT_OF_FUEL_TORPEDO_FACTOR"]
NO_FUEL_SPEED = NAVY["OUT_OF_FUEL_SPEED_FACTOR"]

SHIP_EXPERIENCE = tuple(f"Niveau {i}" for i in range(1, SHIP_LEVELS + 1))
_XP_DAMAGE = ac.bounds("equipage", "naval_damage_factor")
_XP_DEFENCE = ac.bounds("equipage", "naval_defense_factor")
_XP_FIGHTERS = ac.bounds("pont", "fighter_sortie_efficiency")
_ADDITIVE = {"max_organisation", "convoy_raiding_coordination", "patrol_coordination",
             "naval_torpedo_damage_reduction_factor", "naval_light_gun_hit_chance_factor",
             "naval_heavy_gun_hit_chance_factor", "naval_torpedo_hit_chance_factor",
             "submarine_carrier_size"}


# --------------------------------------------------------------- description

@dataclass
class ShipModel:
    """Navire générique, conception du joueur, ou convoi (sans conception)."""
    name: str
    kind: str
    base: dict = field(default_factory=dict)
    design: Design | None = None

    @classmethod
    def from_design(cls, design: Design) -> "ShipModel":
        name = design.name or design.frame_data["nom"]
        return cls(name, design.kind, design.stats(), design)

    @classmethod
    def convoy(cls) -> "ShipModel":
        return cls(CLASS_NAMES[CONVOY], CONVOY, dict(CLASSES[CONVOY]["stats"]))

    def keys(self) -> list[str]:
        """Noms sous lesquels un bonus d'équipement peut viser ce navire."""
        keys = [self.kind]
        if self.kind in CAPITALS:
            keys.append("capital_ship")
        if self.design is not None:
            keys += [self.design.frame, self.design.frame_data["archetype"]]
        return keys

    def parts(self) -> dict[str, int]:
        """Avaries critiques possibles -> nombre d'exemplaires."""
        parts = {p: 1 for p in CLASSES[self.kind]["avaries"]}
        for part, count in (self.design.critical_parts() if self.design else {}).items():
            data = PARTS.get(part, {})
            total = (data.get("base_damage_instance", 1)
                     + data.get("damage_instance_per_added_module", 0) * (count - 1))
            parts[part] = max(int(total), 1)
        return parts


STRIKE, FIGHT, KAMIKAZE = "frappe", "chasse", "kamikaze"


@dataclass
class DeckWing:
    """Avions embarqués (par porte-avions) ou venus de bases extérieures."""
    model: ac.PlaneModel
    count: int
    experience: int = 1
    kamikaze: bool = False
    lost: int = 0
    duty: str = STRIKE               # tâche d'un avion polyvalent

    @property
    def fighter(self) -> bool:
        """Chasse (escorte et interception) plutôt que frappe navale."""
        missions = self.model.missions()
        if ac.SUPERIORITY not in missions:
            return False
        return self.duty == FIGHT or ac.NAVAL_STRIKE not in missions


def duties(model: ac.PlaneModel) -> tuple[str, ...]:
    """Tâches possibles d'un avion dans une bataille navale."""
    missions = model.missions()
    found = ((STRIKE, ac.NAVAL_STRIKE in missions), (FIGHT, ac.SUPERIORITY in missions),
             (KAMIKAZE, "naval_kamikaze" in model.base.get("missions", ())))
    return tuple(name for name, able in found if able)


@dataclass
class ShipGroup:
    model: ShipModel
    count: int = 1
    experience: int = 1
    arrival: int = 0                 # heure d'entrée dans le combat
    wings: list[DeckWing] = field(default_factory=list)   # par porte-avions


@dataclass
class Fleet:
    groups: list[ShipGroup] = field(default_factory=list)
    attack: int = 1                  # compétences de l'amiral
    defence: int = 1
    maneuver: int = 0
    coordination: int = 0
    traits: list[str] = field(default_factory=list)
    doctrine: DoctrineChoice = field(default_factory=DoctrineChoice)
    air_doctrine: DoctrineChoice = field(default_factory=DoctrineChoice)
    modifiers: dict = field(default_factory=dict)          # bonus libres (esprits, focus…)
    retreat: float = 0.0             # part de PV sous laquelle un navire fuit
    withdraw_at: int = 0             # heure de repli général (0 = jamais)
    sub_risk: int = HIGH_RISK
    offensive_sorties: float = 0.5   # part des chasseurs embarqués en escorte
    external: list[DeckWing] = field(default_factory=list)
    radar: float = 0.0               # couverture radar de la région, 0..1
    out_of_fuel: bool = False
    pride: bool = False              # le premier navire est l'orgueil de la flotte

    def effects(self) -> Effects:
        total = self.doctrine.effects().include(self.air_doctrine.effects())
        total.include(trait_effects(self.traits, ADMIRAL))
        return total.add({"mods": self.modifiers})


@dataclass
class Conditions:
    terrain: str = "ocean"
    weather: str = "clear"
    start_hour: int = 8              # heure locale du premier tir
    max_days: int = 10
    night_from: int = 20
    night_to: int = 6

    def night(self, hour: int) -> bool:
        clock = (self.start_hour + hour) % 24
        return clock >= self.night_from or clock < self.night_to


# ----------------------------------------------------------------- en combat

class Ship:
    def __init__(self, group: ShipGroup, side: "_Side", number: int):
        self.group, self.side = group, side
        self.model, self.kind = group.model, group.model.kind
        self.name = (f"{group.model.name} n° {number}" if group.count > 1
                     else group.model.name)
        self.stats = side.ship_stats(group.model)
        self.max_strength = self.strength = max(self.stats.get("max_strength", 1), 1)
        self.max_org = self.org = max(self.stats.get("max_organisation", 1), 1)
        self.reliability = min(self.stats.get("reliability", 1), 1)
        self.crew = 1.0
        self.wings = [DeckWing(w.model, w.count, w.experience, w.kamikaze, duty=w.duty)
                      for w in group.wings]
        self.arrival = group.arrival
        self.ready = {"heavy": 0.0, "torpedo": 0.0, "light": 0.0}
        self.damaged_parts: dict[str, int] = {}
        self.revealed_until = -1
        self.escaping = False
        self.escape = 0.0
        self.out_at: int | None = None       # heure où il a coulé ou s'est échappé
        self.sunk = False
        self.pride = False
        self.damage_dealt = 0.0

    @property
    def afloat(self) -> bool:
        return self.out_at is None

    @property
    def health(self) -> float:
        return self.strength / self.max_strength

    @property
    def cost(self) -> float:
        return self.model.base.get("build_cost_ic", 0)

    def stat(self, name: str) -> float:
        """Statistique après avaries."""
        factor = 1.0
        for part, count in self.damaged_parts.items():
            factor += (PARTS[part].get("stat_penalties", {}).get(name, 0) * count
                       * self.side.critical_effect)
        return self.stats.get(name, 0) * max(factor, 0)

    def part_modifier(self, name: str) -> float:
        return self.side.critical_effect * sum(
            PARTS[p].get("modifier", {}).get(name, 0) * n for p, n in self.damaged_parts.items())

    def org_limit(self) -> float:
        return self.max_org * max(1 + self.part_modifier("navy_org_factor"), 0)

    def hidden(self, hour: int) -> bool:
        return self.kind in SUBMARINES and hour >= self.revealed_until

    def speed(self, battle: "NavalBattle") -> float:
        factor = (1 + self.part_modifier("naval_speed_factor") + self.side.unit_mod(self, "naval_speed_factor")
                  + battle.weather("naval_speed_factor", self)
                  + battle.terrain_bonus(self, "movement"))
        if self.side.fleet.out_of_fuel:
            factor += NO_FUEL_SPEED
        return self.stats.get("naval_speed", 0) * max(factor, 0.0)

    def visibility(self, battle: "NavalBattle") -> float:
        name = "sub_visibility" if self.kind in SUBMARINES else "surface_visibility"
        factor = (1 + self.side.unit_mod(self, "navy_visibility")
                  + battle.terrain.get(self.kind, {}).get("navy_visibility", 0)
                  + battle.terrain.get("navy_visibility", 0))
        return max(self.stat(name) * max(factor, 0), 0)

    def profile(self, battle: "NavalBattle") -> float:
        if self.kind == CONVOY:
            return CONVOY_PROFILE
        return (NAVY["HIT_PROFILE_MULT"] * self.visibility(battle) / (NAVY["HIT_PROFILE_SPEED_FACTOR"] * self.speed(battle)
                                              + NAVY["HIT_PROFILE_SPEED_BASE"])
                * CLASSES[self.kind]["profil"])


class _Side:
    def __init__(self, fleet: Fleet, index: int):
        self.fleet, self.index = fleet, index
        self.effects = fleet.effects()
        self.critical_effect = max(1 + self.effects.mod("naval_critical_effect_factor"), 0)
        skills = zip(ADMIRAL_SKILLS, (fleet.attack, fleet.defence, fleet.maneuver,
                                      fleet.coordination))
        worth = max(1 + self.effects.mod("skill_bonus_factor"), 0)
        for name, points in [*skills]:
            level = points + trait_skills(fleet.traits, name)
            merge(self.effects.mods, skill_effects(ADMIRAL, name, level), worth)
        self.external = [DeckWing(w.model, w.count, w.experience, w.kamikaze, duty=w.duty)
                         for w in fleet.external]
        self.ships = [Ship(g, self, i + 1) for g in fleet.groups for i in range(g.count)]
        if fleet.pride and self.ships:
            self.ships[0].pride = True
        self.positioning = 1.0
        self.join_penalty = 0.0
        self.screening = self.carrier_screening = 0.0
        self.damage: dict[str, float] = {}   # origine -> PV infligés

    def ship_stats(self, model: ShipModel) -> dict:
        stats = dict(model.base)
        # organisation de l'unité + celle des modules ; un convoi n'a que celle-ci
        stats["max_organisation"] = (stats.get("max_organisation", 0)
                                     + (CLASSES[model.kind].get("max_organisation") or 0))
        unit = self.effects.unit_stats([model.kind])
        gear = self.effects.equipment_stats(model.keys())
        for bonus in (unit, gear):
            for key, value in bonus.items():
                if isinstance(value, dict):
                    continue
                if key == "max_strength_factor":
                    key = "max_strength"
                if key in _ADDITIVE:
                    stats[key] = stats.get(key, 0) + value
                elif key in stats:
                    stats[key] *= 1 + value
        anti_air = 1 + self.effects.mod("navy_anti_air_attack_factor")
        stats["anti_air_attack"] = stats.get("anti_air_attack", 0) * max(anti_air, 0)
        stats["max_organisation"] = ((stats["max_organisation"] + self.effects.mod("navy_org"))
                                     * (1 + self.effects.mod("navy_org_factor")))
        return stats

    def unit_mod(self, ship: Ship, name: str) -> float:
        """Modificateur du camp, bonus propres à la classe compris (traits)."""
        own = self.effects.units.get(ship.kind, {}).get(name, 0)
        return self.effects.mod(name) + (own if name not in ship.stats else 0)

    def present(self, hour: int) -> list[Ship]:
        return [s for s in self.ships if s.afloat and s.arrival <= hour]

    def has_pride(self, hour: int) -> bool:
        return any(s.pride for s in self.present(hour))

    def fleet_aa(self, ships: list[Ship]) -> float:
        return sum(s.stat("anti_air_attack") for s in ships)

    def shortfall(self) -> float:
        """0 à 100 % de positionnement, 1 à 0 %."""
        return 1 - self.positioning


@dataclass
class HourReport:
    hour: int
    night: bool
    positioning: tuple[float, float]
    screening: tuple[float, float]
    carrier_screening: tuple[float, float]
    strength: tuple[float, float]        # part des PV initiaux encore à flot
    ships: tuple[int, int]
    events: list[str] = field(default_factory=list)


@dataclass
class NavalResult:
    hours: int
    winner: int | None                   # camp resté maître des lieux
    sides: tuple[_Side, _Side]
    reports: list[HourReport]

    def sunk(self, side: int) -> list[Ship]:
        return [s for s in self.sides[side].ships if s.sunk]

    def cost_lost(self, side: int) -> float:
        return sum(s.cost for s in self.sunk(side))

    def planes_lost(self, side: int) -> int:
        side_ = self.sides[side]
        return (sum(w.lost for s in side_.ships for w in s.wings)
                + sum(w.lost for w in side_.external))


# ------------------------------------------------------------------ formules

def hit_chance(profile: float, weapon: str, modifiers: float, org: float = 1.0,
               crew: float = 1.0) -> float:
    """Chance de toucher ; ``org`` et ``crew`` sont des parts restantes (0..1)."""
    ratio = min(max((profile / PROFILES[weapon]) ** 2, MIN_PROFILE), 1.0)
    value = BASE_HIT * max(1 + modifiers, 0) * ratio
    value *= (1 + LOW_ORG_HIT * (1 - org)) * (1 + LOW_MANPOWER_HIT * (1 - crew))
    if weapon == "depth":
        value *= DEPTH_HIT
    return min(max(value, MIN_HIT), 1.0)


def piercing(pierce: float, armor: float) -> tuple[float, float]:
    """(part des dégâts, multiplicateur de critique) face à un blindage."""
    if armor <= 0:
        return PIERCING[0][1], PIERCING[0][2]
    ratio = pierce / armor
    return next((dmg, crit) for limit, dmg, crit in PIERCING if ratio >= limit)


def aa_reduction(ship_aa: float, fleet_aa: float) -> float:
    """Part des dégâts aériens annulée par la DCA."""
    power = max(ship_aa, 0) + FLEET_AA * max(fleet_aa, 0)
    return min(AA_REDUCTION * power ** AA_POWER, MAX_AA_REDUCTION) if power > 0 else 0.0


def aa_chance(agility: float) -> float:
    """Chance qu'un navire abatte des avions avant leur attaque."""
    return AA_CHANCE * max(AA_TARGETING - AGILITY_TO_AA * agility, 0.01)


def reveal_chance(detection: float, visibility: float, positioning: float = 1.0,
                  firing: bool = False) -> float:
    """Chance horaire de repérer un sous-marin caché (formule 1.20)."""
    visibility *= 1 + LOW_POSITION_REVEAL * (1 - positioning)
    value = detection * SUB_DETECTION * (SUB_TORPEDO_DETECTION if firing else 1)
    return min(value / max(SUB_STEALTH - visibility, 0.1), 1.0)


def screening(ratio: float, positioning: float, bonus: float = 0.0) -> float:
    """Efficacité d'escorte pour un rapport escorteurs / besoin."""
    return max(min(ratio * (1 - LOW_POSITION_SCREENING * (1 - positioning)) * (1 + bonus), 1), 0)


def deck_efficiency(planes: int, capacity: float, relief: float = 0.0) -> float:
    """Part des avions utilisables sur un pont surchargé."""
    if capacity <= 0:
        return 0.0
    excess = max(planes / capacity - 1, 0)
    return max(1 - OVERCAPACITY * excess * max(1 + relief, 0), 0.0)


# ------------------------------------------------------------------- moteur

class NavalBattle:
    """``defender`` est la flotte repérée : ses sous-marins sont visibles au début."""

    def __init__(self, attacker: Fleet, defender: Fleet, conditions: Conditions | None = None,
                 seed: int | None = None, escape_unit: str = "day"):
        self.conditions = conditions or Conditions()
        self.rng = CombatRNG(seed)
        self.sides = (_Side(attacker, 0), _Side(defender, 1))
        self.terrain = TERRAINS[self.conditions.terrain]
        self.escape_unit = escape_unit
        self.hour = 0
        self.events: list[str] = []
        self.reports: list[HourReport] = []
        self.total = [sum(s.max_strength for s in side.ships) or 1 for side in self.sides]
        self._joined: set[int] = set()
        for ship in self.sides[1].ships:
            if ship.kind in SUBMARINES:
                ship.revealed_until = SUB_REVEALED_AT_START

    # --- environnement --------------------------------------------------
    @property
    def night(self) -> bool:
        return self.conditions.night(self.hour)

    def weather(self, name: str, ship: Ship | None = None) -> float:
        value = WEATHER[self.conditions.weather].get(name, 0)
        if ship is not None and value < 0:   # tenue à la mer du navire
            value *= max(ship.stats.get("naval_weather_penalty_factor", 1)
                         + ship.side.effects.mod("naval_weather_penalty_factor"), 0)
        if self.night:
            value += WEATHER["night"].get(name, 0)
        return value

    def terrain_bonus(self, ship: Ship, name: str) -> float:
        value = self.terrain.get(ship.kind, {}).get("units", {}).get(name, 0)
        return value + ship.side.effects.terrain(self.conditions.terrain).get(name, 0)

    def active(self, ship: Ship) -> bool:
        """Le navire tire-t-il déjà ?"""
        delay = (CARRIER_ACTIVATION if ship.kind in CARRIERS else
                 CAPITAL_ACTIVATION if ship.kind in (*CAPITALS, *SUBMARINES) else ALL_ACTIVATION)
        return self.hour >= max(ship.arrival, delay)

    # --- positionnement et escorte --------------------------------------
    def update_positions(self) -> None:
        present = [side.present(self.hour) for side in self.sides]
        counts = [len(p) for p in present]
        planes = [sum(w.count for s in p if s.kind in CARRIERS for w in s.wings) for p in present]
        detect = [sum(s.stat("surface_detection") for s in p) / len(p)
                  * (1 + side.effects.mod("naval_detection") + self.weather("naval_detection"))
                  if p else 0 for side, p in zip(self.sides, present)]
        for i, side in enumerate(self.sides):
            enemy = self.sides[1 - i]
            newcomers = [s for s in present[i] if s.arrival > 0 and id(s) not in self._joined]
            self._joined.update(id(s) for s in newcomers)
            side.join_penalty = min(max(side.join_penalty - JOIN_DECAY, 0)
                                    + JOIN_PENALTY * len(newcomers), MAX_JOIN_PENALTY)
            value = BASE_POSITIONING + side.effects.mod("positioning") - side.join_penalty
            if counts[i] >= MIN_SHIPS_FOR_PENALTY and counts[1 - i]:
                ratio = counts[i] / counts[1 - i] - 1
                factor = 1 + enemy.effects.mod("naval_enemy_fleet_size_ratio_penalty_factor")
                value -= min(max(ratio, 0) * SHIP_RATIO_PENALTY * factor, MAX_SHIP_RATIO_PENALTY)
            if planes[1 - i] > planes[i]:
                ratio = planes[1 - i] / planes[i] - 1 if planes[i] else 1.0
                value -= min(CARRIER_RATIO_PENALTY * ratio, MAX_CARRIER_PENALTY)
            value += min(max(detect[i] - detect[1 - i], 0) * DETECTION_FACTOR, MAX_DETECTION_BONUS)
            value += self.terrain.get("positioning", 0)
            value += WEATHER[self.conditions.weather].get("positioning", 0)
            side.positioning = max(min(value, 1.0), 0.0)
            self._update_screening(side, present[i])

    @staticmethod
    def _update_screening(side: _Side, ships: list[Ship]) -> None:
        count = {kinds: sum(1 for s in ships if s.kind in kinds)
                 for kinds in (SCREENS, CAPITALS, CARRIERS, (CONVOY,))}
        screens, capitals = count[SCREENS], count[CAPITALS]
        carriers, convoys = count[CARRIERS], count[(CONVOY,)]
        need = SCREENS_PER_CAPITAL * (capitals + carriers) + SCREENS_PER_CONVOY * convoys
        bonus = side.effects.mod("screening_efficiency")
        if need <= 0:
            side.screening = 1.0 if screens else 0.0
        elif screens:
            side.screening = screening(screens / need, side.positioning, bonus)
        else:
            side.screening = max(min(side.effects.mod("screening_without_screens"), 1), 0)
        need = CAPITALS_PER_CARRIER * carriers + CAPITALS_PER_CONVOY * convoys
        side.carrier_screening = (screening(capitals / need, side.positioning)
                                  if need > 0 else (1.0 if capitals else 0.0))

    # --- sous-marins ----------------------------------------------------
    def _detection(self, side: _Side) -> float:
        ships = [s for s in side.present(self.hour) if s.kind != CONVOY]
        if not ships:
            return 0.0
        mean = sum(s.stat("sub_detection") for s in ships) / len(ships)
        return mean * max(1 + side.effects.mod("navy_submarine_detection_factor"), 0)

    def reveal(self, sub: Ship, firing: bool = False) -> None:
        side, enemy = sub.side, self.sides[1 - sub.side.index]
        detection = self._detection(enemy)
        if detection <= 0 or not (firing or sub.hidden(self.hour)):
            return
        chance = reveal_chance(detection, sub.visibility(self), side.positioning, firing)
        if firing:
            chance *= max(1 + side.effects.mod("naval_torpedo_reveal_chance_factor"), 0)
        if self.rng.chance(chance):
            if sub.hidden(self.hour):
                self.events.append(f"{sub.name} est repéré.")
            sub.revealed_until = self.hour + SUB_HIDE_HOURS

    # --- choix des cibles -----------------------------------------------
    def _lines(self, side: _Side) -> list[list[Ship]]:
        ships = side.present(self.hour)
        return [[s for s in ships if s.kind in kinds] for kinds in LINES]

    def _weight(self, shooter: Ship, target: Ship, light: bool) -> float:
        if target.kind in SUBMARINES:
            weight = 4.0
        elif target.kind == CONVOY:
            sub = shooter.kind in SUBMARINES
            weight = (40.0 if sub else 4.0) if light else (600.0 if sub else 60.0)
        elif target.kind in CARRIERS:
            weight = 1.0 if light else 15.0
        elif target.kind in CAPITALS:
            weight = 2.0 if light else 30.0
        else:
            weight = 6.0 if light else 3.0
        weight *= 2 - target.health
        if target.escaping:
            weight *= 0.5
        if self.active(target) and not target.escaping:
            weight *= 1.5
        return weight

    def _pick(self, shooter: Ship, targets: list[Ship], light: bool = False) -> Ship | None:
        if shooter.escaping:
            targets = [t for t in targets if self.active(t) and not t.escaping]
        if not targets:
            return None
        weights = [self._weight(shooter, t, light) for t in targets]
        if shooter.escaping:
            return targets[weights.index(max(weights))]
        return self.rng.weighted_choice(targets, weights)

    def torpedo_targets(self, shooter: Ship) -> list[Ship]:
        enemy = self.sides[1 - shooter.side.index]
        screens, capitals, rear = self._lines(enemy)
        pierce = max(1 - shooter.side.effects.mod("naval_torpedo_screen_penetration_factor"), 0)
        reachable = []
        past_screens = not screens or self.rng.random.random() >= enemy.screening * pierce
        if past_screens:
            reachable += capitals
            if (not capitals
                    or self.rng.random.random() >= enemy.carrier_screening * pierce):
                reachable += rear
        if not reachable:
            reachable = list(screens)
        if shooter.kind in SUBMARINES:
            risk = shooter.side.fleet.sub_risk
            reachable = [t for t in reachable if t.kind == CONVOY
                         or (risk >= MEDIUM_RISK and t.kind not in SCREENS) or risk >= HIGH_RISK]
        return reachable

    def gun_targets(self, shooter: Ship) -> tuple[list[Ship], list[Ship]]:
        """(cibles des canons lourds, cibles des canons légers)."""
        lines = [line for line in self._lines(self.sides[1 - shooter.side.index]) if line]
        heavy = [s for line in lines[:2] for s in line]
        light = list(lines[0]) if lines else []
        if shooter.kind in LINES[2]:
            light = [s for s in light if s.kind not in LINES[2]]
        return heavy, light

    def revealed_subs(self, side: _Side) -> list[Ship]:
        return [s for s in side.present(self.hour)
                if s.kind in SUBMARINES and not s.hidden(self.hour)]

    # --- tirs -----------------------------------------------------------
    def hit_modifiers(self, shooter: Ship, weapon: str) -> float:
        side = shooter.side
        name = {"heavy": "naval_heavy_gun_hit_chance_factor",
                "torpedo": "naval_torpedo_hit_chance_factor"}.get(
                    weapon, "naval_light_gun_hit_chance_factor")
        value = (self.weather("naval_hit_chance", shooter) + side.effects.mod("naval_hit_chance")
                 + shooter.stats.get(name, 0) + side.unit_mod(shooter, name))
        if shooter.kind in CAPITALS or shooter.kind in LINES[2]:
            value += side.screening * (SCREENED.get("naval_hit_chance", 0) + SCREENED.get(name, 0))
        return value

    def damage_factor(self, shooter: Ship, weapon: str) -> float:
        side = shooter.side
        value = side.unit_mod(shooter, "naval_damage_factor")
        value += ac.experience_factor(shooter.group.experience, _XP_DAMAGE) - 1
        value += self.terrain_bonus(shooter, "attack")
        if shooter.kind in (*CAPITALS, *CARRIERS):
            value += side.effects.mod("navy_capital_ship_attack_factor")
        if shooter.kind in SCREENS:
            value += side.effects.mod("navy_screen_attack_factor")
        if shooter.kind in SUBMARINES:
            value += side.effects.mod("navy_submarine_attack_factor")
        if self.night:
            value += side.effects.mod("naval_night_attack")
        if side.has_pride(self.hour):
            value += side.effects.mod("naval_has_potf_in_combat_attack")
        if side.fleet.out_of_fuel:
            value += NO_FUEL_TORPEDO if weapon == "torpedo" else NO_FUEL_ATTACK
        return max(1 + value, 0) * (1 - LOW_POSITION_DAMAGE * side.shortfall())

    def defence_factor(self, target: Ship) -> float:
        """Part des dégâts qui atteint la cible."""
        side = target.side
        value = side.unit_mod(target, "naval_defense_factor")
        value += ac.experience_factor(target.group.experience, _XP_DEFENCE) - 1
        value += self.terrain_bonus(target, "defence")
        if target.kind in (*CAPITALS, *CARRIERS):
            value += side.effects.mod("navy_capital_ship_defence_factor")
        if target.kind in SCREENS:
            value += side.effects.mod("navy_screen_defence_factor")
        if side.has_pride(self.hour):
            value += side.effects.mod("naval_has_potf_in_combat_defense")
        return max(1 - value, 0)

    def fire(self, shooter: Ship, target: Ship, weapon: str) -> list | None:
        """Un tir ; renvoie (cible, PV, organisation, avarie, origine) s'il touche."""
        stat, pierce_stat = {"heavy": ("hg_attack", "hg_armor_piercing"),
                             "torpedo": ("torpedo_attack", None), "depth": ("sub_attack", None),
                             "light": ("lg_attack", "lg_armor_piercing")}[weapon]
        chance = hit_chance(target.profile(self), weapon, self.hit_modifiers(shooter, weapon),
                            shooter.org / shooter.max_org, shooter.crew)
        if not self.rng.chance(chance):
            return None
        damage = shooter.stat(stat) * self.damage_factor(shooter, weapon)
        damage *= 1 + DAMAGE_RANDOMNESS * self.rng.random.uniform(-0.05, 0.95)
        damage *= self.defence_factor(target)
        critical_factor = 1.0
        if weapon == "depth":
            damage *= DEPTH_DAMAGE
        if pierce_stat:
            share, critical_factor = piercing(shooter.stat(pierce_stat), target.stat("armor_value"))
            damage *= share
        if weapon == "torpedo":
            damage *= max(1 - target.stats.get("naval_torpedo_damage_reduction_factor", 0)
                          - target.side.effects.mod("naval_torpedo_damage_reduction_factor"), 0)
        return self._impact(shooter.side, target, damage, damage * TO_ORG, weapon == "torpedo",
                            critical_factor, weapon, shooter)

    def _impact(self, origin: _Side, target: Ship, damage: float, org_damage: float,
                torpedo: bool, critical_factor: float, source: str, shooter: Ship | None = None,
                to_strength: float = TO_STRENGTH) -> list:
        reliability = target.reliability
        if torpedo:
            chance = TORPEDO_CRITICAL * max(
                1 + target.stats.get("naval_torpedo_enemy_critical_chance_factor", 0), 0)
            multiplier = TORPEDO_CRITICAL_DAMAGE
        else:
            chance = BASE_CRITICAL * (1 - reliability) * critical_factor
            multiplier = 1 + (CRITICAL_DAMAGE - 1) * (1 - reliability)
        chance *= max(1 + origin.effects.mod("naval_critical_score_chance_factor"), 0)
        chance *= max(1 + target.side.effects.mod("critical_receive_chance")
                      - (PRIDE if target.pride else 0), 0)
        part, extra_org = None, 0.0
        if self.rng.chance(chance):
            part = self._critical_part(target)
            if part:
                data = PARTS[part]
                damage *= data.get("str_damage_multiplier", 1)
                org_damage *= data.get("org_damage_multiplier", 1)
                extra_org = data.get("org_damage", 0)
            else:                    # critique ordinaire : aucune pièce touchée
                damage *= multiplier
                org_damage *= multiplier
        return [target, damage * to_strength, org_damage, extra_org, part, source, shooter]

    def _critical_part(self, target: Ship) -> str | None:
        chance = (PART_CHANCE / max(target.reliability, 0.01)
                  * CLASSES[target.kind].get("chance_avarie", 1))
        free = {p: n - target.damaged_parts.get(p, 0) for p, n in target.model.parts().items()
                if p in PARTS and n > target.damaged_parts.get(p, 0)}
        if not free or not self.rng.chance(chance):
            return None
        names = list(free)
        return self.rng.weighted_choice(names, [free[p] * PARTS[p].get("chance", 1) for p in names])

    def apply(self, impacts: list[list], origin: _Side) -> None:
        for target, damage, org_damage, extra_org, part, source, shooter in impacts:
            if target.sunk:
                continue
            # intact, un navire ne perd pas d'organisation ; à 0 PV il en perd le maximum
            org_damage = org_damage * (1 - target.health) + extra_org
            real = min(damage, target.strength)
            target.strength -= real
            target.org = max(target.org - org_damage, 0)
            target.crew = max(target.crew - CREW_LOSS * real / target.max_strength, MIN_CREW)
            origin.damage[source] = origin.damage.get(source, 0) + real
            if shooter is not None:
                shooter.damage_dealt += real
            if part:
                target.damaged_parts[part] = target.damaged_parts.get(part, 0) + 1
                self.events.append(f"{target.name} : {PARTS[part]['nom']}.")
            target.org = min(target.org, target.org_limit())
            if target.strength <= 0:
                target.sunk, target.out_at = True, self.hour
                target.crew *= 1 - CREW_LOST_ON_SINK
                for wing in target.wings:      # les avions embarqués sombrent avec lui
                    wing.lost += wing.count
                    wing.count = 0
                self.events.append(f"{target.name} est coulé.")

    def _volleys(self, side: _Side) -> list[list]:
        impacts = []
        enemy = self.sides[1 - side.index]
        subs = self.revealed_subs(enemy)
        torpedo_delay = COOLDOWNS["torpedo"] * max(
            1 + side.effects.mod("naval_torpedo_cooldown_factor"), 0)
        for ship in side.present(self.hour):
            if not self.active(ship) or ship.escape >= 1:
                continue
            heavy, light = self.gun_targets(ship)
            shots = []
            if ship.stat("hg_attack") > 0 and ship.ready["heavy"] <= self.hour:
                shots.append(("heavy", self._pick(ship, heavy)))
            if ship.stat("torpedo_attack") > 0 and ship.ready["torpedo"] <= self.hour:
                shots.append(("torpedo", self._pick(ship, self.torpedo_targets(ship))))
            if ship.ready["light"] <= self.hour:
                options = light if ship.stat("lg_attack") > 0 else []
                target = self._pick(ship, options + (subs if ship.stat("sub_attack") > 0 else []),
                                    light=True)
                if target is not None:
                    shots.append(("depth" if target.kind in SUBMARINES else "light", target))
            for weapon, target in shots:
                if target is None:
                    continue
                key = "light" if weapon == "depth" else weapon
                delay = torpedo_delay if weapon == "torpedo" else COOLDOWNS[key]
                ship.ready[key] = self.hour + max(delay, MIN_COOLDOWN)
                impact = self.fire(ship, target, weapon)
                if impact:
                    impacts.append(impact)
                if weapon == "torpedo" and ship.kind in SUBMARINES:
                    self.reveal(ship, firing=True)
        return impacts

    # --- aviation -------------------------------------------------------
    def sortie_efficiency(self, ship: Ship, fighter: bool = False,
                          experience: int = 1) -> float:
        """Part des avions d'un porte-avions qui décollent à chaque vague. Une
        efficacité supérieure à 100 % ne fait que compenser un pont surchargé."""
        side = ship.side
        mods = side.effects
        value = SORTIE_BASE + mods.mod("sortie_efficiency") + ship.part_modifier("sortie_efficiency")
        value += SCREENED_CARRIER.get("sortie_efficiency", 0) * side.carrier_screening
        if fighter:
            value += (mods.mod("fighter_sortie_efficiency")
                      + ac.experience_factor(experience, _XP_FIGHTERS) - 1)
        traffic = 1 + self.weather("carrier_traffic") + mods.mod("carrier_traffic")
        if self.night:
            traffic += mods.mod("carrier_night_traffic")
        capacity = (ship.stats.get("carrier_size", 0) * PLANES_PER_SIZE
                    + ship.stats.get("submarine_carrier_size", 0) * PLANES_PER_SUB_SIZE)
        deck = deck_efficiency(sum(w.count for w in ship.wings), capacity,
                               mods.mod("carrier_capacity_penalty_reduction"))
        return min(max(value, 0) * deck, 1) * min(max(traffic, 0), 1)

    def _launch(self, side: _Side, embarked: bool, external: bool) -> list[tuple]:
        """[(escadre en vol, groupe d'origine, embarquée)]."""
        flights = []
        escort = side.fleet.offensive_sorties
        launched = []
        if embarked:
            for ship in side.present(self.hour):
                for wing in ship.wings:
                    share = self.sortie_efficiency(ship, wing.fighter, wing.experience)
                    launched.append([wing, wing.count * share, True])
            total = sum(planes for _, planes, _ in launched)
            stacking = max(1 - STACK_PENALTY * max(total - STACK_LIMIT, 0), 0.0)
            for entry in launched:
                entry[1] *= stacking
        if external and side.external:
            strength = sum(s.strength for s in self.sides[1 - side.index].present(self.hour))
            ratio = EXTERNAL_RATIO * (1 + EXTERNAL_PER_DAY * (self.hour // 24))
            limit = max(strength * ratio, EXTERNAL_MIN)
            total = sum(w.count for w in side.external)
            share = min(limit / total, 1) if total else 0
            launched += [[w, w.count * share, False] for w in side.external]
        for wing, planes, own in launched:
            planes = min(self.rng.prob_round(planes), wing.count)
            if planes <= 0:
                continue
            if wing.fighter:
                first = self.rng.prob_round(planes * escort) if own else planes
                parts = [(ac.SUPERIORITY, min(first, planes)),
                         (ac.INTERCEPTION, planes - min(first, planes))]
            else:
                parts = [(ac.NAVAL_STRIKE, n) for n in _split(planes, wing.model.wing_size)]
            for mission, count in parts:
                if count > 0:
                    flights.append((self._wing(side, wing, count, mission, own), wing, own))
        return flights

    def _wing(self, side: _Side, wing: DeckWing, count: int, mission: str, own: bool) -> ac.Wing:
        mods = side.effects
        attack = targeting = agility = strike = 0.0
        if own:
            attack = mods.mod("navy_carrier_air_attack_factor")
            targeting = mods.mod("navy_carrier_air_targetting_factor")
            agility = mods.mod("navy_carrier_air_agility_factor")
        strike += mods.mod("naval_strike_attack_factor")
        targeting += mods.mod("naval_strike_targetting_factor")
        bonus = {"air_attack": attack, "naval_strike_attack": attack + strike,
                 "naval_strike_targetting": targeting, "air_agility": agility}
        return ac.Wing(wing.model, count, mission, wing.experience, effects=mods, bonus=bonus)

    def air_phase(self) -> None:
        delay = [max(CARRIER_STRIKE_HOURS + int(s.effects.mod("carrier_sortie_hours_delay")), 1)
                 for s in self.sides]
        clock = (self.conditions.start_hour + self.hour) % 24
        external = clock % EXTERNAL_STRIKE_HOURS == 4
        flights = [self._launch(side, self.hour % delay[i] == 0, external)
                   for i, side in enumerate(self.sides)]
        if not any(flights):
            return
        air = tuple(ac.AirSide([f for f, _, _ in flights[i]], self.sides[i].fleet.radar, 0.0,
                               effects=self.sides[i].effects) for i in (0, 1))
        if air[0].total() and air[1].total():
            ac.combat(*air, self.rng, self.night, self.conditions.weather, self.hour)
        for i, side in enumerate(self.sides):
            targets = self.sides[1 - i].present(self.hour)
            aa_side = self.sides[1 - i]
            impacts = []
            for flight, wing, own in flights[i]:
                if not flight.fighter:
                    impacts += self.strike(side, aa_side, flight, wing.kamikaze, own, targets)
            for flight, wing, _ in flights[i]:
                wing.count -= min(flight.lost, wing.count)
                wing.lost += flight.lost
            self.apply(impacts, side)

    def strike(self, side: _Side, enemy: _Side, flight: ac.Wing, kamikaze: bool, own: bool,
               targets: list[Ship], port: bool = False) -> list[list]:
        """Attaque d'une escadre : choix du navire, DCA, puis dégâts."""
        efficiency = 1.0
        if not own:                  # les avions venus de terre subissent la météo de la région
            efficiency = min(flight.mission_efficiency() * max(1 + WEATHER[
                self.conditions.weather].get("air_mission_efficiency", 0), 0), 1)
        planes = self.rng.prob_round(flight.count * efficiency * (1 - flight.disrupted))
        targets = [t for t in targets if t.afloat and not t.hidden(self.hour)]
        if planes <= 0 or not targets:
            return []
        aa_factor = 1 - LOW_POSITION_AA * enemy.shortfall()
        weights = []
        for ship in targets:
            aa = ship.stat("anti_air_attack")
            weight = ship.max_strength * AIR_WEIGHTS[ship.kind] * (1 + WEAK_TARGET * (1 - ship.health))
            weights.append(weight * (LOW_AA_TARGET * (LOW_AA_TARGET - aa) if aa < LOW_AA_TARGET else 1))
        target = self.rng.weighted_choice(targets, weights)
        aa = target.stat("anti_air_attack") * aa_factor
        if kamikaze or self.rng.chance(aa_chance(flight.get("air_agility"))):
            share = (aa + KAMIKAZE_AA) * KAMIKAZE_LOSSES if kamikaze else aa
            down = min(self.rng.prob_round(share * AA_KILLS * planes), planes)
            flight.lose(down)
            planes -= down
        if planes <= 0:
            return []
        ratio = min(max(flight.get("naval_strike_targetting") / 10 * AIR_TARGETING, 0), 1)
        weather = WEATHER[self.conditions.weather]
        targeting = 1 + weather.get("air_bombing_targetting", 0)
        if self.night:
            targeting += (WEATHER["night"].get("air_bombing_targetting", 0)
                          * max(1 - side.effects.mod(
                              "air_carrier_night_penalty_reduction_factor"), 0))
        damage = flight.get("naval_strike_attack") * planes * ratio * max(targeting, 0)
        damage *= max(1 + weather.get("naval_strike", 0), 0)
        if own:
            damage *= CARRIER_STRIKE_MULTIPLIER
        if port:
            damage *= 1 + side.effects.mod("port_strike")
        if kamikaze:
            damage *= KAMIKAZE_DAMAGE
        if kamikaze or flight.model.one_use:
            flight.lose(planes)
        own_aa = 0 if target.kind == CONVOY else aa
        damage *= 1 - aa_reduction(own_aa, enemy.fleet_aa(targets) * aa_factor)
        if damage <= 0:
            return []
        return [self._impact(side, target, damage, damage * AIR_TO_ORG, True, 1.0,
                             "avions", to_strength=1.0)]

    # --- retraite -------------------------------------------------------
    def _retreat(self, side: _Side) -> None:
        if self.hour < MIN_DURATION:
            return
        enemy, fleet, mods = self.sides[1 - side.index], side.fleet, side.effects
        chance = RETREAT_CHANCE * max(
            1 + mods.mod("naval_retreat_chance", "naval_retreat_chance_after_initial_combat")
            + enemy.effects.mod("naval_enemy_retreat_chance"), 0)
        general = fleet.withdraw_at and self.hour >= fleet.withdraw_at
        for ship in side.present(self.hour):
            if not ship.escaping:
                limit = fleet.retreat * (CAPITAL_RETREAT if ship.kind in (*CAPITALS, *CARRIERS) else 1)
                if (general or ship.kind == CONVOY or ship.health < limit) and self.rng.chance(
                        chance * max(1 + ship.part_modifier("naval_retreat_chance"), 0)):
                    ship.escaping = True
                    if ship.kind != CONVOY:
                        self.events.append(f"{ship.name} bat en retraite.")
            if ship.escaping:
                ship.escape += self.escape_speed(ship)
                if ship.escape >= 1:
                    ship.out_at = self.hour
                    self.events.append(f"{ship.name} s'échappe.")

    def escape_speed(self, ship: Ship) -> float:
        side = ship.side
        base = ESCAPE_BASE
        if ship.kind in SUBMARINES:
            base = ESCAPE_HIDDEN_SUB if ship.hidden(self.hour) else ESCAPE_SUB
        value = base + ESCAPE_SPEED * ship.speed(self) / 100
        value += min(ESCAPE_PER_DAY * (self.hour // 24), MAX_ESCAPE_DAYS)
        names = ["naval_retreat_speed", "naval_retreat_speed_after_initial_combat"]
        if ship.kind == CONVOY:
            names.append("convoy_retreat_speed")
        if ship.kind in SUBMARINES:
            names.append("sub_retreat_speed")
        bonus = side.effects.mod(*names) + self.weather("naval_retreat_speed")
        if ship.kind in CAPITALS or ship.kind in LINES[2]:
            bonus += SCREENED.get("naval_retreat_speed", 0) * side.screening
        if ship.kind in LINES[2]:
            bonus += SCREENED_CARRIER.get("naval_retreat_speed", 0) * side.carrier_screening
        value *= max(1 + bonus, 0)
        return value / 24 if self.escape_unit == "day" else value

    # --- déroulement ----------------------------------------------------
    def step(self) -> HourReport:
        self.events = []
        self.update_positions()
        for side in self.sides:
            for ship in side.present(self.hour):
                if ship.kind in SUBMARINES:
                    self.reveal(ship)
        self.air_phase()
        volleys = [self._volleys(side) for side in self.sides]
        for side, impacts in zip(self.sides, volleys):
            self.apply(impacts, side)
        for side in self.sides:
            self._retreat(side)
        report = HourReport(
            self.hour, self.night, tuple(s.positioning for s in self.sides),
            tuple(s.screening for s in self.sides), tuple(s.carrier_screening for s in self.sides),
            tuple(sum(x.strength for x in s.ships if x.afloat) / t
                  for s, t in zip(self.sides, self.total)),
            tuple(sum(1 for x in s.ships if x.afloat) for s in self.sides), self.events)
        self.reports.append(report)
        self.hour += 1
        return report

    def finished(self) -> bool:
        return (any(not any(s.afloat for s in side.ships) for side in self.sides)
                or self.hour >= min(self.conditions.max_days * 24, MAX_HOURS))

    def run(self) -> NavalResult:
        while not self.finished():
            self.step()
        left = [any(s.afloat for s in side.ships) for side in self.sides]
        winner = left.index(True) if left.count(True) == 1 else None
        return NavalResult(self.hour, winner, self.sides, self.reports)


def _split(planes: int, size: int) -> list[int]:
    """Une cible par escadrille : on vole par groupes de ``size`` avions au plus."""
    full, rest = divmod(planes, size)
    return [size] * full + ([rest] if rest else [])


# ----------------------------------------------------------- frappe sur port

def port_strike(strikers: Fleet, port: Fleet, days: int, state_aa: float = 0.0,
                weather: str = "clear", seed: int | None = None) -> NavalResult:
    """Frappes sur les navires au port : une attaque toutes les 16 heures.

    Les chasseurs de ``port.external`` défendent la zone ; la DCA des États
    s'ajoute à celle des navires.
    """
    battle = NavalBattle(strikers, port, Conditions(weather=weather, start_hour=8), seed)
    side, enemy = battle.sides
    for step in range(days * 24 // PORT_STRIKE_HOURS):
        battle.hour, battle.events = step * PORT_STRIKE_HOURS, []
        targets = [s for s in enemy.ships if s.afloat]
        if not targets:
            break
        for ship in targets:
            ship.revealed_until = battle.hour + 1
        limit = max(PORT_RATIO * sum(s.strength for s in targets), EXTERNAL_MIN)
        bombers = [w for w in side.external if not w.fighter]
        total = sum(w.count for w in bombers)
        share = min(limit / total, 1) if total else 0
        flights = []
        for wing in side.external:
            planes = wing.count if wing.fighter else battle.rng.prob_round(wing.count * share)
            mission = ac.SUPERIORITY if wing.fighter else ac.PORT_STRIKE
            for count in ([planes] if wing.fighter else _split(planes, wing.model.wing_size)):
                if count > 0:
                    flights.append((battle._wing(side, wing, count, mission, False), wing))
        defenders = [(battle._wing(enemy, w, w.count, ac.INTERCEPTION, False), w)
                     for w in enemy.external if w.fighter and w.count > 0]
        attack = ac.AirSide([f for f, _ in flights], side.fleet.radar, 0.0,
                           effects=side.effects)
        defence = ac.AirSide([f for f, _ in defenders], enemy.fleet.radar, 1.0, state_aa,
                            enemy.effects)
        ac.combat(attack, defence, battle.rng, battle.night, weather, battle.hour)
        impacts = []
        for flight, wing in flights:
            if not flight.fighter:
                impacts += battle.strike(side, enemy, flight, wing.kamikaze, False, targets, True)
        for flight, wing in flights + defenders:
            wing.count -= min(flight.lost, wing.count)
            wing.lost += flight.lost
        battle.apply(impacts, side)
        battle.reports.append(HourReport(
            battle.hour, battle.night, (1.0, 1.0), (0.0, 0.0), (0.0, 0.0),
            tuple(sum(x.strength for x in s.ships if x.afloat) / t
                  for s, t in zip(battle.sides, battle.total)),
            tuple(sum(1 for x in s.ships if x.afloat) for s in battle.sides), battle.events))
    battle.hour = days * 24
    return NavalResult(battle.hour, None, battle.sides, battle.reports)


# ------------------------------------------------------------ statistiques

@dataclass
class NavalOdds:
    battles: int
    wins: tuple[float, float]
    sunk: tuple[float, float]
    cost: tuple[float, float]
    planes: tuple[float, float]
    hours: float


def odds(run, battles: int, seed: int | None = None) -> NavalOdds:
    """Moyennes sur ``battles`` combats ; ``run(graine)`` en joue un."""
    results = [run(None if seed is None else seed + i) for i in range(battles)]

    def mean(values) -> float:
        return sum(values) / battles
    return NavalOdds(
        battles, tuple(mean(r.winner == i for r in results) for i in (0, 1)),
        tuple(mean(len(r.sunk(i)) for r in results) for i in (0, 1)),
        tuple(mean(r.cost_lost(i) for r in results) for i in (0, 1)),
        tuple(mean(r.planes_lost(i) for r in results) for i in (0, 1)),
        mean(r.hours for r in results))
