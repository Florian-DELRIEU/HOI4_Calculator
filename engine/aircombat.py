"""Combat aérien d'une région : un « combat » toutes les 8 heures.

Constantes de ``common/defines/00_defines.lua`` (NAir, 1.20.2.1), effets de la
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

from engine.air import PLANES
from engine.designer import Design
from engine.effects import Effects
from engine.gamedata import REGION_WEATHER
from engine.rng import CombatRNG

COMBAT_HOURS = 8                     # HOURS_DELAY_AFTER_EACH_COMBAT × 2 (aller-retour)
DAMAGE_STATS_MULTIPLIER = 0.2        # COMBAT_DAMAGE_STATS_MULTILPIER
BETTER_AGILITY_REDUCTION = 0.45      # COMBAT_BETTER_AGILITY_DAMAGE_REDUCTION
BETTER_SPEED_INCREASE = 0.65         # COMBAT_BETTER_SPEED_DAMAGE_INCREASE
TOP_SPEED_BONUS = 0.025              # TOP_SPEED_DAMAGE_BONUS_FACTOR
MAX_AGILITY_RATIO = 4.0              # BIGGEST_AGILITY_FACTOR_DIFF
MAX_SPEED_RATIO = 3.5                # BIGGEST_SPEED_FACTOR_DIFF
MAX_SPEED_STAT = 800                 # AIR_WING_MAX_STATS_SPEED
DAMAGE_TO_PLANES = 0.01
MIN_DAMAGE = 0.001
CARRIER_DAMAGE_SCALE = 5             # COMBAT_DAMAGE_SCALE_CARRIER
MULTIPLANE_CAP = 3.0                 # COMBAT_MULTIPLANE_CAP
DISRUPTION_FACTOR = 4.0
DISRUPTION_FACTOR_CARRIER = 6.0
ESCORT_FACTOR = 2.0
DETECT_OCCUPATION = 0.10             # DETECT_CHANCE_FROM_OCCUPATION
DETECT_RADARS = 0.5                  # DETECT_CHANCE_FROM_RADARS
DETECT_AIRCRAFT = 0.8                # DETECT_CHANCE_FROM_AIRCRAFTS
DETECT_EFFECTIVE_COUNT = 3000
DETECT_NIGHT = -0.5                  # DETECT_CHANCE_FROM_NIGHT
NON_FIGHTER_DETECTION = 0.5          # 1 + NO_SEARCH_MISSION_DETECT_FACTOR
STATE_AA_CHANCE = 0.1                # ANTI_AIR_PLANE_DAMAGE_CHANCE
STATE_AA_DAMAGE = 0.8                # ANTI_AIR_PLANE_DAMAGE_FACTOR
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
ROLE_MISSIONS = {
    "fighter": (SUPERIORITY, INTERCEPTION), "heavy_fighter": (SUPERIORITY, INTERCEPTION),
    "interceptor": (INTERCEPTION,), "cas": (CAS, LOGISTICS, NAVAL_STRIKE, PORT_STRIKE),
    "naval_bomber": (NAVAL_STRIKE, PORT_STRIKE), "suicide": (NAVAL_STRIKE,),
    "tactical_bomber": (CAS, STRATEGIC, LOGISTICS, NAVAL_STRIKE, PORT_STRIKE),
    "strategic_bomber": (STRATEGIC,), "maritime_patrol_plane": (NAVAL_STRIKE, PORT_STRIKE),
    "scout_plane": (),
}

# rôle -> catégories visées par les doctrines
CATEGORIES = {
    "fighter": ("fighter", "category_fighter"), "cas": ("cas", "category_cas"),
    "heavy_fighter": ("heavy_fighter", "category_heavy_fighter"),
    "naval_bomber": ("nav_bomber", "category_nav_bomber"),
    "tactical_bomber": ("tac_bomber", "category_tac_bomber"),
    "strategic_bomber": ("strat_bomber", "category_strat_bomber"),
    "maritime_patrol_plane": ("maritime_patrol_plane", "category_maritime_patrol_bomber"),
    "scout_plane": ("scout_plane", "category_scout_plane"),
}
# bonus de doctrine propres à une mission : ils améliorent les statistiques de
# l'avion et non la part d'avions engagés (wiki « Air missions ») ; celui de
# l'escorte (``air_escort_efficiency``) n'a aucun effet en jeu
MISSION_EFFICIENCY = {
    SUPERIORITY: "air_superiority_efficiency", INTERCEPTION: "air_intercept_efficiency",
    CAS: "air_cas_efficiency", NAVAL_STRIKE: "air_nav_efficiency",
    PORT_STRIKE: "air_nav_efficiency",
}
MISSION_STATS = ("air_agility", "air_attack", "air_defence", "naval_strike_attack")

# air_wing_experience_bonus_max / malus_min
EXPERIENCE_LEVELS = ("Novice", "Entraîné", "Expérimenté", "Aguerri", "As")
_XP_ATTACK, _XP_AGILITY = (-0.15, 0.2), (-0.15, 0.3)


def experience_factor(level: int, bounds: tuple[float, float]) -> float:
    malus, bonus = bounds
    return 1.0 + (malus if level <= 0 else bonus * (min(level, 4) - 1) / 3)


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

    def missions(self) -> tuple[str, ...]:
        if self.design is None and "missions" not in self.base:
            return ROLE_MISSIONS.get(self.role, ())
        possible = self.design.missions() if self.design else self.base["missions"]
        return tuple(m for m in MISSIONS if m in possible)

    def categories(self) -> tuple[str, ...]:
        """Noms sous lesquels une doctrine vise cet avion."""
        names = CATEGORIES.get(self.role, ())
        if self.carrier:
            names += tuple(n.replace("category_", "category_carrier_") if n.startswith("category_")
                           else f"cv_{n}" for n in names)
        return names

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
    experience = experience_factor(wing.experience, (0.15, -0.2)) - 1.0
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
    scale = CARRIER_DAMAGE_SCALE if carrier else 1
    return max((base - mitigation + bonus) * DAMAGE_TO_PLANES * scale / defence, MIN_DAMAGE)


def disruption(attackers: float, attacker: Wing, defender: Wing, detect: float) -> float:
    carrier = attacker.model.carrier and defender.model.carrier
    return (attackers * (1 + attacker.get("maximum_speed") / MAX_SPEED_STAT) * (1 + detect)
            * (DISRUPTION_FACTOR_CARRIER if carrier else DISRUPTION_FACTOR))


def escort_cover(escorts: float, escort: Wing, detect: float) -> float:
    """Désorganisation annulée par ``escorts`` appareils d'escorte."""
    return (ESCORT_FACTOR * escorts * (1 + escort.get("maximum_speed") / MAX_SPEED_STAT)
            * (1 + escort.get("air_agility") / 100) * (1 + escort.get("air_attack") / 100)
            * (1 + detect))


def disrupted_share(value: float, wing: Wing) -> float:
    """Part des avions de ``wing`` qui ne peuvent plus remplir leur mission."""
    if value <= 0 or wing.count <= 0:
        return 0.0
    resistance = (10 * wing.count * (1 + wing.get("air_defence") / 200)
                  * (1 + wing.get("air_attack") / 200)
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


def state_anti_air(wing: Wing, level: float, rng: CombatRNG) -> int:
    """Pertes d'une escadre face à la DCA des États."""
    factor = min(level, STATE_AA_MAX_LEVEL) / STATE_AA_MAX_LEVEL
    chance = STATE_AA_CHANCE * factor
    roll = rng.random.random()
    if chance <= 0 or roll >= chance or wing.count <= 0:
        return 0
    damage = (STATE_AA_DAMAGE * factor * wing.count * roll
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
                aa_losses[i] += state_anti_air(wing, sides[1 - i].state_aa, rng)
            planes = (wing.count * min(wing.mission_efficiency() * efficiency[i], 1.0)
                      * (1 - wing.disrupted) * max(targeting[i], 0.0))
            effective[i][wing.mission] = effective[i].get(wing.mission, 0.0) + planes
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
