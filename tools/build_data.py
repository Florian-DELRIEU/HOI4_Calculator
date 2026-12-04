"""Construit les fichiers de ``data/`` depuis l'extraction des fichiers du jeu et
de Millennium Dawn (``tools/sources/md_concepteur.json``).

    python tools/build_data.py            # réécrit les fichiers
    python tools/build_data.py --check    # n'écrit rien, affiche le rapport

Fichiers produits : ``rules.json`` (règles de combat et du concepteur),
``battalions.json``, ``equipment.json`` et ``countries.json``.

Périmètre : unités génériques, sans concepteur de chars. Chaque unité est
recalculée comme le jeu : somme de ses équipements requis × (1 + modificateurs).
Les seules tables écrites à la main sont les exclusions et les libellés.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from engine.equipment import compute   # noqa: E402

SOURCE = Path(__file__).resolve().parent / "sources" / "md_concepteur.json"
DATA = ROOT / "data"
BATTALIONS = DATA / "battalions.json"
EQUIPMENT = DATA / "equipment.json"
RULES = DATA / "rules.json"
COUNTRIES = DATA / "countries.json"
TACTICS = DATA / "tactics.json"
TERRAINS = DATA / "terrains.json"
WEATHER = DATA / "weather.json"
TEMPERATURE = DATA / "temperature.json"
TRAITS = DATA / "leader_traits.json"
EXPERIENCE = DATA / "experience.json"
DOCTRINES = DATA / "doctrines.json"
EXAMPLES = DATA / "examples.json"

# Unités du jeu volontairement absentes (plan, décision D5).
EXCLUDED_PATTERNS = [
    (r"^hq_", "quartier général d'armée"),
    (r"^fake_intel_unit$", "leurre de renseignement"),
    (r"^zombie", "zombies (règle de jeu optionnelle)"),
    (r"^ALN_", "aliens (contenu d'événement)"),
    (r"walker", "walkers (contenu futuriste)"),
    (r"^space_artillery", "artillerie spatiale"),
]

_EQUIPMENT_KEYS = {"soft_attack": "soft", "hard_attack": "hard", "air_attack": "air",
                   "defense": "defense", "breakthrough": "breakthrough",
                   "armor_value": "armor", "ap_attack": "piercing",
                   "hardness": "hardness", "maximum_speed": "speed",
                   "build_cost_ic": "ic", "fuel_consumption": "fuel"}
_MODIFIER_KEYS = {k: v for k, v in _EQUIPMENT_KEYS.items() if v not in ("ic", "fuel")}

# ------------------------------------------------------------------ règles

# clé de rules.json -> (define NMilitary, conversion)
_RULES = {
    "piercing_thresholds": ("PIERCING_THRESHOLDS", list),
    "piercing_damage_values": ("PIERCING_THRESHOLD_DAMAGE_VALUES", list),
    "str_dice": ("LAND_COMBAT_STR_DICE_SIZE", int),
    "org_dice": ("LAND_COMBAT_ORG_DICE_SIZE", int),
    "str_dice_armor": ("LAND_COMBAT_STR_ARMOR_ON_SOFT_DICE_SIZE", int),
    "org_dice_armor": ("LAND_COMBAT_ORG_ARMOR_ON_SOFT_DICE_SIZE", int),
    "str_damage": ("LAND_COMBAT_STR_DAMAGE_MODIFIER", float),
    "org_damage": ("LAND_COMBAT_ORG_DAMAGE_MODIFIER", float),
    "str_armor_deflection": ("LAND_COMBAT_STR_ARMOR_DEFLECTION_FACTOR", float),
    "org_armor_deflection": ("LAND_COMBAT_ORG_ARMOR_DEFLECTION_FACTOR", float),
    "hit_chance_defended": ("BASE_CHANCE_TO_AVOID_HIT", lambda v: round(1 - v / 100, 4)),
    "hit_chance_undefended": ("CHANCE_TO_AVOID_HIT_AT_NO_DEF", lambda v: round(1 - v / 100, 4)),
    "soft_targeting": ("SOFT_ATTACK_TARGETING_FACTOR", float),
    "hard_targeting": ("HARD_ATTACK_TARGETING_FACTOR", float),
    "engagement_width_per_width": ("ENGAGEMENT_WIDTH_PER_WIDTH", float),
    "first_target_share": ("DAMAGE_SPLIT_ON_FIRST_TARGET", float),
    "reinforce_chance": ("REINFORCE_CHANCE", float),
    "tactic_swap_hours": ("TACTIC_SWAP_FREQUENCEY", int),
    "recon_skill_impact": ("RECON_SKILL_IMPACT", float),
    "counter_advantage_factor": ("INITIATIVE_PICK_COUNTER_ADVANTAGE_FACTOR", float),
    "preferred_tactic_weight": ("ARMY_GENERAL_PREFERRED_TACTIC_WEIGHT_FACTOR", float),
    "stacking_start": ("COMBAT_STACKING_START", int),
    "stacking_extra": ("COMBAT_STACKING_EXTRA", int),
    "stacking_penalty": ("COMBAT_STACKING_PENALTY", float),
    "over_width_penalty": ("COMBAT_OVER_WIDTH_PENALTY", float),
    "over_width_penalty_max": ("COMBAT_OVER_WIDTH_PENALTY_MAX", float),
    "fort_damage_chance": ("LAND_COMBAT_FORT_DAMAGE_CHANCE", lambda v: v / 100),
    "collateral_fort_factor": ("LAND_COMBAT_COLLATERAL_FORT_FACTOR", float),
    "fort_penalty_per_level": ("BASE_FORT_PENALTY", float),
    "night_penalty": ("BASE_NIGHT_ATTACK_PENALTY", float),
    "encircled_penalty": ("ENCIRCLED_PENALTY", float),
    "paradrop_penalty": ("PARADROP_PENALTY", float),
    "paradrop_hours": ("PARADROP_HOURS", int),
    "river_small": ("RIVER_CROSSING_PENALTY", float),
    "river_large": ("RIVER_CROSSING_PENALTY_LARGE", float),
    "dig_in_factor": ("DIG_IN_FACTOR", float),
    "dig_in_cap": ("UNIT_DIGIN_CAP", int),
    "combat_minimum_time": ("COMBAT_MINIMUM_TIME", int),
    "experience_combat_factor": ("EXPERIENCE_COMBAT_FACTOR", float),
    "experience_levels": ("UNIT_EXP_LEVELS", list),
    "armor_vs_average": ("ARMOR_VS_AVERAGE", float),
    "pen_vs_average": ("PEN_VS_AVERAGE", float),
    "brigade_width": ("MAX_DIVISION_BRIGADE_WIDTH", int),
    "brigade_height": ("MAX_DIVISION_BRIGADE_HEIGHT", int),
    "brigade_min_height": ("MIN_DIVISION_BRIGADE_HEIGHT", int),
    "support_height": ("MAX_DIVISION_SUPPORT_HEIGHT", int),
    "regimental_width": ("MAX_REGIMENTAL_SUPPORT_WIDTH", int),
    "regimental_height": ("MAX_REGIMENTAL_SUPPORT_HEIGHT", int),
    "regimental_required": ("REGIMENTAL_SUPPORT_REQUIRED_BATTALIONS", list),
    "fuel_hours": ("FUEL_CAPACITY_DEFAULT_HOURS", int),
}
# clé -> (define NNavy, conversion)
_NAVY_RULES = {"amphibious_penalty": ("AMPHIBIOUS_LANDING_PENALTY", float)}


def build_rules(source: dict) -> dict:
    military = source["defines"]["NMilitary"]
    navy = source["defines"]["NNavy"]
    rules = {"_comment": f"Généré par tools/build_data.py depuis les defines "
                         f"({source['version']}). Ne pas éditer à la main.",
             "_defines": {}}
    for table, values in ((_RULES, military), (_NAVY_RULES, navy)):
        for key, (define, convert) in table.items():
            if define not in values:
                raise ValueError(f"define absent : {define}")
            rules[key] = convert(values[define])
            rules["_defines"][key] = define
    return rules


# ------------------------------------------------------- textes d'info-bulle

_STAT_LABELS = {"soft": "attaque douce", "hard": "attaque dure", "air": "attaque air",
                "defense": "défense", "breakthrough": "percée", "armor": "blindage",
                "piercing": "perforation", "hardness": "dureté", "speed": "vitesse",
                "soft_attack": "attaque douce", "hard_attack": "attaque dure",
                "max_strength": "PV", "initiative": "initiative",
                "supply_consumption": "ravitaillement"}
_OTHER_LABELS = {
    "entrenchment": "retranchement", "default_morale": "récupération",
    "suppression_factor": "suppression", "casualty_trickleback": "pertes récupérées",
    "experience_loss_factor": "perte d'expérience",
    "supply_consumption_factor": "consommation de ravitaillement",
    "reliability_factor": "fiabilité", "equipment_capture_factor": "capture d'équipement",
    "recovery": "récupération",
    "acclimatization_hot_climate_gain_factor": "acclimatation à la chaleur",
    "acclimatization_cold_climate_gain_factor": "acclimatation au froid",
}


def _name(names: dict, key: str) -> str:
    return (names.get(key) or key).replace("\xa0", " ").strip()


def _signed(value: float, percent: bool) -> str:
    return f"{value * 100:+g} %" if percent else f"{value:+g}"


def _special(unit: dict, modifiers: dict, names: dict) -> str:
    parts = [f"{_STAT_LABELS[k]} {_signed(v, True)}" for k, v in modifiers.items()
             if k in _STAT_LABELS and v]
    skipped = []
    for mult in unit.get("battalion_mult", []):
        label = _name(names, mult["category"]).lower()
        for stat, value in mult.items():
            if stat in ("category", "add"):
                continue
            percent = not mult.get("add") and stat != "initiative"
            text_value = _signed(value, percent)
            if stat in _STAT_LABELS:
                parts.append(f"{text_value} {_STAT_LABELS[stat]} ({label})")
            else:
                skipped.append(f"{_OTHER_LABELS.get(stat, stat)} {text_value} ({label})")
    for stat, value in unit.get("effects", {}).items():
        if stat in _OTHER_LABELS and value:
            skipped.append(f"{_OTHER_LABELS[stat]} {value:g}" if stat == "entrenchment"
                           else f"{_OTHER_LABELS[stat]} {_signed(value, True)}")
    if skipped:
        parts.append("non calculé : " + ", ".join(skipped))
    return " ; ".join(parts)


# ------------------------------------------------------------ tactiques

PHASE_LABELS = {
    "default": "Reconnaissance", "main": "Engagement", "thunder_run": "Percée éclair",
    "deep_battle": "Bataille en profondeur", "close_combat": "Combat rapproché",
    "tactical_withdrawal": "Repli tactique", "seize_bridge": "Prise de pont",
    "hold_bridge": "Défense de pont", "city_combat": "Combat urbain",
    "insurgency": "Insurrection",
}
# Voies de doctrine terrestre dont les sous-doctrines débloquent des tactiques.
DOCTRINE_TRACKS = {"grand_doctrine": "Grande doctrine terrestre",
                   "operational_theory": "Théorie opérationnelle",
                   "dedicated_doctrine": "Doctrine dédiée"}


def _doctrine_name(names: dict, did: str) -> str:
    """Nom traduit, sinon identifiant lisible (« dedicated_x » -> « X (dédiée) »)."""
    if did in names:
        return _name(names, did)
    base = did[len("dedicated_"):] if did.startswith("dedicated_") else did
    if base in names:
        label = _name(names, base)
    else:
        label = base.replace("_", " ").capitalize()
    return f"{label} (dédiée)" if did.startswith("dedicated_") else label


def doctrine_unlocks(source: dict) -> dict[str, list[str]]:
    """Tactique -> sous-doctrines terrestres qui la débloquent."""
    unlocks: dict[str, list[str]] = {}
    for did, doctrine in source["doctrines"].items():
        if doctrine["track"] in DOCTRINE_TRACKS:
            for tactic in doctrine["tactics"]:
                unlocks.setdefault(tactic, []).append(did)
    return unlocks


def build_doctrines(source: dict) -> dict:
    doctrines = {did: {"nom": _doctrine_name(source["names"], did), "track": d["track"],
                       "tactics": d["tactics"]}
                 for did, d in source["doctrines"].items()
                 if d["track"] in DOCTRINE_TRACKS and d["tactics"]}
    return {"_comment": "Généré par tools/build_data.py depuis "
                        f"common/doctrines/subdoctrines/land ({source['version']}) : "
                        "sous-doctrines qui débloquent des tactiques (active = no).",
            "tracks": DOCTRINE_TRACKS, "doctrines": doctrines}


def _get(block, key, default=None):
    found = default
    for k, v in block:
        if k == key:
            found = v
    return found


def _phase(value) -> str:
    return "default" if value is False or value in (None, "no") else str(value)


class TacticConverter:
    """``combat_tactics.txt`` -> schéma de ``data/tactics.json``."""

    def __init__(self, source: dict):
        self.names = source["names"]
        self.unsupported: dict[str, set[str]] = {}

    def trait(self, trait_id: str) -> str:
        return _name(self.names, trait_id)

    def condition(self, key: str, value, tactic: str) -> dict | None:
        if key in ("is_attacker", "phase"):
            return None
        if key in ("OR", "AND", "NOT"):
            items = [c for k, v in value if k for c in [self.condition(k, v, tactic)] if c]
            if not items:          # bloc qui ne portait que des phases
                return None
            if key == "OR":
                return {"any": items}
            if key == "AND":
                return {"all": items}
            return {"not": {"any": items}}
        simple = {
            "skill>": ("skill_gt", value), "skill<": ("skill_lt", value),
            "skill": ("skill_gt", value - 1 if isinstance(value, (int, float)) else value),
            "skill_advantage>": ("skill_advantage_gt", value),
            "skill_advantage": ("skill_advantage_gt",
                                value - 1 if isinstance(value, (int, float)) else value),
            "hardness>": ("hardness_gt", value),
            "frontage_full": ("frontage_full", bool(value)),
            "has_reserves": ("reserves_available", bool(value)),
            "is_fighting_in_terrain": ("terrain", value),
        }
        if key in simple:
            k, v = simple[key]
            return {k: v}
        if key == "hardness<":
            return {"not": {"hardness_gt": value}}
        if key == "has_trait":
            return {"trait": self.trait(value)}
        if key == "has_combat_modifier" and value == "river_crossing":
            return {"river": True}            # bataille avec franchissement de rivière
        # condition non modélisée : toujours fausse (tactique indisponible)
        self.unsupported.setdefault(f"{key} = {value}", set()).add(tactic)
        return {key: value}

    def conditions(self, block: list, tactic: str) -> dict | None:
        items = [c for k, v in block or [] if k for c in [self.condition(k, v, tactic)] if c]
        if not items:
            return None
        return items[0] if len(items) == 1 else {"all": items}

    def convert(self, source: dict) -> dict:
        unlocks = doctrine_unlocks(source)
        self.locked: list[str] = []      # « active = no » sans doctrine qui la débloque
        blocks = []
        for k, b in source["tactics"]:
            if not (k and k.startswith("tactic_")):
                continue
            if _get(b, "active") is False and k not in unlocks:
                self.locked.append(k)
                continue
            blocks.append((k, b))
        phases_block = _get(source["tactics"], "phases", [])
        phases = ["default"] + [v for _, v in phases_block]
        labels = {}
        for tid, body in blocks:
            labels[tid] = _name(self.names, tid)
        # noms uniques : un libellé partagé reçoit sa phase entre parenthèses
        counts: dict[str, int] = {}
        for label in labels.values():
            counts[label] = counts.get(label, 0) + 1
        final = {}
        for tid, body in blocks:
            label = labels[tid]
            if counts[label] > 1:
                phase = _phase(_get(_get(body, "trigger", []), "phase"))
                label = f"{label} ({PHASE_LABELS.get(phase, phase).lower()})"
            final[tid] = label
        seen: set[str] = set()
        for tid in list(final):
            if final[tid] in seen:
                final[tid] = f"{final[tid]} [{tid[len('tactic_'):]}]"
            seen.add(final[tid])

        tactics = []
        for tid, body in blocks:
            trigger = _get(body, "trigger", [])
            phase_values = [v for k, v in trigger if k == "phase"]
            # phases données dans un OU (« phase = main  phase = thunder_run »)
            for k, v in trigger:
                if k == "OR" and v and all(kk == "phase" for kk, _ in v):
                    phase_values += [vv for _, vv in v]
            entry = {"name": final[tid],
                     "side": "attacker" if _get(body, "is_attacker") else "defender",
                     "weight": 4}
            base = _get(body, "base", [])
            entry["weight"] = _get(base, "factor", 4)
            rules = []
            for k, modifier in base:
                if k != "modifier":
                    continue
                cond = self.conditions([(kk, vv) for kk, vv in modifier
                                        if kk not in ("add", "factor")], tid)
                rule = {"if": cond or {}}
                if _get(modifier, "add") is not None:
                    rule["add"] = _get(modifier, "add")
                if _get(modifier, "factor") is not None:
                    rule["mult"] = _get(modifier, "factor")
                rules.append(rule)
            cond = self.conditions(trigger, tid)
            if _get(body, "active") is False:      # débloquée par une doctrine
                needed = {"doctrine": sorted(unlocks[tid])}
                cond = {"all": [cond, needed]} if cond else needed
            if cond:
                entry["trigger"] = cond
            countered = [final[v] for k, v in body if k == "countered_by" and v in final]
            if countered:
                entry["countered_by"] = countered
            for game_key, key in (("attacker", "attacker_damage"), ("defender", "defender_damage"),
                                  ("combat_width", "width"),
                                  ("attacker_movement_speed", "movement")):
                if _get(body, game_key):
                    entry[key] = _get(body, game_key)
            if _get(body, "phase") is not None:
                entry["begins_phase"] = _phase(_get(body, "phase"))
            if rules:
                entry["weight_rules"] = rules
            entry["jeu"] = tid
            for phase in ([_phase(v) for v in phase_values] if phase_values else phases):
                tactics.append({**entry, "phase": phase})
        return {"phases": {p: PHASE_LABELS.get(p, p) for p in phases},
                "tactics": tactics}


def build_tactics(source: dict) -> tuple[dict, dict]:
    converter = TacticConverter(source)
    data = converter.convert(source)
    data = {"_comment": "Généré par tools/build_data.py depuis common/combat_tactics.txt "
                        f"({source['version']}). Ne pas éditer à la main.", **data}
    unsupported = {k: sorted(v) for k, v in converter.unsupported.items()}
    return data, unsupported, converter.locked


# ------------------------------------------------- terrains, météo, traits

LAND_TERRAINS = ("plains", "forest", "hills", "mountain", "jungle", "marsh", "desert",
                 "urban", "supercity")


def build_terrains(source: dict) -> dict:
    categories = dict(_get(source["terrain"], "categories", []))
    terrains = []
    for tid in LAND_TERRAINS:
        body = categories[tid]
        units = dict(_get(body, "units", []) or [])
        forts = dict(_get(body, "buildings_max_level", []) or [])
        terrains.append({
            "id": tid, "nom": _name(source["names"], tid),
            "combat_width": _get(body, "combat_width", 0),
            "extra_width_per_direction": _get(body, "combat_support_width", 0),
            "movement_cost": _get(body, "movement_cost", 1),
            "attrition": _get(body, "attrition", 0),
            "attack_modifier": units.get("attack", 0),
            "defense_modifier": units.get("defence", 0),
            "enemy_air_mitigation": -_get(body, "enemy_army_bonus_air_superiority_factor", 0),
            "max_fort": forts.get("bunker", 0),
        })
    return {"_comment": "Généré par tools/build_data.py depuis common/terrain/00_terrain.txt "
                        f"({source['version']}). combat_support_width = largeur par direction "
                        "d'attaque supplémentaire.", "terrains": terrains}


# id du calculateur -> (modificateur statique du jeu, nom)
WEATHER_IDS = {
    "clear": (None, "Dégagé"), "rain_light": ("weather_rain_light", "Pluie"),
    "rain_heavy": ("weather_rain_heavy", "Orage"), "snow": ("weather_snow", "Chute de neige"),
    "blizzard": ("weather_blizzard", "Blizzard"), "sandstorm": ("weather_sandstorm", "Tempête de sable"),
    "mud": ("weather_mud", "Boue"), "ground_snow_medium": ("weather_ground_snow_medium", "Neige au sol"),
    "ground_snow_high": ("weather_ground_snow_high", "Neige profonde"), "flooded": ("flooded", "Inondation"),
}
# Transitions de la météo dynamique : aucune table dans les fichiers (le jeu
# simule la météo par région) ; poids approximatifs, librement modifiables.
WEATHER_TRANSITIONS = {
    "clear": {"clear": 60, "rain_light": 20, "snow": 12, "sandstorm": 8},
    "rain_light": {"rain_light": 40, "clear": 30, "rain_heavy": 20, "mud": 10},
    "rain_heavy": {"rain_heavy": 25, "rain_light": 50, "clear": 15, "mud": 10},
    "snow": {"snow": 40, "clear": 25, "blizzard": 20, "ground_snow_medium": 15},
    "blizzard": {"blizzard": 30, "snow": 45, "ground_snow_high": 15, "clear": 10},
    "sandstorm": {"sandstorm": 30, "clear": 70},
    "ground_snow_medium": {"ground_snow_medium": 45, "snow": 25, "ground_snow_high": 20, "clear": 10},
    "ground_snow_high": {"ground_snow_high": 45, "ground_snow_medium": 35, "blizzard": 20},
    "mud": {"mud": 45, "clear": 30, "rain_light": 25},
    "flooded": {"flooded": 35, "rain_light": 40, "clear": 25},
}
TEMPERATURE_IDS = {
    "normal": (None, "Normale"), "very_cold": ("weather_very_cold", "Très froid"),
    "extreme_cold": ("weather_extreme_cold", "Froid extrême"),
    "very_hot": ("weather_very_hot", "Très chaud"), "extreme_hot": ("weather_extreme_hot", "Chaleur extrême"),
}


def build_weather(source: dict) -> tuple[dict, dict]:
    modifiers = {k: dict(v) for k, v in source["static_modifiers"]}
    conditions = []
    for wid, (key, name) in WEATHER_IDS.items():
        m = modifiers.get(key, {})
        conditions.append({"id": wid, "nom": name,
                           "attack": m.get("army_attack_factor", 0),
                           "breakthrough": m.get("breakthrough_factor", 0),
                           "defense": m.get("army_defence_factor", 0),
                           "attacker_speed": m.get("army_attack_speed_factor",
                                                   m.get("army_speed_factor", 0))})
    levels = []
    for tid, (key, name) in TEMPERATURE_IDS.items():
        m = modifiers.get(key, {})
        levels.append({"id": tid, "nom": name, "attack": m.get("army_attack_factor", 0),
                       "speed": m.get("army_speed_factor", 0),
                       "breakthrough": m.get("breakthrough_factor", 0)})
    origin = f"common/modifiers/00_static_modifiers.txt ({source['version']})"
    weather = {"_comment": f"Généré par tools/build_data.py depuis {origin}.",
               "conditions": conditions,
               "_transitions_comment": "Météo dynamique : aucune table dans les fichiers du "
                                       "jeu ; poids approximatifs, librement modifiables.",
               "transitions": WEATHER_TRANSITIONS}
    temperature = {"_comment": f"Généré par tools/build_data.py depuis {origin}.",
                   "levels": levels}
    return weather, temperature


def build_traits(source: dict) -> dict:
    """Traits de généraux d'armée (noms utilisés par les tactiques)."""
    names = []
    for tid, body in source["traits"].items():
        kind = _get(body, "type")
        kinds = [v for _, v in kind] if isinstance(kind, list) else [kind]
        if any(k in ("all", "land", "corps_commander", "field_marshal") for k in kinds):
            names.append(_name(source["names"], tid))
    return {"_comment": "Généré par tools/build_data.py depuis common/unit_leader "
                        f"({source['version']}).", "traits": sorted(set(names))}


