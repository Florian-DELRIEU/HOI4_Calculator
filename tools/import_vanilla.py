"""Extrait des fichiers du jeu tout ce dont le concepteur de divisions a besoin.

    python tools/import_vanilla.py "F:/SteamLibrary/steamapps/common/Hearts of Iron IV"

Écrit ``tools/sources/vanilla_concepteur.json`` : version du jeu, defines utiles,
unités terrestres (``common/units/*.txt``) et équipements qu'elles requièrent
(``common/units/equipment/*.txt``). Aucune dépendance hors bibliothèque standard.

``tools/build_data.py`` construit ensuite ``data/battalions.json`` et
``data/equipment.json`` à partir de ce fichier : le jeu n'est nécessaire que
pour relancer l'extraction (nouvelle version).
"""
from __future__ import annotations

import json
import math
import re
import sys
from pathlib import Path

OUTPUT = Path(__file__).resolve().parent / "sources" / "vanilla_concepteur.json"

TERRAINS = ("forest", "hills", "mountain", "jungle", "marsh", "plains", "desert",
            "urban", "river", "amphibious", "fort")
UNIT_STATS = ("max_strength", "max_organisation", "default_morale", "combat_width",
              "manpower", "training_time", "suppression", "weight",
              "supply_consumption", "maximum_speed", "recon", "initiative",
              "soft_attack", "hard_attack", "air_attack", "defense", "breakthrough",
              "armor_value", "ap_attack", "hardness", "fuel_consumption",
              "fuel_consumption_factor", "fuel_capacity")
EQUIPMENT_STATS = ("soft_attack", "hard_attack", "air_attack", "defense",
                   "breakthrough", "armor_value", "ap_attack", "hardness",
                   "maximum_speed", "build_cost_ic", "fuel_consumption",
                   "fuel_capacity", "reliability")
DEFINES = ("ARMOR_VS_AVERAGE", "PEN_VS_AVERAGE", "MAX_DIVISION_BRIGADE_WIDTH",
           "MAX_DIVISION_BRIGADE_HEIGHT", "MIN_DIVISION_BRIGADE_HEIGHT",
           "MAX_DIVISION_SUPPORT_HEIGHT", "FUEL_CAPACITY_DEFAULT_HOURS",
           "MAX_REGIMENTAL_SUPPORT_WIDTH", "MAX_REGIMENTAL_SUPPORT_HEIGHT")

_STRUCTURAL = {"priority", "ai_priority", "reliability_factor_display"}

# ------------------------------------------------------- script Paradox

_TOKEN = re.compile(r'"(?:\\.|[^"\\])*"|[{}]|[<>]=?|=|[^\s{}=<>"#]+')


def tokenize(text: str) -> list[str]:
    tokens: list[str] = []
    for line in text.splitlines():
        # un « # » entre guillemets n'ouvre pas un commentaire
        cut, quoted = len(line), False
        for i, char in enumerate(line):
            if char == '"':
                quoted = not quoted
            elif char == "#" and not quoted:
                cut = i
                break
        tokens.extend(_TOKEN.findall(line[:cut]))
    return tokens


def parse(text: str) -> list:
    """Bloc = liste de ``(clé, valeur)`` ; une valeur sans clé donne
    ``(None, valeur)``. Les clés répétées sont conservées dans l'ordre."""
    tokens = tokenize(text)
    pos = 0

    def block() -> list:
        nonlocal pos
        items: list = []
        while pos < len(tokens):
            token = tokens[pos]
            pos += 1
            if token == "}":
                return items
            if token == "{":
                items.append((None, block()))
                continue
            if pos < len(tokens) and tokens[pos] in ("=", "<", ">", "<=", ">="):
                pos += 1
                value = tokens[pos]
                pos += 1
                if value == "{":
                    items.append((token, block()))
                else:
                    items.append((token, value.strip('"')))
            else:
                items.append((None, token.strip('"')))
        return items

    return block()


def get(block: list, key: str, default=None):
    """Dernière valeur de ``key`` (le jeu garde la dernière)."""
    found = default
    for k, v in block:
        if k == key:
            found = v
    return found


def number(value):
    if isinstance(value, str):
        if value in ("yes", "no"):
            return value == "yes"
        try:
            n = float(value)
        except ValueError:
            return value
        if not math.isfinite(n):
            return value
        return int(n) if n == int(n) else n
    return value


def words(block) -> list[str]:
    return [v for k, v in block if k is None and isinstance(v, str)] if isinstance(block, list) else []


# ------------------------------------------------------------ extraction

def _read(path: Path) -> list:
    return parse(path.read_text(encoding="utf-8-sig", errors="replace"))


