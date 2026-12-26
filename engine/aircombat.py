"""Combat aérien d'une région : un « combat » toutes les 8 heures.

Constantes NAir du jeu et du mod (``engine/defines.py``), effets de la
météo de ``common/modifiers`` et formules du wiki officiel (« Air combat »).
Chaque combat enchaîne la détection, les tirs, la désorganisation des
bombardiers, l'escorte, puis les pertes.

Points que ni les fichiers ni le wiki ne précisent :

* l'expérience : le jeu donne le bonus du plus haut niveau et le malus du plus
  bas ; les niveaux intermédiaires sont répartis comme pour les divisions ;
* de nuit, la réduction du malus d'attaque par le radar et l'expérience ;
* les accidents (pertes hors combat) ne sont pas simulés.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from engine.air import PLANES, UNITS
from engine.defines import AIR
from engine.designer import Design
from engine.effects import Effects
from engine.gamedata import AIR_LEVELS, BONUS, REGION_WEATHER
from engine.rng import CombatRNG

COMBAT_HOURS = 2 * AIR["HOURS_DELAY_AFTER_EACH_COMBAT"]      # aller et retour
DAMAGE_STATS_MULTIPLIER = AIR["COMBAT_DAMAGE_STATS_MULTILPIER"]
BETTER_AGILITY_REDUCTION = AIR["COMBAT_BETTER_AGILITY_DAMAGE_REDUCTION"]
BETTER_SPEED_INCREASE = AIR["COMBAT_BETTER_SPEED_DAMAGE_INCREASE"]
TOP_SPEED_BONUS = AIR["TOP_SPEED_DAMAGE_BONUS_FACTOR"]
MAX_AGILITY_RATIO = AIR["BIGGEST_AGILITY_FACTOR_DIFF"]
MAX_SPEED_RATIO = AIR["BIGGEST_SPEED_FACTOR_DIFF"]
MAX_SPEED_STAT = AIR["AIR_WING_MAX_STATS_SPEED"]
MAX_ATTACK_STAT = AIR["AIR_WING_MAX_STATS_ATTACK"]
MAX_DEFENCE_STAT = AIR["AIR_WING_MAX_STATS_DEFENCE"]
MAX_AGILITY_STAT = AIR["AIR_WING_MAX_STATS_AGILITY"]
DAMAGE_TO_PLANES = 0.01
MIN_DAMAGE = 0.001
DAMAGE_SCALE = AIR["COMBAT_DAMAGE_SCALE"]
CARRIER_DAMAGE_SCALE = AIR["COMBAT_DAMAGE_SCALE_CARRIER"]
MULTIPLANE_CAP = AIR["COMBAT_MULTIPLANE_CAP"]
DISRUPTION_FACTOR = AIR["DISRUPTION_FACTOR"]
DISRUPTION_FACTOR_CARRIER = AIR["DISRUPTION_FACTOR_CARRIER"]
ESCORT_FACTOR = AIR["ESCORT_FACTOR"]
_DEFENCE = AIR["DISRUPTION_DEFENCE_DEFENCE_FACTOR"]
_ATTACK = AIR["DISRUPTION_DEFENCE_ATTACK_FACTOR"]
DETECT_OCCUPATION = AIR["DETECT_CHANCE_FROM_OCCUPATION"]
DETECT_RADARS = AIR["DETECT_CHANCE_FROM_RADARS"]
DETECT_AIRCRAFT = AIR["DETECT_CHANCE_FROM_AIRCRAFTS"]
DETECT_EFFECTIVE_COUNT = AIR["DETECT_CHANCE_FROM_AIRCRAFTS_EFFECTIVE_COUNT"]
DETECT_NIGHT = AIR["DETECT_CHANCE_FROM_NIGHT"]
NON_FIGHTER_DETECTION = 1 + AIR["NO_SEARCH_MISSION_DETECT_FACTOR"]
STATE_AA_CHANCE = AIR["ANTI_AIR_PLANE_DAMAGE_CHANCE"]
STATE_AA_DAMAGE = AIR["ANTI_AIR_PLANE_DAMAGE_FACTOR"]
STATE_AA_MAX_LEVEL = 5

SUPERIORITY, INTERCEPTION, CAS = "air_superiority", "interception", "cas"
STRATEGIC, NAVAL_STRIKE, PORT_STRIKE = "strategic_bomber", "naval_bomber", "port_strike"
LOGISTICS = "attack_logistics"
MISSIONS = {
    SUPERIORITY: "Supériorité / escorte", INTERCEPTION: "Interception",
    CAS: "Appui au sol", STRATEGIC: "Bombardement stratégique",
    NAVAL_STRIKE: "Frappe navale", PORT_STRIKE: "Frappe sur port",
    LOGISTICS: "Frappe logistique",
}
FIGHTER_MISSIONS = (SUPERIORITY, INTERCEPTION)
STATE_AA_MISSIONS = (STRATEGIC, PORT_STRIKE, LOGISTICS)
VISIBILITY = {CAS: 2.0, PORT_STRIKE: 10.0}
# bonus de doctrine propres à une mission : ils améliorent les statistiques de
# l'avion et non la part d'avions engagés (wiki « Air missions ») ; celui de
# l'escorte (``air_escort_efficiency``) n'a aucun effet en jeu
MISSION_EFFICIENCY = {
    SUPERIORITY: "air_superiority_efficiency", INTERCEPTION: "air_intercept_efficiency",
    CAS: "air_cas_efficiency", NAVAL_STRIKE: "air_nav_efficiency",
    PORT_STRIKE: "air_nav_efficiency",
}
MISSION_STATS = ("air_agility", "air_attack", "air_defence", "naval_strike_attack")

EXPERIENCE_LEVELS = tuple(f"Niveau {i}" for i in range(1, AIR_LEVELS + 1))
NEUTRAL_LEVEL = 1                    # rang du niveau sans bonus ni malus


def bounds(kind: str, name: str) -> tuple[float, float]:
    """(malus du plus bas niveau, bonus du plus haut) d'un modificateur."""
    return BONUS[f"{kind}_min"].get(name, 0.0), BONUS[f"{kind}_max"].get(name, 0.0)


