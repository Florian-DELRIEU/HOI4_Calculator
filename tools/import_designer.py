"""Extrait l'aviation, la marine et leurs concepteurs (jeu + mod).

    python tools/import_designer.py --game "<dossier de HOI4>" --mod "<dossier de MD>"

Sources : ``common/units``, ``common/terrain``, ``common/modifiers``,
``common/defines``, ``history/countries`` et ``localisation``.
Écrit dans ``data/`` :

* ``designer.json`` : cellules et coques, modules, améliorations ;
* ``planes.json`` : avions génériques du mod (jeu sans concepteur) ;
* ``models.json`` : navires et avions réels du départ de 2000, conçus par le mod,
  et navires types de l'IA ;
* ``naval.json`` : classes de navires, convoi, avaries critiques, terrains marins ;
* ``defines.json`` : constantes fusionnées NMilitary, NNavy et NAir.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from import_game import (Layers, extract_defines, extract_tech_years, get, number,  # noqa: E402
                         parse, read_localisation, words)

DATA = Path(__file__).resolve().parents[1] / "data"
EQUIPMENT = "common/units/equipment"

PLANE_STATS = ("air_attack", "air_defence", "air_agility", "maximum_speed", "air_range",
               "air_superiority", "air_ground_attack", "air_bombing",
               "naval_strike_attack", "naval_strike_targetting", "surface_detection",
               "sub_detection", "night_penalty", "weight", "thrust", "reliability",
               "fuel_consumption", "build_cost_ic")
SHIP_STATS = ("lg_attack", "lg_armor_piercing", "hg_attack", "hg_armor_piercing",
              "torpedo_attack", "sub_attack", "anti_air_attack", "armor_value",
              "max_strength", "max_organisation", "naval_speed", "naval_range",
              "surface_detection", "sub_detection", "surface_visibility",
              "sub_visibility", "reliability", "carrier_size", "submarine_carrier_size",
              "naval_light_gun_hit_chance_factor", "naval_heavy_gun_hit_chance_factor",
              "naval_torpedo_hit_chance_factor", "naval_torpedo_damage_reduction_factor",
              "naval_torpedo_enemy_critical_chance_factor", "naval_weather_penalty_factor",
              "fuel_consumption", "manpower", "build_cost_ic")

PLANE_ARCHETYPES = ("small_plane_airframe", "cv_small_plane_airframe", "medium_plane_airframe",
                    "cv_medium_plane_airframe", "large_plane_airframe")
SHIP_ARCHETYPES = ("carrier", "helicopter_operator", "battleship", "battle_cruiser", "cruiser",
                   "stealth_destroyer", "destroyer", "stealth_frigate", "frigate",
                   "stealth_corvette", "corvette", "patrol_boat", "missile_submarine",
                   "attack_submarine")
# avions sans rôle au combat, et vaisseaux de science-fiction (« Oiseau d'Arsenal »)
SKIPPED_PLANES = ("transport", "mothership")
DEFINE_SPACES = ("NMilitary", "NNavy", "NAir")
# noms absents de la localisation
TERRAIN_NAMES = {"ocean": "Océan", "water_littoral": "Eaux littorales", "water_fjords": "Fjords et archipels",
                 "water_shallow_sea": "Mer peu profonde", "water_deep_ocean": "Océan profond"}
PART_NAMES = {"damaged_flight_deck": "Pont d'envol endommagé",
              "damaged_anti_ship_missiles": "Missiles antinavires hors service",
              "damaged_guns": "Canons hors service",
              "damaged_cwis": "Défense rapprochée hors service",
              "damaged_radar_systems": "Radars endommagés",
              "damaged_engine": "Machines endommagées",
              "damaged_reactor": "Réacteur endommagé",
              "damaged_helipads": "Plateforme hélicoptère endommagée",
              "leaking_snorkel_1": "Schnorchel percé", "leaking_snorkel_2": "Schnorchel percé"}
REGION_WEATHER = {
    "clear": "Beau temps", "weather_rain_light": "Pluie légère",
    "weather_rain_heavy": "Forte pluie", "weather_snow": "Neige",
    "weather_blizzard": "Blizzard", "weather_sandstorm": "Tempête de sable",
    "weather_arctic_water": "Eaux arctiques", "night": "Nuit",
}
REGION_MODIFIERS = ("air_detection", "air_mission_efficiency", "air_bombing_targetting",
                    "carrier_traffic", "naval_hit_chance", "naval_retreat_speed",
                    "naval_speed_factor", "naval_strike", "naval_detection", "positioning",
                    "air_attack_factor")
SHIP_UNITS = ("carrier", "helicopter_operator", "battleship", "battle_cruiser", "cruiser",
              "stealth_destroyer", "destroyer", "screen_destroyer", "stealth_frigate",
              "heavy_frigate", "frigate", "stealth_corvette", "corvette", "patrol_boat",
              "missile_submarine", "attack_submarine")


# ---------------------------------------------------------------- lecture

def _read(path: Path) -> list:
    """Fichier analysé, constantes ``@nom = valeur`` remplacées."""
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    constants = dict(re.findall(r"^\s*@(\w+)\s*=\s*([-\w.]+)", text, re.M))
    text = re.sub(r"^\s*@\w+\s*=.*$", "", text, flags=re.M)
    return parse(re.sub(r"@(\w+)", lambda m: constants.get(m.group(1), m.group(0)), text))


def load_names(layers: Layers) -> dict[str, str]:
    """Noms français (repli anglais), renvois ``$autre_clé$`` résolus."""
    names = {**read_localisation(layers, "english"), **read_localisation(layers, "french")}
    for _ in range(3):
        for key, text in names.items():
            if "$" in text:
                names[key] = re.sub(r"\$([\w.]+)\$",
                                    lambda m: names.get(m.group(1), m.group(0)), text)
    return names


def load_equipment(layers: Layers) -> tuple[dict[str, list], dict[str, list]]:
    """(équipements, archétypes dupliqués) de tous les fichiers."""
    equipment: dict[str, list] = {}
    duplicates: dict[str, list] = {}
    for path in layers.files(EQUIPMENT):
        for key, entries in _read(path):
            target = {"equipments": equipment, "duplicate_archetypes": duplicates}.get(key)
            if target is not None:
                target.update((e, b) for e, b in entries if e and isinstance(b, list))
    return equipment, duplicates


class Equipment:
    def __init__(self, layers: Layers):
        self.raw, self.duplicates = load_equipment(layers)

    def up(self, eid: str) -> str | None:
        """Équipement dont ``eid`` reprend les emplacements et les modules :
        son parent, sinon son archétype."""
        body = self.raw.get(eid) or self.duplicates.get(eid) or []
        up = get(body, "parent") or get(body, "archetype")
        return up if up != eid else None

    def stat(self, eid: str, name: str):
        """Valeur de ``eid``, sinon de son archétype (règle du jeu pour les
        statistiques) ; le parent ne sert que si l'archétype n'a rien."""
        archetype = get(self.raw.get(eid, []), "archetype")
        if get(self.raw.get(eid, []), name) is None and archetype in self.raw:
            if get(self.raw[archetype], name) is not None:
                eid = archetype
        return self.inherited(eid, name)

    def inherited(self, eid: str | None, name: str):
        """Valeur de ``eid``, sinon de l'équipement qu'il prolonge."""
        while eid:
            value = get(self.raw.get(eid, []), name)
            if value is not None:
                # le jeu contient une coquille (« 250§ »)
                return number(value.rstrip("§") if isinstance(value, str) else value)
            eid = self.up(eid)
        return None

    def stats(self, eid: str, names: tuple[str, ...]) -> dict:
        found = {n: self.stat(eid, n) for n in names}
        return {n: v for n, v in found.items() if v}

    def slots(self, eid: str) -> dict[str, dict]:
        up = self.up(eid)
        own = get(self.raw[eid], "module_slots")
        if own is None or own == "inherit":
            return self.slots(up) if up in self.raw else {}
        slots: dict[str, dict] = {}
        for name, body in own:
            if body == "inherit":
                slots[name] = self.slots(up)[name]
            elif isinstance(body, str):
                slots[name] = slots[body]
            else:
                slots[name] = {"requis": get(body, "required") == "yes",
                               "categories": words(get(body, "allowed_module_categories", []))}
        return slots

    def limits(self, eid: str) -> list[dict]:
        """Limites du nombre de modules, héritées puis remplacées."""
        up = self.up(eid)
        found = {json.dumps(l["cible"]): l for l in (self.limits(up) if up in self.raw else [])}
        for key, body in self.raw[eid]:
            if key != "module_count_limit":
                continue
            target = sorted([k, v] for k, v in body if k in ("module", "category"))
            maximum = _maximum(body, eid)
            if maximum is None:
                found.pop(json.dumps(target), None)
            else:
                found[json.dumps(target)] = {"cible": target, "max": maximum}
        return list(found.values())

    def types(self, eid: str) -> list[str]:
        """Types (rôles) d'un équipement : les siens, sinon ceux dont il hérite."""
        while eid:
            kind = get(self.raw.get(eid) or self.duplicates.get(eid) or [], "type")
            if kind is not None:
                return words(kind) if isinstance(kind, list) else [kind]
            eid = self.up(eid)
        return []

    def upgrades(self, eid: str | None) -> list[str]:
        while eid in self.raw:
            own = get(self.raw[eid], "upgrades")
            if own is not None:
                return words(own)
            eid = self.up(eid)
        return []


