"""Appui au sol : avions engagés dans une bataille terrestre.

Constantes de ``common/defines/00_defines.lua`` (1.20.2.1). La formule des
dégâts directs (nombre d'attaques = attaque au sol × avions) et la chance de
toucher ne sont pas dans les fichiers du jeu : voir ``cas_damage_enabled``.
"""
from __future__ import annotations

import json
from typing import TYPE_CHECKING

from engine.gamedata import DATA_DIR
from engine.rng import CombatRNG
from engine.settings import SETTINGS

if TYPE_CHECKING:
    from engine.battle import Battle, Camp

MAX_PLANES_PER_ENEMY_WIDTH = 3   # LAND_AIR_COMBAT_MAX_PLANES_PER_ENEMY_WIDTH
AIR_SUPPORT_BASE = 0.25          # AIR_SUPPORT_BASE
STR_DICE = 2                     # LAND_AIR_COMBAT_STR_DICE_SIZE
ORG_DICE = 5                     # LAND_AIR_COMBAT_ORG_DICE_SIZE
STR_COEF = 0.035                 # LAND_AIR_COMBAT_STR_DAMAGE_MODIFIER
ORG_COEF = 0.035                 # LAND_AIR_COMBAT_ORG_DAMAGE_MODIFIER
NIGHT_FACTOR = 0.1               # CAS_NIGHT_ATTACK_FACTOR
# ANTI_AIR_TARGETTING_TO_CHANCE × ANTI_AIR_ATTACK_TO_DAMAGE_REDUCTION_FACTOR
AA_REDUCTION_PER_POINT = 0.07 * 2.5
AA_MAX_REDUCTION = 0.75          # ANTI_AIR_MAXIMUM_DAMAGE_REDUCTION_FACTOR

with open(DATA_DIR / "planes.json", encoding="utf-8") as f:
    PLANES: dict[str, dict] = {p["id"]: p for p in json.load(f)["planes"]}
DEFAULT_PLANE = "CAS_equipment_1"


def _side(battle: "Battle", camp: "Camp"):
    return battle.params.attacker if camp.is_attacker else battle.params.defender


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


def anti_air_damage_reduction(camp: "Camp") -> float:
    """DCA moyenne de toutes les divisions engagées (réserves comprises)."""
    divisions = camp.frontline + camp.reserves
    if not divisions:
        return 0.0
    average = sum(d.stats.air_attack for d in divisions) / len(divisions)
    return min(average * AA_REDUCTION_PER_POINT, AA_MAX_REDUCTION)


def resolve_cas(battle: "Battle", camp: "Camp", rng: CombatRNG,
                events: list[str]) -> None:
    """Une passe d'attaque au sol contre une division ennemie au hasard."""
    enemy = battle.enemy_of(camp)
    planes = engaged_planes(battle, camp)
    targets = [d for d in enemy.frontline if d.can_fight]
    if not planes or not targets:
        return
    side = _side(battle, camp)
    plane = PLANES.get(side.cas_plane, PLANES[DEFAULT_PLANE])
    factor = 1.0 - anti_air_damage_reduction(enemy)
    if battle.params.is_night:
        factor *= NIGHT_FACTOR
    target = rng.choice(targets)
    hp_damage = org_damage = 0.0
    for _ in range(rng.prob_round(plane["ground_attack"] * planes)):
        # les attaques ignorent la défense
        if rng.chance(SETTINGS.hit_chance_undefended):
            hp_damage += rng.die(STR_DICE) * STR_COEF * factor
            org_damage += rng.die(ORG_DICE) * ORG_COEF * factor
    target.take_damage(hp_damage, org_damage)
    events.append(f"{camp.label} : appui au sol de {planes} avions sur "
                  f"{target.name} (−{hp_damage:.1f} PV, −{org_damage:.1f} org).")
