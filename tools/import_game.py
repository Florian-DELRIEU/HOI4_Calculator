"""Extrait des fichiers du jeu et d'un mod tout ce dont le calculateur a besoin.

    python tools/import_game.py --game "F:/SteamLibrary/steamapps/common/Hearts of Iron IV" ^
        --mod "F:/SteamLibrary/steamapps/workshop/content/394360/2777392649"

Les fichiers sont superposés comme le fait le jeu : un dossier listé en
``replace_path`` dans le ``descriptor.mod`` du mod remplace tout le dossier du
jeu ; sinon un fichier du mod remplace le fichier du jeu de même nom. Les
defines = ``00_defines.lua`` du jeu, puis les lignes ``NDefines.X.Y = …`` du mod.

Écrit ``tools/sources/md_concepteur.json`` : versions, defines ``NMilitary``,
unités terrestres, équipements requis, tactiques, terrains, météo,
acclimatation, traits de généraux, modèles de divisions de l'IA et noms
(localisation française, repli anglais). Aucune dépendance hors bibliothèque
standard. ``tools/build_data.py`` construit ensuite les fichiers de ``data/``.
"""
from __future__ import annotations

import json
import math
import re
import sys
from pathlib import Path

OUTPUT = Path(__file__).resolve().parent / "sources" / "md_concepteur.json"

TERRAINS = ("forest", "hills", "mountain", "jungle", "marsh", "plains", "desert",
            "urban", "supercity", "river", "amphibious", "fort")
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
    ``(None, valeur)``. Les clés répétées sont conservées dans l'ordre. Une
    comparaison garde son opérateur dans la clé (``skill > 2`` -> ``"skill>"``)."""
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
                if tokens[pos] != "=":
                    token += tokens[pos]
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


# ------------------------------------------------------- superposition

class Layers:
    """Fichiers du jeu et du mod, superposés comme le fait le jeu."""

    def __init__(self, game: Path, mod: Path | None):
        self.game, self.mod = game, mod
        self.replaced: set[str] = set()
        if mod is not None:
            descriptor = (mod / "descriptor.mod").read_text(encoding="utf-8-sig", errors="replace")
            self.replaced = {m.strip("/").replace("\\", "/") for m in
                             re.findall(r'replace_path\s*=\s*"([^"]+)"', descriptor)}

    def files(self, folder: str, pattern: str = "*.txt") -> list[Path]:
        """Fichiers retenus d'un dossier (non récursif), triés par nom."""
        chosen: dict[str, Path] = {}
        if folder.strip("/") not in self.replaced:
            for path in (self.game / folder).glob(pattern):
                chosen[path.name] = path
        if self.mod is not None:
            for path in (self.mod / folder).glob(pattern):
                chosen[path.name] = path
        return [chosen[name] for name in sorted(chosen)]

    def file(self, relative: str) -> Path | None:
        folder, _, name = relative.rpartition("/")
        return next((p for p in self.files(folder, name)), None)


def _read(path: Path) -> list:
    return parse(path.read_text(encoding="utf-8-sig", errors="replace"))


def as_json(block):
    """Structure de ``parse`` -> listes JSON ``[clé, valeur]`` (valeurs typées)."""
    if isinstance(block, list):
        return [[k, as_json(v)] for k, v in block]
    return number(block)


# ------------------------------------------------------------ unités

def extract_units(layers: Layers) -> dict:
    units: dict[str, dict] = {}
    for path in layers.files("common/units"):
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


def extract_equipment(layers: Layers) -> dict:
    equipment: dict[str, dict] = {}
    duplicates: list[tuple[str, list]] = []
    for path in layers.files("common/units/equipment"):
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
                # châssis du concepteur de chars : variante d'un fichier
                # « *tank_chassis.txt » (hors archétype) ou équipement à modules
                if ((path.name.endswith("tank_chassis.txt") and not item.get("is_archetype")
                     and not path.name.startswith(("x_", "MD_x_")))
                        or get(body, "module_slots") is not None):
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


# ------------------------------------------------------------ defines

_LUA_TOKEN = re.compile(r'"(?:\\.|[^"\\])*"|[A-Za-z_][A-Za-z_0-9.]*|-?\d+(?:\.\d+)?|[{}=,]')


def _lua_tokens(text: str) -> list[str]:
    text = re.sub(r"--\[\[.*?\]\]", " ", text, flags=re.S)
    return _LUA_TOKEN.findall(re.sub(r"--[^\n]*", " ", text))


