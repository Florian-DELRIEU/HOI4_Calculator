"""Bonus d'un camp terrestre : doctrines, traits du général et du maréchal,
préparation (planification, retranchement), appuis à distance.

Règles : fichiers du jeu 1.20.2.1 et wiki officiel (« Commander »,
« Division », « Land units »). Un bonus propre à un type d'unités compte au
prorata des bataillons de ligne concernés.

Sans effet ici (portés seulement par les fiches) : bonus réservés aux troupes
en exil ou hors du territoire national, acclimatation, mouvement, expérience.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from engine import effects as fx
from engine.effects import DoctrineChoice, Effects

if TYPE_CHECKING:
    from engine.division import Division
    from engine.leader import Leader
    from engine.params import SideParams

FIELD_MARSHAL_RATIO = 0.5            # FIELD_MARSHAL_ARMY_BONUS_RATIO
PLANNING_MAX, PLANNING_GAIN = 0.3, 0.02          # par jour
PLANNING_DECAY, MANUAL_PLANNING_DECAY = 0.01, 0.03
PLANNING_SKILL_MAX, PLANNING_SKILL_SPEED = 0.02, 0.05    # par point de planification
DIG_IN_CAP, DIG_IN_SPEED = 5, 1      # UNIT_DIGIN_CAP, UNIT_DIGIN_SPEED (par jour)
SUPPLY_ORG_MAX_CAP = 0.35            # organisation maximale sans ravitaillement
SHORE_HEAVY, SHORE_LIGHT = 0.05, 0.025           # % par point d'attaque des canons
SHORE_CAP = 0.33                     # SHORE_BOMBARDMENT_CAP
RAILWAY_GUNS = {"railway_gun": ("Canon ferroviaire", 25),
                "super_heavy_railway_gun": ("Canon ferroviaire super-lourd", 40)}
RAILWAY_FORT, RAILWAY_ENTRENCHMENT, RAILWAY_BOMBARDMENT = 1.333, 0.8, 0.4

# modificateur « <préfixe>_attack_factor » -> bataillons concernés
_TYPES = {"army_infantry": "infantry", "army_armor": "armor", "army_artillery": "artillery",
          "motorized": "motorized", "mechanized": "mechanized"}
_CATEGORIES = {"cavalry": "category_cavalry", "special_forces": "category_special_forces"}


# ------------------------------------------------------------------- sources

def marshal_effects(traits) -> Effects:
    """Traits d'un maréchal à la tête d'un groupe d'armées : ses traits de
    maréchal et de personnalité passent entiers, ceux de général pour moitié."""
    total = Effects()
    for name in traits:
        trait = fx.TRAITS.get(name)
        if trait is None:
            continue
        ratio = 1.0 if trait.get("genre") == "personality_trait" else FIELD_MARSHAL_RATIO
        fx.merge(total.mods, trait.get("commun", {}), ratio)
        fx.merge(total.mods, trait.get("marechal", {}))
    return total


def camp_effects(side: "SideParams", leader: "Leader | None",
                 marshal: "Leader | None") -> Effects:
    total = Effects()
    for folder, data in side.doctrines.items():
        if folder in (fx.LAND, fx.SPECIAL, fx.AIR):
            total.include(DoctrineChoice.from_dict(data).effects())
    if leader is not None:
        total.include(fx.trait_effects(leader.traits, fx.CORPS))
    if marshal is not None:
        total.include(marshal_effects(marshal.traits))
    return total


# ----------------------------------------------------- bonus par type d'unité

def unit_share(division: "Division", prefix: str) -> float:
    """Part des bataillons de ligne visés par un modificateur."""
    if prefix in _TYPES:
        return division.share("types", _TYPES[prefix])
    if prefix in _CATEGORIES:
        return division.share("categories", _CATEGORIES[prefix])
    return division.share("jeu", prefix.removeprefix("modifier_army_sub_unit_"))


def type_bonus(division: "Division", effects: Effects, kind: str) -> float:
    """Bonus d'attaque (``attack``) ou de défense (``defence``) selon la
    composition de la division."""
    ending, total = f"_{kind}_factor", 0.0
    for name, value in effects.mods.items():
        if not name.endswith(ending) or isinstance(value, dict):
            continue
        prefix = name.removesuffix(ending)
        if (prefix in _TYPES or prefix in _CATEGORIES
                or prefix.startswith("modifier_army_sub_unit_")):
            total += value * unit_share(division, prefix)
    return total


# --------------------------------------------------------------- préparation

def _skill(leader: "Leader | None", marshal: "Leader | None", name: str) -> float:
    own = getattr(leader, name, 0) if leader else 0
    return own + (getattr(marshal, name, 0) * FIELD_MARSHAL_RATIO if marshal else 0)


def planning(days: float, effects: Effects, leader=None, marshal=None) -> float:
    """Bonus de planification après ``days`` jours de préparation."""
    points = _skill(leader, marshal, "planning_level")
    maximum = PLANNING_MAX + effects.mod("max_planning") + PLANNING_SKILL_MAX * points
    speed = 1 + effects.mod("planning_speed") + PLANNING_SKILL_SPEED * points
    return min(maximum, PLANNING_GAIN * speed * days)


def planning_left(bonus: float, hours: float, effects: Effects, manual: bool) -> float:
    """Ce qu'il reste du bonus après ``hours`` heures de combat."""
    decay = MANUAL_PLANNING_DECAY if manual else PLANNING_DECAY
    decay *= 1 + effects.mod("planning_decay_rate_factor")
    return max(bonus - decay * hours / 24, 0.0)


def max_entrenchment(division: "Division", effects: Effects) -> float:
    return ((DIG_IN_CAP + division.dig_in + effects.mod("max_dig_in"))
            * (1 + effects.mod("max_dig_in_factor")))


def entrenchment(days: float, division: "Division", effects: Effects) -> float:
    speed = DIG_IN_SPEED * (1 + effects.mod("dig_in_speed_factor"))
    return min(max_entrenchment(division, effects), speed * days)


def supply_relief(division: "Division", effects: Effects) -> float:
    """Part restante de la perte d'organisation due au manque de ravitaillement."""
    special = (effects.mod("special_forces_out_of_supply_factor")
               * unit_share(division, "special_forces"))
    return max(1 + effects.mod("out_of_supply_factor") + special, 0.0)


# ------------------------------------------------------- appuis à distance

def shore_bombardment(side: "SideParams", effects: Effects) -> float:
    """Malus infligé à l'ennemi (attaque et défense) par les navires au large."""
    base = (side.shore_heavy_attack * SHORE_HEAVY + side.shore_light_attack * SHORE_LIGHT) / 100
    return min(base * (1 + effects.mod("shore_bombardment_bonus")), SHORE_CAP)


def railway_gun_attack(side: "SideParams", effects: Effects) -> float:
    """Attaque du canon ferroviaire ; un seul compte, le plus puissant."""
    if side.railway_gun not in RAILWAY_GUNS:
        return 0.0
    bonus = effects.equipment_stats([f"{side.railway_gun}_equipment"])
    return RAILWAY_GUNS[side.railway_gun][1] * (1 + bonus.get("railway_gun_attack", 0)) / 100
