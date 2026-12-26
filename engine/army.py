"""Bonus d'un camp terrestre : doctrines, traits du général et du maréchal,
préparation (planification, retranchement), appuis à distance.

Règles : fichiers du jeu et du mod, et wiki officiel (« Commander »,
« Division », « Land units »). Un bonus propre à un type d'unités compte au
prorata des bataillons de ligne concernés.

Sans effet ici (portés seulement par les fiches) : bonus réservés aux troupes
en exil ou hors du territoire national, acclimatation, mouvement, expérience.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from engine import effects as fx
from engine.defines import MILITARY, NAVY, skill_effects
from engine.effects import DoctrineChoice, Effects

if TYPE_CHECKING:
    from engine.division import Division
    from engine.leader import Leader
    from engine.params import SideParams

FIELD_MARSHAL_RATIO = MILITARY["FIELD_MARSHAL_ARMY_BONUS_RATIO"]
PLANNING_MAX, PLANNING_GAIN = MILITARY["PLANNING_MAX"], MILITARY["PLANNING_GAIN"]   # par jour
PLANNING_DECAY = MILITARY["PLANNING_DECAY"]
MANUAL_PLANNING_DECAY = MILITARY["PLAYER_ORDER_PLANNING_DECAY"]
DIG_IN_CAP = MILITARY["UNIT_DIGIN_CAP"]
DIG_IN_SPEED = MILITARY["UNIT_DIGIN_SPEED"]
SUPPLY_ORG_MAX_CAP = MILITARY["SUPPLY_ORG_MAX_CAP"]
# % par point d'attaque des canons
SHORE_HEAVY = NAVY["HEAVY_GUN_ATTACK_TO_SHORE_BOMBARDMENT"]
SHORE_LIGHT = NAVY["LIGHT_GUN_ATTACK_TO_SHORE_BOMBARDMENT"]
SHORE_CAP = NAVY["SHORE_BOMBARDMENT_CAP"]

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
        if folder in (fx.LAND, fx.EQUIPMENT, fx.SPECIAL, fx.AIR):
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

def leader_bonus(leader: "Leader | None", effects: Effects, post: str, attack: bool) -> float:
    """Bonus d'attaque ou de défense (en %) tiré des compétences d'un commandant."""
    if leader is None:
        return 0.0
    name, level = (("attack", leader.attack_level) if attack
                   else ("defense", leader.defense_level))
    value = skill_effects(post, name, level).get("offence" if attack else "defence", 0.0)
    return round(100 * value * max(1 + effects.mod("skill_bonus_factor"), 0.0), 4)


def _planning_skill(leader: "Leader | None", marshal: "Leader | None",
                    effects: Effects) -> dict:
    total: dict = {}
    worth = max(1 + effects.mod("skill_bonus_factor"), 0.0)
    for person, post, ratio in ((leader, fx.CORPS, 1.0), (marshal, fx.MARSHAL,
                                                          FIELD_MARSHAL_RATIO)):
        if person is not None:
            fx.merge(total, skill_effects(post, "planning", person.planning_level), ratio * worth)
    return total


def planning(days: float, effects: Effects, leader=None, marshal=None) -> float:
    """Bonus de planification après ``days`` jours de préparation."""
    skill = _planning_skill(leader, marshal, effects)
    maximum = ((PLANNING_MAX + effects.mod("max_planning") + skill.get("max_planning", 0))
               * (1 + effects.mod("max_planning_factor")))
    speed = 1 + effects.mod("planning_speed") + skill.get("planning_speed", 0)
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
