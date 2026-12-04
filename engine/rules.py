"""Règles de combat et du concepteur lues dans ``data/rules.json``.

Ce fichier est généré par ``tools/build_data.py`` depuis les defines du jeu et
de Millennium Dawn (``NDefines.NMilitary`` / ``NNavy``) : le moteur n'a plus de
constante de combat codée en dur. Les valeurs par défaut de la classe sont
celles du jeu vanilla (1.20.1), utilisées seulement si une clé manque.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, fields

from engine.gamedata import DATA_DIR


@dataclass(frozen=True)
class Rules:
    # dégâts
    piercing_thresholds: tuple = (1.0, 0.75, 0.5, 0.0)
    piercing_damage_values: tuple = (1.0, 0.8, 0.65, 0.5)
    str_dice: int = 2
    org_dice: int = 4
    str_dice_armor: int = 2          # quand le blindage de l'attaquant n'est pas percé
    org_dice_armor: int = 6
    str_damage: float = 0.06
    org_damage: float = 0.053
    str_armor_deflection: float = 0.5    # non appliqué (usage non documenté)
    org_armor_deflection: float = 0.5
    hit_chance_defended: float = 0.10
    hit_chance_undefended: float = 0.40
    # ciblage
    soft_targeting: float = 1.0
    hard_targeting: float = 1.2
    engagement_width_per_width: float = 2.0
    first_target_share: float = 0.35
    # déroulement
    reinforce_chance: float = 0.02
    tactic_swap_hours: int = 12
    recon_skill_impact: float = 5.0
    counter_advantage_factor: float = 0.35
    preferred_tactic_weight: float = 0.5
    combat_minimum_time: int = 4
    # largeur et empilement
    stacking_start: int = 5
    stacking_extra: int = 3
    stacking_penalty: float = -0.02
    over_width_penalty: float = -1.0      # par % de dépassement
    over_width_penalty_max: float = -0.33
    # modificateurs
    fort_damage_chance: float = 0.05
    collateral_fort_factor: float = 0.005
    fort_penalty_per_level: float = -0.15
    night_penalty: float = -0.5
    encircled_penalty: float = -0.3
    paradrop_penalty: float = -0.3
    paradrop_hours: int = 48
    river_small: float = -0.3
    river_large: float = -0.6
    amphibious_penalty: float = -0.5
    dig_in_factor: float = 0.02
    dig_in_cap: int = 5
    experience_combat_factor: float = 0.25
    experience_levels: tuple = (0.1, 0.3, 0.75, 0.9)
    # concepteur
    armor_vs_average: float = 0.4
    pen_vs_average: float = 0.4
    brigade_width: int = 5
    brigade_height: int = 5
    brigade_min_height: int = 4
    support_height: int = 5
    regimental_width: int = 5
    regimental_height: int = 1
    regimental_required: tuple = (3,)
    fuel_hours: int = 96

    @property
    def max_overwidth_ratio(self) -> float:
        """Largeur engagée au-delà de laquelle aucune division n'entre plus en
        ligne : celle où la pénalité de dépassement atteint son plafond."""
        return 1.0 + self.over_width_penalty_max / self.over_width_penalty

    def piercing_factor(self, piercing: float, armor: float) -> float:
        """Fraction des dégâts selon perforation / blindage (paliers du jeu)."""
        if armor <= 0:
            return 1.0
        ratio = piercing / armor
        for threshold, value in zip(self.piercing_thresholds, self.piercing_damage_values):
            if ratio >= threshold:
                return value
        return self.piercing_damage_values[-1]


def load() -> Rules:
    path = DATA_DIR / "rules.json"
    if not path.exists():
        return Rules()
    with open(path, encoding="utf-8") as f:
        payload = json.load(f)
    known = {f.name for f in fields(Rules)}
    values = {k: tuple(v) if isinstance(v, list) else v
              for k, v in payload.items() if k in known}
    return Rules(**values)


RULES = load()