_XP_ATTACK = bounds("pilotes", "air_attack_factor")
_XP_AGILITY = bounds("pilotes", "air_agility_factor")
_XP_NIGHT = bounds("pilotes", "air_night_penalty")


def experience_factor(level: int, limits: tuple[float, float]) -> float:
    """Le malus vaut au premier niveau ; le bonus monte ensuite régulièrement."""
    malus, bonus = limits
    top = len(EXPERIENCE_LEVELS) - 1
    return 1.0 + (malus if level < NEUTRAL_LEVEL else
                  bonus * (min(level, top) - NEUTRAL_LEVEL) / (top - NEUTRAL_LEVEL))


@dataclass
class PlaneModel:
    """Avion générique du jeu, conception du joueur ou avion aux stats manuelles."""
    name: str
    role: str
    carrier: bool = False
    base: dict = field(default_factory=dict)
    design: Design | None = None

    def stats(self, mission: str | None = None) -> dict:
        return self.design.stats(mission) if self.design else self.base

    @property
    def archetype(self) -> str:
        """Famille d'équipement : elle fixe l'escadrille et les bonus reçus."""
        if self.design is None:
            return self.base["archetype"]
        return self.design.equipment_archetype()

    @property
    def wing_size(self) -> int:
        """Appareils d'une escadrille (elle attaque un seul navire à la fois)."""
        unit = UNITS.get(self.archetype, {})
        return int(unit.get("embarquee" if self.carrier else "escadre", 24))

    def missions(self) -> tuple[str, ...]:
        possible = self.design.missions() if self.design else self.base["missions"]
        return tuple(m for m in MISSIONS if m in possible)

    @property
    def one_use(self) -> bool:
        """Drone suicide : perdu dès qu'il remplit sa mission."""
        return self.design is None and bool(self.base.get("usage_unique"))

    def categories(self) -> tuple[str, ...]:
        """Noms sous lesquels une doctrine vise cette escadrille."""
        unit = UNITS.get(self.archetype, {})
        return (unit.get("unite", ""), *unit.get("categories", ()))

    @classmethod
    def generic(cls, plane_id: str) -> "PlaneModel":
        data = PLANES[plane_id]
        return cls(data["nom"], data["role"], data["carrier"], data)

    @classmethod
    def from_design(cls, design: Design) -> "PlaneModel":
        return cls(design.name, design.kind, design.carrier, design=design)

    @classmethod
    def from_dict(cls, data: dict) -> "PlaneModel":
        """Conception enregistrée ou, sans cellule, avion aux stats manuelles."""
        if "cellule" in data:
            return cls.from_design(Design.from_dict(data))
        return cls(data["nom"], data["role"], bool(data.get("carrier")), data)