ROLE_LABELS = {
    "garrison": "Garnison", "Militia": "Milice", "L_Inf": "Infanterie légère",
    "marines": "Marines", "Special_Forces": "Forces spéciales",
    "Air_helicopters": "Assaut aérien", "Air_mech": "Aéroporté mécanisé",
    "infantry": "Infanterie motorisée", "apc_mechanized": "Mécanisée (VTT)",
    "ifv_mechanized": "Mécanisée (VCI)", "armor": "Blindée",
}


def build_examples(source: dict, kept: list[str]) -> dict:
    """Compositions des modèles de divisions de l'IA (``MD_generic.txt``),
    hors quartiers généraux ; la disposition et les stats sont calculées par
    ``persistence/examples.py``."""
    examples = []
    for role_id, body in source["ai_templates"].get("MD_generic", []):
        if not isinstance(body, list):
            continue
        role = _get(body, "role")
        if role not in ROLE_LABELS:
            continue
        for key, template in body:
            target = _get(template, "target_template") if isinstance(template, list) else None
            if not target:
                continue
            units = {"battalions": _get(target, "regiments", []) or [],
                     "support": _get(target, "support", []) or [],
                     "regimental": _get(target, "regimental_support", []) or []}
            missing = [u for part in units.values() for u, _ in part if u not in kept]
            if missing:
                continue
            examples.append({
                "id": key, "role": ROLE_LABELS[role],
                "nom": key.replace("_", " ").strip().capitalize(),
                "battalions": [[u, n] for u, n in units["battalions"]],
                "support": [u for u, _ in units["support"]],
                "regimental": [[u, n] for u, n in units["regimental"]],
            })
    return {"_comment": "Généré par tools/build_data.py depuis common/ai_templates/"
                        f"MD_generic.txt ({source['version']}).", "examples": examples}


