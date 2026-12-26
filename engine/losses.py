"""Pertes d'une bataille : hommes, équipement, récupération et capture.

Fichiers du jeu et wiki officiel (« Land battle ») : la part de PV perdue
× EQUIPMENT_COMBAT_LOSS_FACTOR est perdue en hommes et en équipement. Le vainqueur récupère, pour
chacune de ses divisions engagées, fiabilité² × RELIABILTY_RECOVERY de ce que le camp a perdu,
et capture une part de l'équipement ennemi perdu.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from engine.composition import equipment_used
from engine.defines import MILITARY

if TYPE_CHECKING:
    from engine.battle import Battle, Camp

LOSS_FACTOR = MILITARY["EQUIPMENT_COMBAT_LOSS_FACTOR"]
RELIABILITY_RECOVERY = MILITARY["RELIABILTY_RECOVERY"]
BASE_CAPTURE = MILITARY["BASE_CAPTURE_EQUIPMENT_RATIO"]
MAX_TRICKLEBACK = MILITARY["MAX_CASUALTY_TRICKLEBACK"]


def _camp_losses(camp: "Camp") -> dict:
    men = saved = 0.0
    lost: dict[str, dict] = {}
    recovery: dict[str, float] = {}
    for division in camp.divisions:
        template = division.template
        if not template.composed:
            continue
        units = template.units(camp.effects, division.equipment)
        share = (1.0 - division.strength_ratio) * LOSS_FACTOR
        killed = share * sum(u.manpower for u in units)
        men += killed
        saved += killed * min(sum(u.trickleback for u in units), MAX_TRICKLEBACK)
        bonus = 1.0 + sum(u.reliability for u in units)
        for arch, item in equipment_used(
                units, division.equipment, template.country, camp.effects).items():
            entry = lost.setdefault(item["nom"], {"perdu": 0.0, "ic": item["ic"]})
            entry["perdu"] += share * item["quantite"]
            reliability = min(item["fiabilite"] * bonus, 1.0)
            recovery[item["nom"]] = (recovery.get(item["nom"], 0.0)
                                     + reliability ** 2 * RELIABILITY_RECOVERY)
    return {"hommes": men, "sauves": saved, "equipement": lost, "recuperation": recovery}


def _capture_ratio(camp: "Camp") -> float:
    """Part de l'équipement ennemi perdu que le camp capture : chaque division
    y a accès au prorata de ses effectifs × son taux de capture."""
    weights = []
    for division in camp.divisions:
        units = division.template.units(camp.effects, division.equipment)
        ratio = BASE_CAPTURE + sum(u.capture for u in units) + camp.effects.mod(
            "equipment_capture", "equipment_capture_factor")
        weights.append((sum(u.manpower for u in units) * ratio, ratio))
    total = sum(w for w, _ in weights)
    return sum(w / total * ratio for w, ratio in weights) if total > 0 else 0.0


def report(battle: "Battle") -> dict:
    camps = {c.side: c for c in (battle.attacker, battle.defender)}
    losses = {side: _camp_losses(camp) for side, camp in camps.items()}
    result = {}
    for side, camp in camps.items():
        current, total = camp.hp_pool()
        data = losses[side]
        winner = battle.result == side
        equipment = {}
        for name, entry in data["equipement"].items():
            # le jeu peut rendre plus que les pertes (bogue signalé) : borné ici
            back = min(data["recuperation"][name], 1.0) if winner else 0.0
            equipment[name] = {"perdu": round(entry["perdu"], 1),
                               "recupere": round(entry["perdu"] * back, 1)}
        enemy = losses[battle.enemy_of(camp).side]["equipement"]
        ratio = _capture_ratio(camp) if winner else 0.0
        result[side] = {
            "pv_perdus": round(total - current, 2),
            "hommes_perdus": round(data["hommes"]),
            "hommes_recuperes": round(data["sauves"]),
            "equipement": equipment,
            "ic_perdus": round(sum(e["perdu"] * data["equipement"][n]["ic"]
                                   - e["recupere"] * data["equipement"][n]["ic"]
                                   for n, e in equipment.items()), 1),
            "capture": {n: round(e["perdu"] * ratio, 1) for n, e in enemy.items()
                        if e["perdu"] * ratio >= 0.05},
            "divisions_detruites": len(camp.destroyed),
            "divisions_repliees": len(camp.retreated),
        }
    return result
