"""Mise en français des effets de doctrines et de traits."""
from __future__ import annotations

from engine.effects import LABELS, Effects
from engine.gamedata import DATA_DIR
from engine.tactics import tactic_name

# valeurs absolues : tout le reste s'exprime en pourcentage
_ABSOLUTE = {"max_organisation", "combat_width", "max_dig_in", "navy_org", "entrenchment",
             "no_supply_grace", "special_forces_no_supply_grace", "carrier_sortie_hours_delay",
             "submarine_carrier_size", "supply_consumption", "extra_marine_supply_grace",
             "extra_paratrooper_supply_grace", "additional_brigade_column_size", "recon",
             "max_army_group_size", "max_commander_army_size", "naval_invasion_prep_days",
             "naval_invasion_division_cap", "naval_invasion_plan_cap"}


def label(key: str) -> str:
    return LABELS.get(key, key.replace("_", " "))


def _value(key: str, value: float, absolute: bool = False) -> str:
    if absolute or key in _ABSOLUTE:
        return f"{value:+g}"
    return f"{value * 100:+.4g} %"


def _stats(stats: dict, absolute: bool = False) -> str:
    parts = []
    for key, value in stats.items():
        if isinstance(value, dict):
            parts.append(f"{label(key)} ({_stats(value)})")
        else:
            parts.append(f"{label(key)} {_value(key, value, absolute)}")
    return ", ".join(parts)


def describe(effects: Effects) -> list[str]:
    """Une ligne par modificateur, unité ou tactique."""
    lines = []
    for key, value in effects.mods.items():
        if isinstance(value, dict):
            lines.append(f"{label(key)} : {_stats(value)}")
        elif value:
            lines.append(f"{label(key)} : {_value(key, value)}")
    for target, stats in [*effects.units.items(), *effects.equipment.items()]:
        lines.append(f"{label(target)} : {_stats(stats)}")
    for bonus in effects.support:
        lines.append(f"{label(bonus['source'])} → {label(bonus['cible'])} : "
                     f"{_stats(bonus['stats'], bonus['ajout'])}")
    lines += [f"Tactique débloquée : {tactic_name(t)}" for t in effects.tactics]
    return lines