def build_experience(rules: dict) -> dict:
    """Niveaux d'expérience : 1 + nombre de seuils UNIT_EXP_LEVELS ; bonus du
    niveau i = (i − 1) × EXPERIENCE_COMBAT_FACTOR (règle déduite : elle redonne
    −25/0/+25/+50/+75 % en vanilla avec 0,25)."""
    factor = rules["experience_combat_factor"]
    levels = []
    for i in range(len(rules["experience_levels"]) + 1):
        bonus = round((i - 1) * factor * 100, 4)
        levels.append({"id": f"exp_{i + 1}", "nom": f"Niveau {i + 1} ({bonus:+g} %)",
                       "bonus": bonus})
    return {"_comment": "Généré par tools/build_data.py. Bonus du niveau i (0 à n) = "
                        "(i − 1) × EXPERIENCE_COMBAT_FACTOR : règle déduite (aucun fichier ne "
                        "l'écrit), cohérente avec les valeurs vanilla.", "levels": levels}


# ------------------------------------------------------------ construction

def excluded_reason(uid: str) -> str | None:
    for pattern, why in EXCLUDED_PATTERNS:
        if re.search(pattern, uid):
            return why
    return None


def variant_year(eid: str, item: dict, source: dict) -> int | None:
    """Année d'une variante ; à défaut, celle de sa technologie (décision D12)."""
    year = item.get("year")
    return year if isinstance(year, int) else source["tech_years"].get(eid)