def _maximum(body: list, eid: str) -> int | None:
    """``count < N`` donne N − 1 ; ``count = any`` lève la limite."""
    below = get(body, "count<")
    return None if below is None else int(below) - 1


def _modules(layers: Layers, name: str, keep: tuple[str, ...], names: dict) -> dict[str, dict]:
    raw: dict[str, list] = {}
    for key, entries in _read(layers.file(f"{EQUIPMENT}/modules/{name}")):
        if key == "equipment_modules":
            raw.update((m, b) for m, b in entries if m and m != "limit" and isinstance(b, list))
    modules = {}
    for mid, body in raw.items():
        entry: dict = {"nom": names.get(mid, mid), "categorie": get(body, "category")}
        for block in ("add_stats", "multiply_stats", "add_average_stats"):
            stats = {k: number(v) for k, v in get(body, block, []) if k in keep}
            if stats:
                entry[block] = stats
        if get(body, "manpower") is not None:
            entry.setdefault("add_stats", {})["manpower"] = number(get(body, "manpower"))
        missions = []
        for key, mission in body:
            if key != "mission_type_stats":
                continue
            stats = {b: {k: number(v) for k, v in get(mission, b, []) if k in keep}
                     for b in ("add_stats", "multiply_stats", "add_average_stats")}
            missions.append({"missions": words(get(mission, "limit", [])),
                             **{b: s for b, s in stats.items() if s}})
        if missions:
            entry["missions"] = missions
        for key, target in (("forbid_module_categories", "interdit"),
                            ("critical_parts", "avaries"),
                            ("allow_mission_type", "permet")):
            if words(get(body, key, [])):
                entry[target] = words(get(body, key))
        opened = {slot: words(c) for slot, c in get(body, "allowed_module_categories", [])
                  if slot and isinstance(c, list)}
        if opened:
            entry["ouvre"] = opened
        for key in ("add_equipment_type", "allow_equipment_type", "forbid_equipment_type"):
            value = get(body, key)
            if value is not None:
                entry[key] = words(value) if isinstance(value, list) else [value]
        if get(body, "forbid_equipment_type_exact_match"):
            entry["role_requis"] = True   # refuse un char sans rôle particulier
        exact = get(body, "forbid_equipment_type_exact_match_for_category")
        if exact:
            entry["interdit_role"] = {c: r for c, r in exact}
        modules[mid] = entry
    return modules


