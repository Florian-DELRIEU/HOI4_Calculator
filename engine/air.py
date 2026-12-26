"""Appui au sol : avions engagés dans une bataille terrestre.

Constantes de ``common/defines/00_defines.lua`` (1.20.2.1), formules du wiki
officiel (« Air missions ») : attaque au sol × avions = nombre d'attaques,
résolues comme entre divisions mais sans défense, dureté ni blindage.
"""
from __future__ import annotations

import json
from typing import TYPE_CHECKING

from engine.defines import AIR, MILITARY
from engine.designer import Design
from engine.effects import Effects
from engine.gamedata import DATA_DIR
from engine.rng import CombatRNG
from engine.settings import SETTINGS

if TYPE_CHECKING:
    from engine.battle import Battle, Camp

MAX_PLANES_PER_ENEMY_WIDTH = MILITARY["LAND_AIR_COMBAT_MAX_PLANES_PER_ENEMY_WIDTH"]
AIR_SUPPORT_BASE = MILITARY["AIR_SUPPORT_BASE"]
STR_DICE = MILITARY["LAND_AIR_COMBAT_STR_DICE_SIZE"]
ORG_DICE = MILITARY["LAND_AIR_COMBAT_ORG_DICE_SIZE"]
STR_COEF = MILITARY["LAND_AIR_COMBAT_STR_DAMAGE_MODIFIER"]
ORG_COEF = MILITARY["LAND_AIR_COMBAT_ORG_DAMAGE_MODIFIER"]
NIGHT_FACTOR = AIR["CAS_NIGHT_ATTACK_FACTOR"]
AA_REDUCTION_PER_POINT = (MILITARY["ANTI_AIR_TARGETTING_TO_CHANCE"]
                          * AIR["ANTI_AIR_ATTACK_TO_DAMAGE_REDUCTION_FACTOR"])
AA_MAX_REDUCTION = AIR["ANTI_AIR_MAXIMUM_DAMAGE_REDUCTION_FACTOR"]
AA_HIT_CHANCE = MILITARY["ANTI_AIR_TARGETTING_TO_CHANCE"]
AA_LOSS_PER_POINT = MILITARY["ANTI_AIR_ATTACK_TO_AMOUNT"]

_DATA = json.loads((DATA_DIR / "planes.json").read_text(encoding="utf-8"))
PLANES: dict[str, dict] = {p["id"]: p for p in _DATA["planes"]}
UNITS: dict[str, dict] = _DATA["unites"]     # famille d'avions -> escadrille
DEFAULT_PLANE = "cas1"


def _side(battle: "Battle", camp: "Camp"):
    return battle.params.attacker if camp.is_attacker else battle.params.defender


def ground_attack(side, effects: Effects | None = None) -> float:
    """Attaque au sol de l'avion choisi (conception du joueur ou modèle
    générique), avec les bonus de la doctrine aérienne."""
    from engine.aircombat import PlaneModel    # importe lui-même PLANES d'ici
    model = (PlaneModel.from_design(Design.from_dict(side.cas_design)) if side.cas_design
             else PlaneModel.generic(side.cas_plane if side.cas_plane in PLANES
                                     else DEFAULT_PLANE))
    attack = model.stats("cas").get("air_ground_attack", 0.0)
    if effects is None:
        return attack
    return (attack * (1 + effects.equipment_stats([model.archetype]).get("air_ground_attack", 0.0))
            * (1 + effects.unit_stats(model.categories()).get("air_ground_attack", 0.0)
               + effects.mod("ground_attack_factor")))


def max_planes(battle: "Battle", camp: "Camp") -> int:
    """3 avions par point de largeur ennemie, réduit selon le terrain."""
    width = battle.enemy_of(camp).frontline_width
    terrain = 1.0 - battle.params.terrain.enemy_air_mitigation
    return int(round(MAX_PLANES_PER_ENEMY_WIDTH * width * terrain, 6))


def engaged_planes(battle: "Battle", camp: "Camp") -> int:
    return min(_side(battle, camp).cas_planes, max_planes(battle, camp))


def support_bonus(battle: "Battle", camp: "Camp") -> float:
    """Bonus d'appui (fraction) : 25 % × avions engagés / maximum."""
    maximum = max_planes(battle, camp)
    if maximum <= 0:
        return 0.0
    return AIR_SUPPORT_BASE * engaged_planes(battle, camp) / maximum


def average_anti_air(camp: "Camp") -> float:
    """DCA moyenne de toutes les divisions engagées (réserves comprises)."""
    divisions = camp.frontline + camp.reserves
    if not divisions:
        return 0.0
    return sum(d.stats.air_attack for d in divisions) / len(divisions)


def anti_air_damage_reduction(camp: "Camp") -> float:
    return min(average_anti_air(camp) * AA_REDUCTION_PER_POINT, AA_MAX_REDUCTION)


def shot_down(planes: int, anti_air: float, rng: CombatRNG) -> int:
    """Avions abattus par la DCA des divisions lors d'une passe : 7 % de
    chance d'en perdre une part tirée entre 0 et 0,5 % × DCA (au moins un)."""
    if planes <= 0 or anti_air <= 0 or not rng.chance(AA_HIT_CHANCE):
        return 0
    share = rng.random.random() * AA_LOSS_PER_POINT * anti_air
    return min(max(rng.prob_round(share * planes), 1), planes)


def resolve_cas(battle: "Battle", camp: "Camp", rng: CombatRNG,
                events: list[str]) -> None:
    """Une passe d'attaque au sol contre une division ennemie au hasard."""
    enemy = battle.enemy_of(camp)
    planes = engaged_planes(battle, camp)
    targets = [d for d in enemy.frontline if d.can_fight]
    if not planes or not targets:
        return
    side = _side(battle, camp)
    factor = ((1.0 - anti_air_damage_reduction(enemy))
              * (1.0 - min(enemy.effects.mod("cas_damage_reduction"), 1.0)))
    if battle.params.is_night:
        factor *= NIGHT_FACTOR
    org_bonus = 1.0 + camp.effects.mod("air_close_air_support_org_damage_factor")
    target = rng.choice(targets)
    hp_damage = org_damage = 0.0
    for _ in range(rng.prob_round(ground_attack(side, camp.effects) * planes)):
        # les attaques ignorent la défense
        if rng.chance(SETTINGS.hit_chance_undefended):
            hp_damage += rng.die(STR_DICE) * STR_COEF * factor
            org_damage += rng.die(ORG_DICE) * ORG_COEF * factor * org_bonus
    target.take_damage(hp_damage, org_damage)
    events.append(f"{camp.label} : appui au sol de {planes} avions sur "
                  f"{target.name} (−{hp_damage:.1f} PV, −{org_damage:.1f} org).")
    losses = shot_down(planes, average_anti_air(enemy), rng)
    if losses:
        side.cas_planes -= losses
        events.append(f"{camp.label} : {losses} avion(s) abattu(s) par la DCA.")