def build_equipment(source: dict, archetypes: set[str]) -> dict[str, list[dict]]:
    """Variantes génériques datées de chaque archétype (sans concepteur)."""
    raw = source["equipment"]
    names = source["names"]
    table: dict[str, list[dict]] = {}
    for archetype in sorted(archetypes):
        base = raw.get(archetype, {"stats": {}})
        variants = []
        for eid, item in raw.items():
            if item.get("archetype") != archetype or item.get("designer"):
                continue
            year = variant_year(eid, item, source)
            if year is None:
                continue
            # une variante hérite de son archétype tout ce qu'elle ne redéfinit pas
            stats = {**base["stats"], **item["stats"]}
            variant = {"id": eid, "year": year, "nom": _name(names, eid),
                       "stats": {new: stats[old] for old, new in _EQUIPMENT_KEYS.items()
                                 if old in stats}}
            by_country = source["variant_names"].get(eid)
            if by_country:
                variant["pays"] = {tag: by_country[tag].strip() for tag in sorted(by_country)}
            variants.append(variant)
        if variants:
            table[archetype] = sorted(variants, key=lambda v: (v["year"], v["id"]))
    return table


def select_units(source: dict) -> tuple[list[str], dict[str, str], dict]:
    """Unités retenues, unités écartées (raison) et table d'équipement."""
    excluded: dict[str, str] = {}
    kept = []
    for uid in source["units"]:
        why = excluded_reason(uid)
        if why:
            excluded[uid] = why
        else:
            kept.append(uid)
    needed = {a for uid in kept for a in source["units"][uid]["need"]}
    table = build_equipment(source, needed)
    for uid in list(kept):
        missing = [a for a in source["units"][uid]["need"] if a not in table]
        if missing:
            excluded[uid] = ("équipement sans variante générique datée ("
                             + ", ".join(missing) + ")")
            kept.remove(uid)
    needed = {a for uid in kept for a in source["units"][uid]["need"]}
    return kept, excluded, {a: v for a, v in table.items() if a in needed}