def _upgrades(layers: Layers, keep: tuple[str, ...], names: dict) -> dict[str, dict]:
    found = {}
    for path in layers.files(EQUIPMENT + "/upgrades"):
        for key, entries in _read(path):
            if key != "upgrades":
                continue
            for uid, body in entries:
                entry = {"nom": names.get(uid, uid), "max": number(get(body, "max_level")),
                         "stats": {k: number(v) for k, v in body
                                   if k in keep and not isinstance(v, list)}}
                for k, v in get(body, "multiply_stats", []):
                    if k in keep:
                        entry["stats"][k] = entry["stats"].get(k, 0) + number(v)
                added = {k: number(v) for k, v in get(body, "add_stats", []) if k in keep}
                if added:
                    entry["add_stats"] = added
                found[uid] = entry
    return found


# ---------------------------------------------------------------- concepteurs

def designer(eq: Equipment, layers: Layers, names: dict, archetypes: tuple[str, ...],
             keep: tuple[str, ...], modules_file: str) -> dict:
    frames, used = {}, set()
    for eid, body in eq.raw.items():
        root = get(body, "archetype")
        if root not in archetypes or not eq.slots(eid) or get(body, "module_slots") is None:
            continue
        upgrades = eq.upgrades(eid)
        used.update(upgrades)
        year = number(eq.stat(eid, "year"))
        frames[eid] = {"nom": _dated(names.get(eid, eid), year), "archetype": root,
                       "annee": year, "stats": eq.stats(eid, keep),
                       "slots": eq.slots(eid), "limites": eq.limits(eid),
                       "ameliorations": upgrades}
        defaults = {k: v for k, v in (eq.inherited(eid, "default_modules") or []) if v != "empty"}
        if defaults:
            frames[eid]["defaut"] = defaults
    types = {a: {"base": eq.types(a)[0],
                 "permis": words(get(eq.raw[a], "allowed_types", []))} for a in archetypes}
    roles = {}
    for did, body in eq.duplicates.items():
        if get(body, "archetype") not in archetypes or get(body, "only_duplicate_archetype"):
            continue
        sets = {k: number(get(v, "set")) for k, v in get(body, "for_each", [])
                if k in keep and isinstance(v, list)}
        kind = get(body, "type")
        roles[did] = {"archetype": get(body, "archetype"),
                      "type": words(kind) if isinstance(kind, list) else [kind], "fixe": sets}
    upgrades = _upgrades(layers, keep, names)
    return {"cellules": frames, "types": types, "roles": roles,
            "modules": _modules(layers, modules_file, keep, names),
            "ameliorations": {u: upgrades[u] for u in sorted(used)}}