@dataclass
class Wing:
    model: PlaneModel
    count: int
    mission: str = SUPERIORITY
    experience: int = 1
    efficiency: float = 1.0          # efficacité de mission (portée, base, carburant…)
    lost: int = 0
    disrupted: float = 0.0           # part désorganisée au dernier combat
    effects: Effects = field(default_factory=Effects, repr=False)   # doctrine du camp
    bonus: dict = field(default_factory=dict)                       # statistique -> +x

    def __post_init__(self):
        self.refresh()

    def refresh(self) -> None:
        stats = dict(self.model.stats(self.mission))
        for key, value in self.effects.unit_stats(self.model.categories()).items():
            if key in stats and isinstance(value, (int, float)):
                stats[key] *= 1 + value
        for key, value in self.effects.equipment_stats([self.model.archetype]).items():
            if key in stats:
                stats[key] *= 1 + value
        stats["air_defence"] = (stats.get("air_defence", 0)
                                * (1 + self.effects.mod("air_defence_factor")))
        if self.model.role == "strategic_bomber":
            for key, name in (("air_bombing", "air_strategic_bomber_bombing_factor"),
                              ("air_defence", "air_strategic_bomber_defence_factor")):
                stats[key] = stats.get(key, 0) * (1 + self.effects.mod(name))
        for key, value in self.bonus.items():
            stats[key] = stats.get(key, 0) * (1 + value)
        stats["air_attack"] = (stats.get("air_attack", 0)
                               * experience_factor(self.experience, _XP_ATTACK))
        stats["air_agility"] = max(stats.get("air_agility", 0)
                                   * experience_factor(self.experience, _XP_AGILITY), 0)
        doctrine = self.effects.mod(MISSION_EFFICIENCY.get(self.mission, ""))
        for key in MISSION_STATS:
            if key in stats:
                stats[key] *= 1 + doctrine
        self.stats = stats

    def mission_efficiency(self) -> float:
        """Part des avions qui remplissent la mission, bonus général compris."""
        return self.efficiency * (1 + self.effects.mod("air_mission_efficiency"))

    @property
    def fighter(self) -> bool:
        return self.mission in FIGHTER_MISSIONS

    def get(self, stat: str) -> float:
        return self.stats.get(stat, 0.0)

    def lose(self, planes: int) -> int:
        planes = min(max(planes, 0), self.count)
        self.count -= planes
        self.lost += planes
        return planes


@dataclass
class AirSide:
    wings: list[Wing] = field(default_factory=list)
    radar: float = 0.0               # couverture radar de la région, 0..1
    occupation: float = 1.0          # part de la région contrôlée, 0..1
    state_aa: float = 0.0            # niveau moyen de DCA des États, 0..5
    effects: Effects = field(default_factory=Effects)   # doctrine aérienne

    def __post_init__(self):
        for wing in self.wings:
            wing.effects = self.effects
            wing.refresh()

    def weather(self, weather: str, key: str) -> float:
        """Effet de la météo, malus réduit par la doctrine."""
        value = weather_modifier(weather, key)
        name = "air_night_penalty" if weather == "night" else "air_weather_penalty"
        return value * max(1 + self.effects.mod(name), 0) if value < 0 else value

    def flying(self) -> list[Wing]:
        return [w for w in self.wings if w.count > 0]

    def total(self) -> int:
        return sum(w.count for w in self.wings)

    def superiority(self) -> float:
        """Points de supériorité aérienne ; l'interception n'y contribue pas."""
        return sum(w.count * w.mission_efficiency() * w.get("air_superiority") for w in self.flying()
                   if w.mission != INTERCEPTION)


def night_attack_factor(wing: Wing) -> float:
    """Attaque aérienne de nuit : −50 %, malus réduit par le radar air-air
    (``night_penalty``) et l'expérience. Le cumul de ces deux réductions est
    supposé additif."""
    experience = experience_factor(wing.experience, _XP_NIGHT) - 1.0
    doctrine = wing.effects.mod("air_night_penalty")
    if wing.model.role == "strategic_bomber":
        doctrine += wing.effects.mod("air_strategic_bomber_night_penalty")
    relief = max(1.0 + wing.get("night_penalty") + experience + doctrine, 0.0)
    return max(1.0 + weather_modifier("night", "air_attack_factor") * relief, 0.0)


def weather_modifier(weather: str, key: str) -> float:
    return REGION_WEATHER.get(weather, {}).get(key, 0.0)


def detection(side: AirSide, night: bool = False, weather: str = "clear") -> float:
    """Part des avions adverses que ``side`` détecte (0..1)."""
    bonus = {SUPERIORITY: 1 + side.effects.mod("air_superiority_detect_factor"),
             INTERCEPTION: 1 + side.effects.mod("air_interception_detect_factor")}
    aircraft = sum(w.count * w.mission_efficiency() * bonus.get(w.mission, NON_FIGHTER_DETECTION)
                   for w in side.flying())
    value = (DETECT_OCCUPATION * side.occupation + DETECT_RADARS * side.radar
             + DETECT_AIRCRAFT * min(aircraft / DETECT_EFFECTIVE_COUNT, 1.0))
    if night:
        value *= 1.0 + DETECT_NIGHT
    value *= 1.0 + side.weather(weather, "air_detection")
    return max(0.0, min(value, 1.0))