def build_unit(uid: str, source: dict, table: dict, first_year: int) -> dict:
    unit = source["units"][uid]
    names = source["names"]
    stats = unit["stats"]
    support = unit["group"] == "support"
    regimental = support and unit.get("divisional") is False
    modifiers = {new: stats[old] for old, new in _MODIFIER_KEYS.items() if old in stats}
    fuel_mult = unit.get("effects", {}).get("own_equipment_fuel_consumption_mult")
    if fuel_mult is not None:
        modifiers["fuel_mult"] = fuel_mult
    transport = unit.get("transport", "")
    computed = compute(unit["need"], transport, modifiers, table, first_year)
    affects_speed = unit.get("affects_speed") is not False and not regimental
    entry = {
        "id": uid, "jeu": uid, "nom": _name(names, uid),
        "group": "regimentaire" if regimental else ("soutien" if support else unit["group"]),
        "categorie_colonne": unit["group"], "line": not support,
        "width": stats.get("combat_width", 0), "hp": stats["max_strength"],
        "org": stats["max_organisation"],
        **{k: computed[k] for k in ("soft", "hard", "air", "defense", "breakthrough",
                                    "armor", "piercing", "hardness", "speed")},
    }
    if "category_artillery" in unit["categories"] or "artillery" in unit["types"]:
        entry["artillery"] = True
    if stats.get("recon"):
        entry["recon"] = stats["recon"]
    if stats.get("initiative"):
        entry["initiative"] = stats["initiative"]
    if unit.get("same_support_type"):
        entry["exclusion"] = ",".join(unit["same_support_type"])
    if regimental:
        entry["regimental"] = True
        entry["allowed_columns"] = unit.get("allowed_battalion_groups", [])
    if support and affects_speed:
        entry["slows_division"] = True
        if not computed["speed"]:
            entry["note"] = "Vitesse non définie dans les fichiers (ne ralentit pas ici)."
    if not support and not affects_speed:
        entry["ignores_speed"] = True
    special = _special(unit, modifiers, names)
    if special:
        entry["special"] = special
    entry.update({
        "manpower": stats.get("manpower", 0), "training_days": stats.get("training_time", 0),
        "ic_cost": computed["ic_cost"], "supply_use": stats.get("supply_consumption", 0),
        "fuel_capacity": computed["fuel_capacity"], "fuel_use": computed["fuel_use"],
        "categories": unit["categories"], "need": unit["need"],
    })
    if transport:
        entry["transport"] = transport
    if modifiers:
        entry["modifiers"] = modifiers
    if unit.get("battalion_mult"):
        entry["battalion_mult"] = unit["battalion_mult"]
    if unit.get("terrain"):
        entry["terrain"] = unit["terrain"]
    return {k: (int(v) if isinstance(v, float) and v.is_integer() else v)
            for k, v in entry.items()}


