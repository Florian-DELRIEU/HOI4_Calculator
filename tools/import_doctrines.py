"""Extrait les doctrines et les traits de commandants.

    python tools/import_doctrines.py "<dossier d'installation de HOI4>"

Sources : ``common/doctrines``, ``common/unit_leader`` et
``localisation/french``. Écrit ``data/doctrines.json`` et
``data/commander_traits.json``. Les effets sont recopiés tels quels, sous la
forme commune lue par ``engine/effects.py`` :

* ``mods`` : modificateurs généraux (``land_reinforce_rate`` : 0.05) ;
* ``unites`` : par unité ou catégorie, bonus de statistiques et de terrain ;
* ``soutien`` : bonus qu'une compagnie donne aux autres bataillons ;
* ``equipement`` : bonus d'un modèle d'équipement ;
* ``tactiques`` : tactiques débloquées.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from import_game import _flat, _read, load_names, write  # noqa: E402
from import_vanilla import get, number, words  # noqa: E402

FOLDERS = {"land": "terre", "special_forces": "terre", "air": "air", "naval": "mer"}
IGNORED = {"effect", "ai_will_do", "available", "visible", "name", "description", "icon",
           "xp_cost", "xp_type", "folder", "track", "tracks", "milestones", "rewards",
           "mastery", "xor"}
TRACK_NAMES = {
    "infantry": "Infanterie", "armor": "Blindés", "combat_support": "Appui au combat",
    "operations": "Opérations", "special_forces_first": "Forces spéciales (1)",
    "special_forces_second": "Forces spéciales (2)",
    "fighter_aircraft": "Chasseurs", "heavy_aircraft": "Avions lourds",
    "medium_aircraft": "Avions moyens", "strike_aircraft": "Avions d'assaut",
    "capital_ships": "Navires capitaux", "carriers": "Porte-avions", "screens": "Écrans",
    "submarines": "Sous-marins",
}
# absents de la localisation, ou au libellé inutilisable
LABELS = {
    "air_ground_attack": "Attaque au sol", "ap_attack": "Perforation", "armor_value": "Blindage",
    "build_cost_ic": "Coût de production", "strength": "PV", "movement": "Déplacement",
    "attack": "Attaque", "naval_range": "Portée", "sortie_efficiency": "Efficacité des sorties",
    "port_strike": "Dégâts des frappes sur port", "shore_bombardment_bonus": "Bombardement côtier",
    "critical_receive_chance": "Chances de subir un coup critique",
    "naval_weather_penalty_factor": "Pénalité de mauvais temps en mer",
    "navy_carrier_air_attack_factor": "Attaque des avions embarqués",
    "navy_carrier_air_targetting_factor": "Ciblage des avions embarqués",
    "navy_carrier_air_agility_factor": "Agilité des avions embarqués",
    "air_strategic_bomber_bombing_factor": "Bombardement stratégique",
    "air_strategic_bomber_defence_factor": "Défense des bombardiers stratégiques",
    "air_strategic_bomber_night_penalty": "Pénalité de nuit des bombardiers stratégiques",
    "strategic_bomb_visibility": "Visibilité des bombardiers stratégiques",
    "convoy_escort_efficiency": "Efficacité des escortes de convois",
    "convoy_raiding_coordination": "Coordination des attaques de convois",
    "submarine_carrier_size": "Capacité du hangar sous-marin",
    "railway_gun_attack": "Attaque du canon ferroviaire", "suppression_factor": "Répression",
    "amphibious_invasion_defence": "Défense contre les débarquements",
    "naval_invasion_prep_speed": "Vitesse de préparation des débarquements",
    "desert": "Désert", "forest": "Forêt", "hills": "Collines", "jungle": "Jungle",
    "mountain": "Montagne", "plains": "Plaine", "urban": "Zone urbaine", "marsh": "Marais",
    "water_fjords": "Fjords et archipels", "water_deep_ocean": "Océan profond",
    "water_shallow_sea": "Mer peu profonde",
}
SKILLS = ("attack", "defense", "logistics", "planning", "maneuvering", "coordination")


def effects(block: list) -> dict:
    out: dict = {"mods": {}, "unites": {}, "soutien": [], "equipement": {}, "tactiques": []}
    for key, value in block:
        if key is None or key in IGNORED:
            continue
        if key == "enable_tactic":
            out["tactiques"].append(value)
        elif key == "equipment_bonus":
            for target, bonus in value:
                stats = {k: v for k, v in _flat(bonus).items() if k != "instant"}
                out["equipement"].setdefault(target, {}).update(stats)
        elif key == "modifier":
            out["mods"].update(_flat(value))
        elif not isinstance(value, list):
            out["mods"][key] = number(value)
        else:
            unit = out["unites"].setdefault(key, {})
            for stat, amount in value:
                if stat == "battalion_mult":
                    flat = _flat(amount)
                    target = flat.pop("category")
                    out["soutien"].append({"source": key, "cible": target,
                                           "ajout": flat.pop("add", None) in ("yes", 1),
                                           "stats": flat})
                elif isinstance(amount, list):
                    unit.setdefault(stat, {}).update(_flat(amount))
                else:
                    unit[stat] = unit.get(stat, 0) + number(amount)
            if not unit:
                del out["unites"][key]
    return {k: v for k, v in out.items() if v}


def doctrines(game: Path, names: dict) -> dict:
    result: dict = {f: {} for f in ("grandes", "sous_doctrines")}
    root = game / "common" / "doctrines"
    folder_of_track: dict[str, str] = {}
    for path in sorted((root / "grand_doctrines").glob("*.txt")):
        for did, body in _read(path):
            folder = get(body, "folder")
            tracks = words(get(body, "tracks", []))
            folder_of_track.update((t, folder) for t in tracks)
            result["grandes"][did] = {
                "nom": names.get(get(body, "name"), did), "domaine": FOLDERS[folder],
                "dossier": folder, "branches": tracks, "effets": effects(body),
                "etapes": [effects(m) for _, m in get(body, "milestones", [])]}
    for path in sorted((root / "subdoctrines").rglob("*.txt")):
        for did, body in _read(path):
            if did.endswith("_no_lar"):
                continue             # double sans l'extension « La Résistance »
            track = get(body, "track")
            tracks = words(track) if isinstance(track, list) else [track]
            result["sous_doctrines"][did] = {
                "nom": names.get(get(body, "name"), did), "branches": tracks,
                "dossier": folder_of_track[tracks[0]],
                "exclut": words(get(body, "xor", [])), "effets": effects(body),
                "recompenses": [{"nom": names.get(f"{did}_{rid}", rid), "effets": effects(r)}
                                for rid, r in get(body, "rewards", [])]}
    result["branches"] = {t: TRACK_NAMES.get(t, t) for t in folder_of_track}
    return result


def _keys(value) -> set[str]:
    """Tous les noms de modificateurs et de cibles d'un arbre d'effets."""
    if isinstance(value, dict):
        return set(value).union(*(_keys(v) for v in value.values())) if value else set()
    if isinstance(value, list):
        return set().union(*(_keys(v) for v in value)) if value else set()
    return set()


def labels(names: dict, *trees) -> dict[str, str]:
    """Libellés français des modificateurs, unités et terrains cités."""
    folded = {k.lower(): v for k, v in names.items()}
    found = {}
    for key in sorted(set().union(*(_keys(t) for t in trees))):
        if key in LABELS:
            found[key] = LABELS[key]
            continue
        low = key.lower()
        for candidate in (f"modifier_{low}", f"modifier_{low}_factor", low,
                          f"modifier_{low.removesuffix('_factor')}", f"stat_common_{low}",
                          f"stat_army_{low}", f"stat_navy_{low}", f"stat_air_{low}"):
            text = folded.get(candidate, "")
            if text and "$" not in text and "[" not in text:
                found[key] = re.sub(r"[§£].", "", text).replace("\xa0", " ").strip(" :.")
                break
    return found


def _useful(value: dict) -> bool:
    return any(value.get(k) for k in ("commun", "corps", "marechal", "unites", "competences"))


def traits(game: Path, names: dict) -> dict:
    result = {}
    for path in sorted((game / "common" / "unit_leader").glob("*.txt")):
        for key, entries in _read(path):
            if key != "leader_traits":
                continue
            for tid, body in entries:
                kind = get(body, "type")
                kinds = words(kind) if isinstance(kind, list) else [kind]
                if tid is None or kinds == ["operative"]:
                    continue
                trait = {
                    "nom": names.get(tid, tid), "pour": kinds,
                    "genre": get(body, "trait_type", ""),
                    "commun": {**_flat(get(body, "modifier", [])),
                               **_flat(get(body, "non_shared_modifier", []))},
                    "corps": _flat(get(body, "corps_commander_modifier", [])),
                    "marechal": _flat(get(body, "field_marshal_modifier", [])),
                    "unites": {k: {s: a for s, a in v.items() if s != "units"} for k, v in
                               _flat(get(body, "sub_unit_modifiers", [])).items()
                               if isinstance(v, dict)},
                    "competences": {s: number(get(body, f"{s}_skill")) for s in SKILLS
                                    if get(body, f"{s}_skill") is not None},
                }
                trait["non_partage"] = sorted(_flat(get(body, "non_shared_modifier", [])))
                if _useful(trait):
                    result[tid] = {k: v for k, v in trait.items() if v}
    return {"traits": result}


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__)
        return 2
    game = Path(argv[0])
    names = load_names(game)
    found, commanders = doctrines(game, names), traits(game, names)
    effects_only = [[d["effets"], d.get("etapes"), d.get("recompenses")]
                    for part in ("grandes", "sous_doctrines") for d in found[part].values()]
    found["libelles"] = labels(names, effects_only, [
        [t.get(k) for k in ("commun", "corps", "marechal", "unites")]
        for t in commanders["traits"].values()])
    write("doctrines.json", found)
    write("commander_traits.json", commanders)
    table = json.loads((Path(__file__).resolve().parent.parent / "data" / "equipment.json").read_text(encoding="utf-8"))["equipment"]
    ids = {*table, *(v["id"] for variants in table.values() for v in variants)}
    write("equipment_names.json", {"noms": {i: names[i] for i in sorted(ids) if i in names}})
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
