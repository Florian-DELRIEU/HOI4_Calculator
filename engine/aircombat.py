"""Combat aérien d'une zone : un « combat » toutes les 8 heures.

Constantes de ``common/defines/00_defines.lua`` (NAir, 1.20.2.1) ; formules du
wiki officiel « Air combat ». Deux points ne sont donnés par aucune des deux
sources et sont des **approximations** :

* le passage des dégâts au nombre d'avions abattus (``air_damage_scale``) ;
* la part des bombardiers désorganisés (formule tronquée sur le wiki).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from engine.air import PLANES
from engine.rng import CombatRNG
from engine.settings import SETTINGS

COMBAT_DAMAGE_STATS_MULTIPLIER = 0.2
BETTER_AGILITY_REDUCTION = 0.45
BETTER_SPEED_INCREASE = 0.65
TOP_SPEED_BONUS = 0.025
MAX_AGILITY_DIFF = 4.0
MAX_SPEED_DIFF = 3.5
MAX_SPEED_STAT = 800
MULTIPLANE_CAP = 3.0
CARRIER_DAMAGE_SCALE = 5
DISRUPTION_FACTOR = 4.0
DISRUPTION_FACTOR_CARRIER = 6.0
ESCORT_FACTOR = 2.0
DETECT_FROM_OCCUPATION = 0.10
DETECT_FROM_RADARS = 0.5
DETECT_FROM_AIRCRAFT = 0.8
DETECT_EFFECTIVE_COUNT = 3000
DETECT_FROM_NIGHT = -0.5
COMBAT_HOURS = 8

FIGHTER, BOMBER = "fighter", "bomber"


@dataclass
class Wing:
    plane: str
    count: int
    mission: str = FIGHTER          # "fighter" (chasse / escorte) ou "bomber"
    lost: int = 0

    @property
    def stats(self) -> dict:
        return PLANES[self.plane]


@dataclass
class AirSide:
    wings: list[Wing] = field(default_factory=list)
    radar: float = 0.0              # couverture radar, 0..1
    occupation: float = 1.0         # part de la zone contrôlée, 0..1

    def planes(self, mission: str | None = None) -> list[Wing]:
        return [w for w in self.wings if w.count > 0 and mission in (None, w.mission)]

    def total(self, mission: str | None = None) -> int:
        return sum(w.count for w in self.planes(mission))

    def superiority(self) -> float:
        return sum(w.count * w.stats["air_superiority"] for w in self.planes(FIGHTER))


def detection(side: AirSide, night: bool = False) -> float:
    """Chance pour ``side`` de détecter les avions adverses (0..1)."""
    effective = side.total(FIGHTER) + 0.5 * side.total(BOMBER)
    value = (DETECT_FROM_OCCUPATION * side.occupation
             + DETECT_FROM_RADARS * side.radar
             + DETECT_FROM_AIRCRAFT * min(effective / DETECT_EFFECTIVE_COUNT, 1.0))
    if night:
        value *= 1.0 + DETECT_FROM_NIGHT
    return max(0.0, min(value, 1.0))


def raw_damage(count: float, attacker: dict, defender: dict) -> float:
    """Dégâts avant conversion en avions abattus."""
    base = count * attacker["air_attack"] * COMBAT_DAMAGE_STATS_MULTIPLIER
    agility = defender["air_agility"] / max(attacker["air_agility"], 1)
    mitigation = base * BETTER_AGILITY_REDUCTION * max(min(agility, MAX_AGILITY_DIFF) - 1, 0)
    speed = attacker["maximum_speed"] / max(defender["maximum_speed"], 1)
    bonus = base * BETTER_SPEED_INCREASE * max(min(speed, MAX_SPEED_DIFF) - 1, 0)
    if attacker["maximum_speed"] > defender["maximum_speed"]:
        bonus += base * TOP_SPEED_BONUS * min(attacker["maximum_speed"], MAX_SPEED_STAT) / 100
    damage = max(base - mitigation + bonus, 0.0)
    if attacker["carrier"] and defender["carrier"]:
        damage *= CARRIER_DAMAGE_SCALE
    return damage


def disruption(fighters: list[Wing], bombers: list[Wing], detect: float) -> float:
    total = 0.0
    for wing in fighters:
        factor = DISRUPTION_FACTOR
        if wing.stats["carrier"] and bombers and all(b.stats["carrier"] for b in bombers):
            factor = DISRUPTION_FACTOR_CARRIER
        speed = min(wing.stats["maximum_speed"], MAX_SPEED_STAT) / MAX_SPEED_STAT
        total += wing.count * speed * detect * factor
    return total


def escorted_disruption(value: float, escorts: list[Wing], detect: float) -> float:
    """Désorganisation restante après l'action des chasseurs d'escorte."""
    if value <= 0:
        return 0.0
    cover = 0.0
    for wing in escorts:
        s = wing.stats
        cover += (ESCORT_FACTOR * wing.count
                  * (1 + min(s["maximum_speed"], MAX_SPEED_STAT) / MAX_SPEED_STAT)
                  * (1 + s["air_agility"] / 100) * (1 + s["air_attack"] / 100)
                  * (1 + detect))
    return value * max(1.0 - cover / value, 0.0)


def disrupted_fraction(value: float, bombers: list[Wing]) -> float:
    """Approximation : racine de la désorganisation rapportée à la résistance."""
    resistance = 0.0
    for wing in bombers:
        s = wing.stats
        resistance += (10 * wing.count * (1 + s["air_defence"] / 200)
                       * (1 + s["air_attack"] / 200)
                       * (1 + min(s["maximum_speed"], MAX_SPEED_STAT) / MAX_SPEED_STAT))
    return min(math.sqrt(value / resistance), 1.0) if resistance else 0.0


def _volley(shooters: AirSide, targets: AirSide, detect: float) -> dict[int, float]:
    """Dégâts infligés par ``shooters`` à chaque escadre de ``targets``."""
    wings = targets.planes()
    total_targets = sum(w.count for w in wings)
    damage: dict[int, float] = {}
    if not total_targets or detect <= 0:
        return damage
    # au plus 3 avions qui tirent par avion adverse détecté
    firing = [w for w in shooters.planes() if w.stats["air_attack"] > 0]
    total_firing = sum(w.count for w in firing)
    if not total_firing:
        return damage
    ratio = min(MULTIPLANE_CAP * total_targets * detect / total_firing, 1.0)
    for shooter in firing:
        for target in wings:
            count = shooter.count * ratio * target.count / total_targets
            value = (raw_damage(count, shooter.stats, target.stats)
                     * SETTINGS.air_damage_scale / max(target.stats["air_defence"], 1))
            damage[id(target)] = damage.get(id(target), 0.0) + value
    return damage


@dataclass
class AirReport:
    combats: int = 0
    disrupted: list[float] = field(default_factory=lambda: [0.0, 0.0])
    detection: list[float] = field(default_factory=lambda: [0.0, 0.0])


def simulate(a: AirSide, b: AirSide, hours: int, night: bool = False,
             seed: int | None = None) -> AirReport:
    """Déroule les combats d'une période ; les effectifs sont modifiés sur place."""
    rng = CombatRNG(seed)
    report = AirReport()
    sides = (a, b)
    for _ in range(hours // COMBAT_HOURS):
        if not a.total() or not b.total():
            break
        report.combats += 1
        detect = [detection(a, night), detection(b, night)]
        report.detection = detect
        for i, side in enumerate(sides):
            other = sides[1 - i]
            bombers = other.planes(BOMBER)
            value = disruption(side.planes(FIGHTER), bombers, detect[i])
            value = escorted_disruption(value, other.planes(FIGHTER), detect[1 - i])
            share = disrupted_fraction(value, bombers)
            report.disrupted[1 - i] += share * sum(w.count for w in bombers)
        # tirs simultanés, puis pertes
        volleys = [(_volley(a, b, detect[0]), b), (_volley(b, a, detect[1]), a)]
        for damage, side in volleys:
            for wing in side.planes():
                losses = min(rng.prob_round(damage.get(id(wing), 0.0)), wing.count)
                wing.count -= losses
                wing.lost += losses
    return report