def extract_units(game: Path) -> dict:
    units: dict[str, dict] = {}
    for path in sorted((game / "common" / "units").glob("*.txt")):
        for key, sub_units in _read(path):
            if key != "sub_units":
                continue
            for uid, body in sub_units:
                if uid is None or not isinstance(body, list):
                    continue
                group = get(body, "group")
                if group is None or get(body, "map_icon_category") in ("ship", "uboat", "transport"):
                    continue
                unit: dict = {
                    "file": path.name,
                    "group": group,
                    "categories": words(get(body, "categories", [])),
                    "types": words(get(body, "type", [])),
                    "stats": {s: number(get(body, s)) for s in UNIT_STATS
                              if get(body, s) is not None},
                    "need": {k: number(v) for k, v in get(body, "need", []) if k},
                }
                families = [v for k, v in body if k == "same_support_type"]
                if families:
                    unit["same_support_type"] = families   # clé répétable
                for key_ in ("transport", "affects_speed", "active",
                             "can_be_parachuted", "divisional", "regimental"):
                    if get(body, key_) is not None:
                        unit[key_] = number(get(body, key_))
                if get(body, "allowed_battalion_groups") is not None:
                    unit["allowed_battalion_groups"] = words(get(body, "allowed_battalion_groups"))
                mults = []
                for k, v in body:
                    if k == "battalion_mult":
                        entry = {kk: number(vv) for kk, vv in v if kk}
                        mults.append(entry)
                if mults:
                    unit["battalion_mult"] = mults
                # autres effets chiffrés (ravitaillement, pertes, fiabilité…) :
                # non calculés par le concepteur, repris dans l'info-bulle
                effects = {k: number(v) for k, v in body
                           if k and k not in UNIT_STATS and k not in _STRUCTURAL
                           and isinstance(v, str) and isinstance(number(v), (int, float))
                           and not isinstance(number(v), bool)}
                if effects:
                    unit["effects"] = effects
                terrain = {t: {k: number(v) for k, v in get(body, t)}
                           for t in TERRAINS if isinstance(get(body, t), list)}
                if terrain:
                    unit["terrain"] = terrain
                units[uid] = unit
    return units


def extract_equipment(game: Path) -> dict:
    equipment: dict[str, dict] = {}
    duplicates: list[tuple[str, list]] = []
    for path in sorted((game / "common" / "units" / "equipment").glob("*.txt")):
        for key, entries in _read(path):
            if key == "duplicate_archetypes":
                duplicates += [(eid, body) for eid, body in entries if eid]
            if key != "equipments":
                continue
            for eid, body in entries:
                if eid is None or not isinstance(body, list):
                    continue
                item: dict = {"file": path.name}
                for key_ in ("year", "archetype", "parent", "is_archetype", "is_buildable"):
                    if get(body, key_) is not None:
                        item[key_] = number(get(body, key_))
                item["stats"] = {s: number(get(body, s)) for s in EQUIPMENT_STATS
                                 if get(body, s) is not None}
                # variantes de ce fichier = châssis du concepteur de chars
                if path.name == "tank_chassis.txt" and not item.get("is_archetype"):
                    item["designer"] = True
                condition = get(body, "can_be_produced")
                if condition is not None:
                    item["can_be_produced"] = _flatten(condition)
                equipment[eid] = item
    # « duplicate_archetypes » : archétype copié d'un autre, avec des valeurs
    # imposées (ex. dureté des canons automoteurs). Les variantes génériques qui
    # s'y rattachent héritent de ces valeurs.
    for eid, body in duplicates:
        source = equipment.get(get(body, "archetype"))
        if source is None:
            continue
        stats = dict(source["stats"])
        for stat, change in get(body, "for_each", []):
            if stat in EQUIPMENT_STATS and isinstance(change, list):
                if get(change, "set") is not None:
                    stats[stat] = number(get(change, "set"))
        equipment[eid] = {"file": source["file"], "is_archetype": True,
                          "year": source.get("year"), "stats": stats}
    return equipment


def _flatten(block) -> str:
    if not isinstance(block, list):
        return str(block)
    return " ".join(f"{k}={{{_flatten(v)}}}" if isinstance(v, list)
                    else (f"{k}={v}" if k else str(v)) for k, v in block)


def extract_defines(game: Path) -> dict:
    text = (game / "common" / "defines" / "00_defines.lua").read_text(
        encoding="utf-8-sig", errors="replace")
    found = {}
    for name in DEFINES:
        m = re.search(rf"^\s*{name}\s*=\s*([-\d.]+)", text, re.MULTILINE)
        if m:
            found[name] = number(m.group(1))
    return found


def extract(game: Path) -> dict:
    settings = json.loads((game / "launcher-settings.json").read_text(encoding="utf-8-sig"))
    units = extract_units(game)
    equipment = extract_equipment(game)
    # Ne garder que les équipements utiles : archétypes requis et leurs variantes.
    needed = {a for u in units.values() for a in u["need"]}
    needed |= {u["transport"] for u in units.values() if "transport" in u}
    kept = {eid: e for eid, e in equipment.items()
            if eid in needed or e.get("archetype") in needed}
    return {
        "version": settings.get("version", "?"),
        "defines": extract_defines(game),
        "units": units,
        "equipment": kept,
    }


def main(argv: list[str]) -> int:
    if len(argv) != 1 or not (Path(argv[0]) / "common" / "units").is_dir():
        print("usage : python tools/import_vanilla.py <dossier d'installation de HOI4>")
        return 2
    data = extract(Path(argv[0]))
    OUTPUT.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n",
                      encoding="utf-8", newline="\n")
    print(f"{data['version']} : {len(data['units'])} unités, "
          f"{len(data['equipment'])} équipements -> {OUTPUT.name}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