def _lua_value(tokens: list[str], pos: int):
    token = tokens[pos]
    if token != "{":
        return number(token.strip('"')), pos + 1
    pos += 1
    table: dict = {}
    items: list = []
    while tokens[pos] != "}":
        if tokens[pos] == ",":
            pos += 1
            continue
        if pos + 1 < len(tokens) and tokens[pos + 1] == "=":
            key = tokens[pos]
            value, pos = _lua_value(tokens, pos + 2)
            table[key] = value
        else:
            value, pos = _lua_value(tokens, pos)
            items.append(value)
    return (table if table else items), pos + 1


def extract_defines(layers: Layers) -> dict:
    """Defines fusionnés : ``{namespace: {clé: valeur}}``."""
    base = (layers.game / "common" / "defines" / "00_defines.lua").read_text(
        encoding="utf-8-sig", errors="replace")
    tokens = _lua_tokens(base)
    start = tokens.index("NDefines")
    defines, _ = _lua_value(tokens, start + 2)
    for path in layers.files("common/defines", "*.lua"):
        if path.name == "00_defines.lua":
            continue
        tokens = _lua_tokens(path.read_text(encoding="utf-8-sig", errors="replace"))
        pos = 0
        while pos < len(tokens):
            token = tokens[pos]
            if token.startswith("NDefines.") and pos + 1 < len(tokens) and tokens[pos + 1] == "=":
                parts = token.split(".")
                value, pos = _lua_value(tokens, pos + 2)
                if len(parts) == 3:
                    defines.setdefault(parts[1], {})[parts[2]] = value
                continue
            pos += 1
    return defines


# ------------------------------------------------------------ autres données

def extract_raw(layers: Layers, relative: str):
    path = layers.file(relative)
    return as_json(_read(path)) if path else None


def extract_traits(layers: Layers) -> dict:
    """Traits de généraux (``leader_traits``) : champs bruts par trait."""
    traits: dict = {}
    for path in layers.files("common/unit_leader"):
        for key, body in _read(path):
            if key == "leader_traits" and isinstance(body, list):
                for tid, tbody in body:
                    if tid and isinstance(tbody, list):
                        traits[tid] = as_json(tbody)
    return traits


def extract_tech_years(layers: Layers) -> dict[str, int]:
    """Année de la technologie qui débloque chaque équipement
    (``enable_equipments`` + ``start_year``) : sert quand l'équipement lui-même
    n'a pas d'année."""
    years: dict[str, int] = {}
    for path in layers.files("common/technologies"):
        for key, body in _read(path):
            if key != "technologies" or not isinstance(body, list):
                continue
            for tech, tbody in body:
                if not tech or not isinstance(tbody, list):
                    continue
                start = number(get(tbody, "start_year")) if get(tbody, "start_year") else None
                if not isinstance(start, int):
                    continue
                for k, v in tbody:
                    if k == "enable_equipments" and isinstance(v, list):
                        for _, equipment in v:
                            years[equipment] = start
    return years


def extract_doctrines(layers: Layers) -> dict:
    """Sous-doctrines terrestres : voie (``track``) et tactiques qu'elles
    débloquent (``enable_tactic``, récompenses de maîtrise comprises)."""
    doctrines: dict = {}

    def tactics_of(block: list) -> list[str]:
        found = []
        for k, v in block:
            if k == "enable_tactic" and isinstance(v, str):
                found.append(v)
            elif isinstance(v, list):
                found += tactics_of(v)
        return found

    for path in layers.files("common/doctrines/subdoctrines/land"):
        for did, body in _read(path):
            if did and isinstance(body, list):
                doctrines[did] = {"track": get(body, "track"),
                                  "tactics": sorted(set(tactics_of(body)))}
    # grandes doctrines terrestres (dossier « land »)
    for path in layers.files("common/doctrines/grand_doctrines"):
        for did, body in _read(path):
            if did and isinstance(body, list) and get(body, "folder") == "land":
                doctrines[did] = {"track": "grand_doctrine",
                                  "tactics": sorted(set(tactics_of(body)))}
    return doctrines


def extract_ai_templates(layers: Layers) -> dict:
    templates: dict = {}
    for path in layers.files("common/ai_templates"):
        templates[path.stem] = as_json(_read(path))
    return templates


_LOC_LINE = re.compile(r'^\s*([^#\s:"]+):\d*\s*"(.*)"\s*(?:#.*)?$')


def read_localisation(layers: Layers, language: str) -> dict[str, str]:
    """Clés de localisation d'une langue (jeu, puis mod ; le mod l'emporte)."""
    texts: dict[str, str] = {}
    roots = [layers.game / "localisation" / language]
    if layers.mod is not None:
        roots.append(layers.mod / "localisation" / language)
    for root in roots:
        for path in sorted(root.rglob("*.yml")):
            for line in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
                m = _LOC_LINE.match(line)
                if m:
                    texts[m.group(1)] = m.group(2).replace('\\"', '"')
    return texts