def planes_destroyed(attackers: float, attacker: Wing, defender: Wing,
                     night: bool = False) -> float:
    """Avions abattus (nombre décimal) par ``attackers`` appareils."""
    if attackers <= 0:
        return 0.0
    defence = defender.get("air_defence")
    if defence <= 0:
        return float(defender.count)   # sans défense, tout est détruit
    base = attackers * attacker.get("air_attack") * DAMAGE_STATS_MULTIPLIER
    if night:
        base *= night_attack_factor(attacker)
    if base <= 0:
        return 0.0
    agility = defender.get("air_agility") / max(attacker.get("air_agility"), 0.01)
    mitigation = round(base * BETTER_AGILITY_REDUCTION
                       * max(min(agility, MAX_AGILITY_RATIO) - 1, 0))
    speed_a, speed_d = attacker.get("maximum_speed"), defender.get("maximum_speed")
    bonus = round(base * BETTER_SPEED_INCREASE
                  * max(min(speed_a / max(speed_d, 1), MAX_SPEED_RATIO) - 1, 0))
    if speed_a > speed_d:
        bonus += round(base * TOP_SPEED_BONUS * min(speed_a, MAX_SPEED_STAT) / 100)
    carrier = attacker.model.carrier and defender.model.carrier
    scale = CARRIER_DAMAGE_SCALE if carrier else DAMAGE_SCALE
    return max((base - mitigation + bonus) * DAMAGE_TO_PLANES * scale / defence, MIN_DAMAGE)


def disruption(attackers: float, attacker: Wing, defender: Wing, detect: float) -> float:
    carrier = attacker.model.carrier and defender.model.carrier
    return (attackers * (1 + attacker.get("maximum_speed") / MAX_SPEED_STAT) * (1 + detect)
            * (DISRUPTION_FACTOR_CARRIER if carrier else DISRUPTION_FACTOR))


def escort_cover(escorts: float, escort: Wing, detect: float) -> float:
    """Désorganisation annulée par ``escorts`` appareils d'escorte."""
    return (ESCORT_FACTOR * escorts * (1 + escort.get("maximum_speed") / MAX_SPEED_STAT)
            * (1 + escort.get("air_agility") / MAX_AGILITY_STAT)
            * (1 + escort.get("air_attack") / MAX_ATTACK_STAT)
            * (1 + detect))


def disrupted_share(value: float, wing: Wing) -> float:
    """Part des avions de ``wing`` qui ne peuvent plus remplir leur mission."""
    if value <= 0 or wing.count <= 0:
        return 0.0
    resistance = (10 * wing.count * (1 + _DEFENCE * wing.get("air_defence") / MAX_DEFENCE_STAT)
                  * (1 + _ATTACK * wing.get("air_attack") / MAX_ATTACK_STAT)
                  * (1 + wing.get("maximum_speed") / MAX_SPEED_STAT))
    return min(math.sqrt(value / resistance), 1.0)


@dataclass
class _Phase:
    damage: dict[int, float] = field(default_factory=dict)
    disruption: dict[int, float] = field(default_factory=dict)
    engaged: dict[int, float] = field(default_factory=dict)


def _attack(side: AirSide, enemy: AirSide, detect: float, efficiency: float,
            night: bool) -> _Phase:
    """Sorties de ``side`` contre toutes les escadres adverses."""
    phase = _Phase()
    targets = enemy.flying()
    bombers = [w for w in targets if not w.fighter]
    escorted = bool(bombers) and any(w.mission == SUPERIORITY for w in targets)
    # une interception ne décolle que si des bombardiers sont en vol en face
    if not any(not w.fighter for w in side.flying()):
        targets = [w for w in targets if w.mission != INTERCEPTION]
    visible = {}
    for wing in targets:
        factor = VISIBILITY.get(wing.mission, 1.0)
        if wing.mission == STRATEGIC:
            factor *= max(1 + enemy.effects.mod("strategic_bomb_visibility"), 0)
        share = min(detect * factor, 1.0)
        if escorted and wing.mission == SUPERIORITY:
            share = 1.0              # les chasseurs d'escorte sont tous visibles
        visible[id(wing)] = wing.count * share
    total = sum(visible.values())
    if total <= 0:
        return phase
    remaining = MULTIPLANE_CAP * total
    ordered = sorted(side.flying(), reverse=True,
                     key=lambda w: (w.get("air_attack"), w.get("air_agility")))
    for wing in ordered:
        if wing.mission == INTERCEPTION and not bombers:
            continue
        planes = min(wing.count * min(wing.mission_efficiency() * efficiency, 1.0), remaining)
        if planes <= 0:
            continue
        remaining -= planes
        phase.engaged[id(wing)] = planes
        for target in targets:
            part = planes * visible[id(target)] / total
            key = id(target)
            phase.damage[key] = (phase.damage.get(key, 0)
                                 + planes_destroyed(part, wing, target, night))
            if wing.fighter and not target.fighter:
                phase.disruption[key] = (phase.disruption.get(key, 0)
                                         + disruption(part, wing, target, detect))
    return phase