# ------------------------------------------- avions génériques et modèles réels

def _dated(name: str, year: int | None) -> str:
    return name if not year or re.search(r"\b(19|20)\d\d\b", name) else f"{name} ({year})"


def planes(eq: Equipment, names: dict, tech_years: dict) -> list[dict]:
    """Avions du jeu sans concepteur, prêts à l'emploi."""
    roots = set(PLANE_ARCHETYPES) | {d for d, b in eq.duplicates.items()
                                     if get(b, "archetype") in PLANE_ARCHETYPES}
    found = []
    for eid, body in eq.raw.items():
        archetype = get(body, "archetype")
        if (archetype not in roots or "airframe_" in eid or get(body, "module_slots") is not None
                or any(word in archetype for word in SKIPPED_PLANES)):
            continue
        year = number(get(body, "year")) or tech_years.get(eid)
        carrier = archetype.startswith("cv_")
        name = _dated(names.get(eid, eid), year)
        if carrier and "emb" not in name:
            name += " embarqué"
        missions = next((words(get(eq.raw.get(e, []), "allow_mission_type"))
                         for e in _lineage(eq, eid)
                         if isinstance(get(eq.raw.get(e, []), "allow_mission_type"), list)), [])
        plane = {"id": eid, "nom": name, "role": eq.types(eid)[0], "year": year,
                 "carrier": carrier, "missions": missions, "archetype": archetype}
        if get(eq.raw[eid], "one_use_only"):
            plane["usage_unique"] = True
        plane.update({n: eq.stat(eid, n) or 0 for n in PLANE_STATS
                      if n not in ("weight", "thrust", "night_penalty")})
        found.append(plane)
    return found


def _lineage(eq: Equipment, eid: str | None):
    while eid:
        yield eid
        eid = eq.up(eid)


def air_units(layers: Layers) -> dict:
    """Escadrille de chaque famille d'avions : nom, catégories (visées par les
    doctrines) et nombre d'appareils, à terre et sur porte-avions."""
    found = {}
    for path in layers.files("common/units"):
        for key, entries in _read(path):
            for uid, body in entries if key == "sub_units" else []:
                if get(body, "land_air_wing_size") is None:
                    continue
                need = get(body, "need", [(None, None)])[0][0]
                land = number(get(body, "land_air_wing_size"))
                found[need] = {"unite": uid, "categories": words(get(body, "categories", [])),
                               "escadre": land,
                               "embarquee": number(get(body, "carrier_air_wing_size") or land)}
    return found


def _blocks(block: list, wanted: str):
    """Tous les blocs ``wanted``, à n'importe quelle profondeur."""
    for key, value in block:
        if key == wanted and isinstance(value, list):
            yield value
        elif isinstance(value, list):
            yield from _blocks(value, wanted)