_TAG_KEY = re.compile(r"^([A-Z][A-Z0-9]{2})_(.+)$")


def extract_names(layers: Layers, units: dict, equipment: dict, others: set[str]) -> dict:
    """Noms utiles (français, repli anglais) : unités, équipements, noms des
    variantes par pays (``<TAG>_<variante>``), pays, tactiques, traits…"""
    french = read_localisation(layers, "french")
    english = read_localisation(layers, "english")
    merged = {**english, **french}
    wanted = set(units) | set(equipment) | others
    names = {k: merged[k] for k in wanted if k in merged}
    by_country: dict[str, dict[str, str]] = {}
    for key, text in merged.items():
        m = _TAG_KEY.match(key)
        if m and m.group(2) in equipment:
            by_country.setdefault(m.group(2), {})[m.group(1)] = text
    countries = {}
    for tag in sorted({t for v in by_country.values() for t in v}):
        for suffix in ("", "_neutrality", "_democratic", "_DEF", "_neutrality_DEF"):
            if tag + suffix in merged:
                countries[tag] = merged[tag + suffix]
                break
    return {"names": names, "variant_names": by_country, "countries": countries}


def _version(path: Path, pattern: str) -> str:
    if not path.exists():
        return "?"
    m = re.search(pattern, path.read_text(encoding="utf-8-sig", errors="replace"))
    return m.group(1) if m else "?"


def extract(game: Path, mod: Path | None) -> dict:
    layers = Layers(game, mod)
    units = extract_units(layers)
    equipment = extract_equipment(layers)
    # Ne garder que les équipements utiles : archétypes requis et leurs variantes.
    needed = {a for u in units.values() for a in u["need"]}
    needed |= {u["transport"] for u in units.values() if "transport" in u}
    kept = {eid: e for eid, e in equipment.items()
            if eid in needed or e.get("archetype") in needed}
    tactics = extract_raw(layers, "common/combat_tactics.txt")
    terrain = extract_raw(layers, "common/terrain/00_terrain.txt")
    traits = extract_traits(layers)
    doctrines = extract_doctrines(layers)
    others = {k for k, _ in (tactics or []) if k}
    others |= set(doctrines)
    others |= set(traits)
    for key, body in terrain or []:
        if key == "categories":
            others |= {k for k, _ in body if k}
    others |= {f"UNIT_EXPERIENCE_LEVEL_{i}" for i in range(12)}
    others |= {c for u in units.values() for c in u["categories"]}
    others |= {k for k, _ in (extract_raw(layers, "common/weather.txt") or []) if k}
    game_version = _version(game / "launcher-settings.json", r'"rawVersion"\s*:\s*"([^"]+)"')
    mod_name = _version(mod / "descriptor.mod", r'name\s*=\s*"([^"]+)"') if mod else "aucun"
    mod_version = _version(mod / "descriptor.mod", r'version\s*=\s*"([^"]+)"') if mod else "?"
    return {
        "version": f"{mod_name} {mod_version} sur HOI4 {game_version}",
        "game_version": game_version, "mod_version": mod_version,
        "defines": {ns: values for ns, values in extract_defines(layers).items()
                    if ns in ("NMilitary", "NNavy")},
        "units": units,
        "equipment": kept,
        "tech_years": {e: y for e, y in extract_tech_years(layers).items() if e in kept},
        "tactics": tactics,
        "terrain": terrain,
        "weather": extract_raw(layers, "common/weather.txt"),
        "static_modifiers": [[k, v] for k, v in
                             extract_raw(layers, "common/modifiers/00_static_modifiers.txt") or []
                             if k and (k.startswith("weather_") or k == "flooded")],
        "acclimatation": extract_raw(layers, "common/acclimatation.txt"),
        "traits": traits,
        "doctrines": doctrines,
        "ai_templates": extract_ai_templates(layers),
        **extract_names(layers, units, kept, others),
    }


def main(argv: list[str]) -> int:
    import argparse
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--game", required=True, type=Path)
    parser.add_argument("--mod", type=Path)
    args = parser.parse_args(argv)
    if not (args.game / "common" / "units").is_dir():
        print("dossier du jeu introuvable :", args.game)
        return 2
    data = extract(args.game, args.mod)
    OUTPUT.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n",
                      encoding="utf-8", newline="\n")
    print(f"{data['version']} : {len(data['units'])} unités, "
          f"{len(data['equipment'])} équipements, {len(data['names'])} noms -> {OUTPUT.name}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