def state_anti_air(wing: Wing, enemy: AirSide, rng: CombatRNG) -> int:
    """Pertes d'une escadre face à la DCA des États."""
    factor = min(enemy.state_aa, STATE_AA_MAX_LEVEL) / STATE_AA_MAX_LEVEL
    chance = (STATE_AA_CHANCE * factor
              * (1 + enemy.effects.mod("static_anti_air_hit_chance_factor")))
    roll = rng.random.random()
    if chance <= 0 or roll >= chance or wing.count <= 0:
        return 0
    damage = (STATE_AA_DAMAGE * factor
              * (1 + enemy.effects.mod("static_anti_air_damage_factor")) * wing.count * roll
              / (chance * max(wing.get("air_defence"), 0.01)))
    return wing.lose(max(rng.prob_round(damage), 1))


@dataclass
class CombatResult:
    hour: int
    night: bool
    detection: tuple[float, float]
    losses: tuple[int, int]
    state_aa_losses: tuple[int, int]
    effective: tuple[dict, dict]     # mission -> avions qui l'ont remplie


def combat(a: AirSide, b: AirSide, rng: CombatRNG, night: bool = False,
           weather: str = "clear", hour: int = 0) -> CombatResult:
    """Un combat complet ; les effectifs sont modifiés sur place."""
    sides = (a, b)
    detect = (detection(a, night, weather), detection(b, night, weather))
    efficiency = [1.0 + s.weather(weather, "air_mission_efficiency") for s in sides]
    phases = (_attack(a, b, detect[0], efficiency[0], night),
              _attack(b, a, detect[1], efficiency[1], night))
    targeting = [1.0 + s.weather(weather, "air_bombing_targetting")
                 + (s.weather("night", "air_bombing_targetting") if night else 0) for s in sides]
    losses, aa_losses, effective = [0, 0], [0, 0], ({}, {})
    for i, side in enumerate(sides):
        received = phases[1 - i]
        # l'escorte annule une part de la désorganisation subie
        cover = sum(escort_cover(phases[i].engaged.get(id(w), 0.0), w, detect[i])
                    for w in side.flying() if w.mission == SUPERIORITY)
        total = sum(received.disruption.values())
        kept = max(1.0 - cover / total, 0.0) if total else 0.0
        for wing in side.flying():
            wing.disrupted = disrupted_share(received.disruption.get(id(wing), 0.0) * kept, wing)
            losses[i] += wing.lose(rng.prob_round(received.damage.get(id(wing), 0.0)))
        for wing in side.flying():
            if wing.fighter:
                continue
            if wing.mission in STATE_AA_MISSIONS:
                aa_losses[i] += state_anti_air(wing, sides[1 - i], rng)
            planes = (wing.count * min(wing.mission_efficiency() * efficiency[i], 1.0)
                      * (1 - wing.disrupted) * max(targeting[i], 0.0))
            effective[i][wing.mission] = effective[i].get(wing.mission, 0.0) + planes
            if wing.model.one_use:
                losses[i] += wing.lose(rng.prob_round(planes))
    return CombatResult(hour, night, detect, tuple(losses), tuple(aa_losses), effective)


def simulate(a: AirSide, b: AirSide, days: int, weather: str = "clear",
             seed: int | None = None) -> list[CombatResult]:
    """Combats à 8 h, 16 h et 24 h (celui de minuit de nuit) pendant ``days`` jours."""
    rng = CombatRNG(seed)
    results = []
    for step in range(days * 24 // COMBAT_HOURS):
        if not a.total() or not b.total():
            break
        hour = (step + 1) * COMBAT_HOURS
        results.append(combat(a, b, rng, hour % 24 == 0, weather, hour))
    return results