def generations(table: dict) -> list[tuple[str, str, int]]:
    """« basic » = première année où tout existe, puis chaque année où une
    variante apparaît."""
    years = sorted({v["year"] for variants in table.values() for v in variants})
    first = years[0]
    return [("basic", f"Équipement de base ({first})", first)] + [
        (str(y), f"Équipement de {y}", y) for y in years[1:]]


def build() -> dict:
    """Contenu de chaque fichier produit, et rapport des unités écartées."""
    source = json.loads(SOURCE.read_text(encoding="utf-8"))
    kept, excluded, table = select_units(source)
    gens = generations(table)
    units = [build_unit(uid, source, table, gens[0][2]) for uid in kept]
    comment = (f"Généré par tools/build_data.py depuis les fichiers du jeu "
               f"({source['version']}). Ne pas éditer à la main.")
    tags = sorted({t for variants in table.values() for v in variants for t in v.get("pays", {})})
    rules = build_rules(source)
    tactics, unsupported, locked = build_tactics(source)
    weather, temperature = build_weather(source)
    return {
        "tactics": tactics, "unsupported_conditions": unsupported, "locked_tactics": locked,
        "doctrines": build_doctrines(source),
        "examples": build_examples(source, kept),
        "terrains": build_terrains(source), "weather": weather, "temperature": temperature,
        "leader_traits": build_traits(source), "experience": build_experience(rules),
        "battalions": units,
        "equipment": {"_comment": comment,
                      "generations": [{"id": i, "nom": n, "year": y} for i, n, y in gens],
                      "equipment": table},
        "rules": rules,
        "countries": {"_comment": comment,
                      "countries": {t: source["countries"].get(t, t) for t in tags}},
        "excluded": excluded,
        "version": source["version"],
    }