def models(eq: Equipment, data: dict, layers: Layers, names: dict) -> list[dict]:
    """Navires et avions réels créés par le mod au départ, navires types de l'IA."""
    aliases = {f"{did}_": role["archetype"] for did, role in data["avions"]["roles"].items()}

    def frame_of(kind: str) -> tuple[str, str] | None:
        for domain in ("navires", "avions"):
            if kind in data[domain]["cellules"]:
                return domain, kind
        for prefix, archetype in aliases.items():
            number_ = kind.removeprefix(prefix)
            if number_.isdigit() and f"{archetype}_{number_}" in data["avions"]["cellules"]:
                return "avions", f"{archetype}_{number_}"
        return None

    def add(kind, body, name, country):
        found_frame = frame_of(kind)
        if found_frame is None or "transport" in kind:
            return
        domain, frame = found_frame
        known = data[domain]["modules"]
        modules = {s: m for s, m in get(body, "modules", [])
                   if isinstance(m, str) and m in known
                   and s in data[domain]["cellules"][frame]["slots"]}
        if not modules or (country, name) in seen:
            return
        seen.add((country, name))
        entry = {"nom": name, "pays": country, "domaine": domain, "cellule": frame,
                 "modules": modules}
        upgrades = {u: number(v) for u, v in get(body, "upgrades", [])
                    if u in data[domain]["cellules"][frame]["ameliorations"] and number(v)}
        if upgrades:
            entry["ameliorations"] = upgrades
        found.append(entry)

    found, seen = [], set()
    root = layers.mod or layers.game
    sources = [(p, p.name[:3]) for p in sorted((root / "history" / "countries").glob("*.txt"))]
    sources += [(p, "USA") for p in (root / "common" / "scripted_effects").glob("99_USA_main*")]
    for path, country in sources:
        for body in _blocks(_read(path), "create_equipment_variant"):
            name = get(body, "name") or ""
            add(get(body, "type"), body, names.get(name, name), country)
    generic = root / "common" / "ai_equipment" / "generic_naval.txt"
    counts: dict[str, int] = {}
    for body in _blocks(_read(generic), "target_variant") if generic.exists() else []:
        kind = get(body, "type")
        if kind in data["navires"]["cellules"]:
            counts[kind] = counts.get(kind, 0) + 1
            letter = "" if counts[kind] == 1 else f" n° {counts[kind]}"
            add(kind, body, f"{data['navires']['cellules'][kind]['nom']}, type IA{letter}", "")
    return found


# ----------------------------------------------------------------- marine

def _flat(block: list) -> dict:
    return {k: _flat(v) if isinstance(v, list) else number(v) for k, v in block if k}


def region_weather(layers: Layers) -> dict:
    """Effets de la météo et de la nuit sur les zones aériennes et navales."""
    entries = dict(_read(layers.file("common/modifiers/00_static_modifiers.txt")))
    return {wid: {"nom": label, **{k: v for k, v in _flat(entries.get(wid, [])).items()
                                   if k in REGION_MODIFIERS}}
            for wid, label in REGION_WEATHER.items()}


STATIC_MODIFIERS = {
    "screening_bonus": "escorte", "capital_screening_bonus": "escorte_porte_avions",
    "ship_experience_bonus_max": "equipage_max", "ship_experience_malus_min": "equipage_min",
    "carrier_experience_bonus_max": "pont_max", "carrier_experience_malus_min": "pont_min",
    "air_wing_experience_bonus_max": "pilotes_max",
    "air_wing_experience_malus_min": "pilotes_min", "pride_of_the_fleet": "orgueil",
}


def static_modifiers(layers: Layers) -> dict:
    """Bonus d'escorte et d'expérience."""
    entries = dict(_read(layers.file("common/modifiers/00_static_modifiers.txt")))
    return {label: _flat(entries[name]) for name, label in STATIC_MODIFIERS.items()}


