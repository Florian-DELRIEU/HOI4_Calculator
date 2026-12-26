"""Extrait les données des concepteurs (avions, navires, chars) et de la marine.

    python tools/import_game.py "<dossier d'installation de HOI4>"

Sources : ``common/units``, ``common/terrain`` et ``localisation/french``.
Écrit dans ``data/`` :

* ``designer.json`` : cellules, coques et châssis, modules, améliorations ;
* ``planes.json`` : avions génériques (sans concepteur) ; les navires génériques
  sont des coques à modules par défaut, donc dans ``designer.json`` ;
* ``naval.json`` : classes de navires, convoi, avaries critiques, terrains marins.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from import_vanilla import get, number, parse, words  # noqa: E402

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
TANK_STATS = ("soft_attack", "hard_attack", "air_attack", "ap_attack", "defense",
              "breakthrough", "armor_value", "hardness", "maximum_speed", "reliability",
              "max_strength", "recon", "entrenchment", "fuel_consumption", "fuel_capacity", "build_cost_ic")

# préfixe de l'identifiant -> (rôle, nom français) ; l'ordre compte
PLANE_FAMILIES = (
    ("jet_tac_bomber", "tactical_bomber", "Bombardier tactique à réaction"),
    ("jet_strat_bomber", "strategic_bomber", "Bombardier stratégique à réaction"),
    ("jet_fighter", "fighter", "Chasseur à réaction"),
    ("supersonic_fighter", "fighter", "Chasseur supersonique"),
    ("rocket_interceptor", "interceptor", "Intercepteur fusée"),
    ("rocket_suicide", "suicide", "Avion-fusée suicide"),
    ("heavy_fighter", "heavy_fighter", "Chasseur lourd"),
    ("fighter", "fighter", "Chasseur"),
    ("CAS", "cas", "Avion d'appui au sol"),
    ("nav_bomber", "naval_bomber", "Bombardier naval"),
    ("tac_bomber", "tactical_bomber", "Bombardier tactique"),
    ("strat_bomber", "strategic_bomber", "Bombardier stratégique"),
    ("scout_plane", "scout_plane", "Avion de reconnaissance"),
)
SHIP_FAMILIES = (
    ("destroyer", "destroyer", "Destroyer"),
    ("light_cruiser", "light_cruiser", "Croiseur léger"),
    ("torpedo_cruiser", "light_cruiser", "Croiseur lance-torpilles"),
    ("heavy_cruiser", "heavy_cruiser", "Croiseur lourd"),
    ("battle_cruiser", "battle_cruiser", "Croiseur de bataille"),
    ("battleship", "battleship", "Cuirassé"),
    ("SH_battleship", "battleship", "Cuirassé super-lourd"),
    ("modern_battleship", "battleship", "Cuirassé moderne"),
    ("carrier", "carrier", "Porte-avions"),
    ("modern_carrier", "carrier", "Porte-avions moderne"),
    ("mega_carrier", "carrier", "Porte-avions géant"),
    ("escort_carrier", "carrier", "Porte-avions d'escorte"),
    ("submarine", "submarine", "Sous-marin"),
    ("cruiser_submarine", "submarine", "Croiseur sous-marin"),
    ("fleet_submarine", "submarine", "Sous-marin d'escadre"),
    ("midget_submarine", "submarine", "Sous-marin de poche"),
    ("nuclear_submarine", "submarine", "Sous-marin nucléaire"),
    ("rocket_submarine", "submarine", "Sous-marin lance-fusées"),
    ("nuclear_missile_submarine", "submarine", "Sous-marin lance-missiles"),
)
# noms absents de la localisation
TERRAIN_NAMES = {"ocean": "Océan", "water_fjords": "Fjords et archipels",
                 "water_shallow_sea": "Mer peu profonde", "water_deep_ocean": "Océan profond"}
PART_NAMES = {"damaged_flight_deck": "Pont d'envol endommagé",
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
SHIP_UNITS = ("destroyer", "light_cruiser", "heavy_cruiser", "battle_cruiser",
              "battleship", "carrier", "submarine")


# ---------------------------------------------------------------- lecture

def _read(path: Path) -> list:
    return parse(path.read_text(encoding="utf-8-sig", errors="replace"))


def load_names(game: Path) -> dict[str, str]:
    """Noms français, avec les renvois ``$autre_clé$`` résolus."""
    names: dict[str, str] = {}
    for path in sorted((game / "localisation" / "french").glob("*.yml")):
        for line in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
            m = re.match(r'\s*([\w.\-]+):\d*\s*"(.*)"', line)
            if m:
                names[m.group(1)] = m.group(2)
    for _ in range(3):
        for key, text in names.items():
            if "$" in text:
                names[key] = re.sub(r"\$(\w+)\$",
                                    lambda m: names.get(m.group(1), m.group(0)), text)
    return names


def load_equipment(game: Path) -> tuple[dict[str, list], dict[str, list]]:
    """(équipements, archétypes dupliqués) de tous les fichiers."""
    equipment: dict[str, list] = {}
    duplicates: dict[str, list] = {}
    for path in sorted((game / EQUIPMENT).glob("*.txt")):
        for key, entries in _read(path):
            target = {"equipments": equipment, "duplicate_archetypes": duplicates}.get(key)
            if target is not None:
                target.update((e, b) for e, b in entries if e and isinstance(b, list))
    return equipment, duplicates


class Equipment:
    def __init__(self, game: Path):
        self.raw, self.duplicates = load_equipment(game)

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

    def upgrades(self, eid: str | None) -> list[str]:
        while eid in self.raw:
            own = get(self.raw[eid], "upgrades")
            if own is not None:
                return words(own)
            eid = self.up(eid)
        return []


def _maximum(body: list, eid: str) -> int | None:
    """``count < N`` donne N − 1 ; ``count = any`` lève la limite. L'analyseur
    ne garde pas l'opérateur : le jeu n'emploie que « < » dans ces fichiers."""
    value = get(body, "count")
    return None if value == "any" else int(value) - 1


def _modules(game: Path, name: str, keep: tuple[str, ...], names: dict) -> dict[str, dict]:
    raw: dict[str, list] = {}
    for key, entries in _read(game / EQUIPMENT / "modules" / name):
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


def _upgrades(game: Path, keep: tuple[str, ...], names: dict) -> dict[str, dict]:
    found = {}
    for path in sorted((game / EQUIPMENT / "upgrades").glob("*.txt")):
        for key, entries in _read(path):
            if key != "upgrades":
                continue
            for uid, body in entries:
                entry = {"nom": names.get(uid, uid), "max": number(get(body, "max_level")),
                         "stats": {k: number(v) for k, v in body
                                   if k in keep and not isinstance(v, list)}}
                added = {k: number(v) for k, v in get(body, "add_stats", []) if k in keep}
                if added:
                    entry["add_stats"] = added
                found[uid] = entry
    return found


# ---------------------------------------------------------------- concepteurs

def designer(eq: Equipment, game: Path, names: dict, archetypes: tuple[str, ...],
             keep: tuple[str, ...], modules_file: str) -> dict:
    frames, used = {}, set()
    for eid, body in eq.raw.items():
        root = get(body, "archetype")
        if root not in archetypes or not eq.slots(eid) or get(body, "module_slots") is None:
            continue
        upgrades = eq.upgrades(eid)
        used.update(upgrades)
        year = number(eq.stat(eid, "year"))
        generic = _family(eid, SHIP_FAMILIES)
        name = f"{generic[1]} ({year})" if generic else names.get(eid, eid)
        frames[eid] = {"nom": name, "archetype": root,
                       "annee": year, "stats": eq.stats(eid, keep),
                       "slots": eq.slots(eid), "limites": eq.limits(eid),
                       "ameliorations": upgrades}
        defaults = {k: v for k, v in (eq.inherited(eid, "default_modules") or []) if v != "empty"}
        if defaults:
            frames[eid]["defaut"] = defaults
        if generic:
            frames[eid]["generique"] = True
    types = {a: {"base": get(eq.raw[a], "type"),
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
    upgrades = _upgrades(game, keep, names)
    return {"cellules": frames, "types": types, "roles": roles,
            "modules": _modules(game, modules_file, keep, names),
            "ameliorations": {u: upgrades[u] for u in sorted(used)}}


# ---------------------------------------------------------- matériels génériques

def _family(eid: str, families) -> tuple[str, str] | None:
    stem = re.sub(r"_equipment", "", eid)
    stem = re.sub(r"_\d+$", "", stem)
    return next(((role, label) for prefix, role, label in families if stem == prefix), None)


def planes(eq: Equipment) -> list[dict]:
    found = []
    for eid, body in eq.raw.items():
        carrier = eid.startswith("cv_")
        family = _family(eid[3:] if carrier else eid, PLANE_FAMILIES)
        if family is None or "equipment" not in eid or get(body, "is_archetype") == "yes":
            continue
        role, label = family
        year = number(eq.stat(eid, "year"))
        plane = {"id": eid, "nom": f"{label}{' embarqué' if carrier else ''} ({year})",
                 "role": role, "year": year, "carrier": carrier}
        plane.update({n: eq.stat(eid, n) or 0 for n in PLANE_STATS
                      if n not in ("weight", "thrust", "night_penalty")})
        found.append(plane)
    return found


# ----------------------------------------------------------------- marine

def _flat(block: list) -> dict:
    return {k: _flat(v) if isinstance(v, list) else number(v) for k, v in block if k}


def region_weather(game: Path) -> dict:
    """Effets de la météo et de la nuit sur les zones aériennes et navales."""
    entries = dict(_read(game / "common" / "modifiers" / "00_static_modifiers.txt"))
    return {wid: {"nom": label, **{k: v for k, v in _flat(entries.get(wid, [])).items()
                                   if k in REGION_MODIFIERS}}
            for wid, label in REGION_WEATHER.items()}


def naval(eq: Equipment, game: Path, names: dict) -> dict:
    units = {}
    for path in sorted((game / "common" / "units").glob("*.txt")):
        for key, entries in _read(path):
            for uid, body in entries if key == "sub_units" else []:
                if uid not in SHIP_UNITS:
                    continue
                modules = [m for k, v in get(body, "need_equipment_modules", [])
                           for m, _ in (v if isinstance(v, list) else [(k, v)])]
                units[uid] = {"nom": names.get(uid, uid), "type": words(get(body, "type", [])),
                              "max_organisation": number(get(body, "max_organisation")),
                              "supply_consumption": number(get(body, "supply_consumption")),
                              "avaries": words(get(body, "critical_parts", [])),
                              "chance_avarie": number(get(body, "critical_part_damage_chance_mult", "1")),
                              "profil": number(get(body, "hit_profile_mult", "1"))}
                if modules:
                    units[uid]["blindages"] = modules
    parts = {}
    for path in sorted((game / "common" / "units" / "critical_parts").glob("*.txt")):
        for key, entries in _read(path):
            for pid, body in entries if key == "critical_parts" else []:
                if pid and isinstance(body, list):
                    flat = {k: v for k, v in _flat(body).items() if k not in ("icon", "frame")}
                    parts[pid] = {"nom": PART_NAMES.get(pid) or names.get(pid, pid), **flat}
    terrains = {}
    for path in sorted((game / "common" / "terrain").glob("*.txt")):
        for key, entries in _read(path):
            for tid, body in entries if key == "categories" else []:
                if tid and isinstance(body, list) and get(body, "naval_terrain") == "yes":
                    keep = {k: v for k, v in _flat(body).items()
                            if k in SHIP_UNITS or k in ("navy_visibility", "positioning")}
                    terrains[tid] = {"nom": TERRAIN_NAMES.get(tid, tid), **keep}
    units["convoy"] = {"nom": "Convoi", "type": ["convoy"], "avaries": [], "chance_avarie": 1,
                       "profil": 1, "stats": eq.stats("convoy_1", SHIP_STATS)}
    return {"classes": units, "avaries": parts, "terrains": terrains,
            "meteo": region_weather(game)}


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
    if len(argv) != 1:
        print(__doc__)
        return 2
    game = Path(argv[0])
    names = load_names(game)
    names.setdefault("ship_hull_cruiser_modern_aa", "Croiseur antiaérien moderne")
    eq = Equipment(game)
    ship_archetypes = ("ship_hull_light", "ship_hull_cruiser", "ship_hull_heavy",
                       "ship_hull_carrier", "ship_hull_submarine")
    tank_archetypes = tuple(f"{t}_chassis" for t in (
        "light_tank", "medium_tank", "heavy_tank", "modern_tank", "super_heavy_tank",
        "amphibious_tank", "land_cruiser"))
    plane_archetypes = ("small_plane_airframe", "cv_small_plane_airframe",
                        "medium_plane_airframe", "large_plane_airframe")
    write("designer.json", {
        "avions": designer(eq, game, names, plane_archetypes, PLANE_STATS, "00_plane_modules.txt"),
        "navires": designer(eq, game, names, ship_archetypes, SHIP_STATS, "00_ship_modules.txt"),
        "chars": designer(eq, game, names, tank_archetypes, TANK_STATS, "00_tank_modules.txt"),
    })
    write("planes.json", {"planes": planes(eq)})
    write("naval.json", naval(eq, game, names))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