def _dumps(value) -> str:
    return json.dumps(value, ensure_ascii=False)


def write(result: dict) -> None:
    comment = result["equipment"]["_comment"] + (
        " Stats : première génération d'équipement ; unités génériques, sans "
        "concepteur de chars.")
    BATTALIONS.write_text(
        f'{{\n  "_comment": {_dumps(comment)},\n  "battalions": [\n'
        + ",\n".join("    " + _dumps(u) for u in result["battalions"]) + "\n  ]\n}\n",
        encoding="utf-8")
    equipment = result["equipment"]
    blocks = [f'    {_dumps(arch)}: [\n' + ",\n".join("      " + _dumps(v) for v in variants)
              + "\n    ]" for arch, variants in equipment["equipment"].items()]
    gens = ",\n".join("    " + _dumps(g) for g in equipment["generations"])
    EQUIPMENT.write_text(
        f'{{\n  "_comment": {_dumps(equipment["_comment"])},\n  "generations": [\n'
        f'{gens}\n  ],\n  "equipment": {{\n' + ",\n".join(blocks) + "\n  }\n}\n",
        encoding="utf-8")
    RULES.write_text(json.dumps(result["rules"], ensure_ascii=False, indent=2) + "\n",
                     encoding="utf-8")
    COUNTRIES.write_text(json.dumps(result["countries"], ensure_ascii=False, indent=2) + "\n",
                         encoding="utf-8")
    TACTICS.write_text(
        f'{{\n  "_comment": {_dumps(result["tactics"]["_comment"])},\n'
        f'  "phases": {_dumps(result["tactics"]["phases"])},\n  "tactics": [\n'
        + ",\n".join("    " + _dumps(t) for t in result["tactics"]["tactics"]) + "\n  ]\n}\n",
        encoding="utf-8")
    for path, key in ((TERRAINS, "terrains"), (WEATHER, "weather"), (DOCTRINES, "doctrines"),
                      (EXAMPLES, "examples"),
                      (TEMPERATURE, "temperature"), (TRAITS, "leader_traits"),
                      (EXPERIENCE, "experience")):
        path.write_text(json.dumps(result[key], ensure_ascii=False, indent=2) + "\n",
                        encoding="utf-8")


def main(argv: list[str]) -> int:
    result = build()
    units = result["battalions"]
    line = sum(1 for u in units if u["line"])
    regimental = sum(1 for u in units if u.get("regimental"))
    print(f"{result['version']} : {line} bataillons de ligne, "
          f"{len(units) - line - regimental} compagnies de soutien, "
          f"{regimental} soutiens régimentaires.")
    for uid, why in result["excluded"].items():
        print(f"  écarté : {uid} — {why}")
    tactics = result["tactics"]["tactics"]
    print(f"{len({t['jeu'] for t in tactics})} tactiques ({len(tactics)} entrées par phase), "
          f"{len(result['tactics']['phases'])} phases.")
    for tid in result["locked_tactics"]:
        print(f"  tactique écartée : {tid} — « active = no » et débloquée par aucune "
              f"doctrine terrestre (technologie de scénario spécial, ou jamais)")
    for cond, names in result["unsupported_conditions"].items():
        print(f"  condition non modélisée (toujours fausse) : {cond} — {', '.join(names)}")
    if "--check" not in argv:
        write(result)
        print("Écrits : data/battalions.json, equipment.json, rules.json, countries.json, "
              "tactics.json, terrains.json, weather.json, temperature.json, "
              "leader_traits.json, experience.json")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