def naval(eq: Equipment, layers: Layers, names: dict) -> dict:
    units = {}
    for path in layers.files("common/units"):
        for key, entries in _read(path):
            for uid, body in entries if key == "sub_units" else []:
                if uid not in SHIP_UNITS:
                    continue
                modules = [m for k, v in get(body, "need_equipment_modules", [])
                           for m, _ in (v if isinstance(v, list) else [(k, v)])]
                units[uid] = {"nom": names.get(uid, uid), "type": words(get(body, "type", [])),
                              "equipement": get(body, "need_equipment", [(None, None)])[0][0],
                              "max_organisation": number(get(body, "max_organisation")),
                              "supply_consumption": number(get(body, "supply_consumption")),
                              "avaries": words(get(body, "critical_parts", [])),
                              "chance_avarie": number(get(body, "critical_part_damage_chance_mult", "1")),
                              "profil": number(get(body, "hit_profile_mult", "1"))}
                if modules:
                    units[uid]["blindages"] = modules
    parts = {}
    for path in layers.files("common/units/critical_parts"):
        for key, entries in _read(path):
            for pid, body in entries if key == "critical_parts" else []:
                if pid and isinstance(body, list):
                    flat = {k: v for k, v in _flat(body).items() if k not in ("icon", "frame")}
                    parts[pid] = {"nom": PART_NAMES.get(pid) or names.get(pid, pid), **flat}
    terrains = {}
    for path in layers.files("common/terrain"):
        for key, entries in _read(path):
            for tid, body in entries if key == "categories" else []:
                if tid and isinstance(body, list) and get(body, "naval_terrain") == "yes":
                    keep = {k: v for k, v in _flat(body).items()
                            if k in SHIP_UNITS or k in ("navy_visibility", "positioning")}
                    terrains[tid] = {"nom": TERRAIN_NAMES.get(tid, tid), **keep}
    units["convoy"] = {"nom": "Convoi", "type": ["convoy"], "avaries": [], "chance_avarie": 1,
                       "profil": 1, "stats": eq.stats("convoy_1", SHIP_STATS)}
    return {"classes": units, "avaries": parts, "terrains": terrains,
            "meteo": region_weather(layers)}


def commander_skills(layers: Layers) -> dict:
    """Bonus des compétences : poste -> compétence -> bonus aux niveaux 1, 2, 3…"""
    found: dict = {}
    for path in layers.files("common/unit_leader"):
        for key, levels in _read(path):
            skill = re.fullmatch(r"leader_(\w+)_skills", key or "")
            for _, body in levels if skill else []:
                post = found.setdefault(get(body, "type"), {})
                post.setdefault(skill[1], []).append(_flat(get(body, "modifier", [])))
    return found


# ------------------------------------------------------------------ écriture

def write(name: str, data) -> None:
    """JSON lisible : une entrée par ligne au deuxième niveau."""
    def line(value) -> str:
        return json.dumps(value, ensure_ascii=False)

    def section(value, indent: str) -> str:
        if isinstance(value, dict):
            rows = [f"{indent} {line(k)}: {line(v)}" for k, v in value.items()]
            return "{\n" + ",\n".join(rows) + f"\n{indent}}}" if rows else "{}"
        return "[\n" + ",\n".join(f"{indent} {line(v)}" for v in value) + f"\n{indent}]"

    parts = []
    for key, value in data.items():
        if name == "designer.json":
            inner = ",\n".join(f"  {line(k)}: {section(v, '  ')}" for k, v in value.items())
            parts.append(f" {line(key)}: {{\n{inner}\n }}")
        else:
            parts.append(f" {line(key)}: {section(value, ' ')}")
    (DATA / name).write_text("{\n" + ",\n".join(parts) + "\n}\n", encoding="utf-8", newline="\n")
    print(f"{name} : " + ", ".join(f"{k} ({len(v)})" for k, v in data.items()))


def main(argv: list[str]) -> int:
    import argparse
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--game", required=True, type=Path)
    parser.add_argument("--mod", type=Path)
    args = parser.parse_args(argv)
    layers = Layers(args.game, args.mod)
    names = load_names(layers)
    eq = Equipment(layers)
    designs = {
        "avions": designer(eq, layers, names, PLANE_ARCHETYPES, PLANE_STATS,
                           "MD_plane_modules.txt"),
        "navires": designer(eq, layers, names, SHIP_ARCHETYPES, SHIP_STATS,
                            "MD_ship_modules.txt"),
    }
    write("designer.json", designs)
    write("planes.json", {"planes": planes(eq, names, extract_tech_years(layers)),
                          "unites": air_units(layers)})
    write("models.json", {"modeles": models(eq, designs, layers, names)})
    write("naval.json", {**naval(eq, layers, names), "bonus": static_modifiers(layers)})
    defines = extract_defines(layers)
    write("defines.json", {**{ns: {k: v for k, v in defines[ns].items() if "AI_" not in k}
                              for ns in DEFINE_SPACES},
                           "competences": commander_skills(layers)})
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
