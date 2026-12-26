"""Extrait les doctrines et les traits de commandants.

    python tools/import_doctrines.py --game "<dossier de HOI4>" --mod "<dossier de MD>"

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

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from import_designer import _flat, _read, load_names, write  # noqa: E402
from import_game import Layers, get, number, words  # noqa: E402

FOLDERS = {"land": "terre", "equipment": "terre", "special_forces": "terre", "air": "air", "naval": "mer"}
IGNORED = {"effect", "ai_will_do", "available", "visible", "name", "description", "icon",
           "xp_cost", "xp_type", "folder", "track", "tracks", "milestones", "rewards",
           "mastery", "xor"}
# non traduits par le mod
TRACK_NAMES = {"capital_ships": "Navires capitaux", "escort_ships": "Navires d'escorte",
               "operations": "Navires de soutien", "airborne_forces_track": "Forces aéroportées"}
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
    "water_shallow_sea": "Mer peu profonde", "water_littoral": "Littoral", "ocean": "Océan",
    "army_attack_factor": "Attaque des divisions", "army_defence_factor": "Défense des divisions",
    "army_core_attack_factor": "Attaque sur le territoire national",
    "army_core_defence_factor": "Défense sur le territoire national",
    "navy_visibility": "Visibilité des navires",
    "navy_submarine_detection_factor": "Détection des sous-marins",
    "fighter_sortie_efficiency": "Efficacité des sorties de chasse",
    "strike_force_movement_org_loss": "Organisation perdue en déplacement (force de frappe)",
    "extra_paratrooper_supply_grace": "Autonomie des parachutistes",
    "additional_brigade_column_size": "Bataillons de plus par colonne",
    "max_training": "Expérience d'entraînement maximale",
    "air_ace_bonuses_factor": "Bonus des as", "air_mission_xp_gain_factor": "Expérience en mission",
    "skill_bonus_factor": "Bonus tirés des compétences du commandant",
    "promote_cost_factor": "Coût de promotion", "lend_lease_tension": "Tension requise du prêt-bail",
    "industrial_capacity_factory": "Production des usines d'armement",
    "fortification_damage": "Dégâts aux fortifications",
    "army_personnel_cost_multiplier_modifier": "Coût du personnel militaire",
    "equipment_cost_multiplier_modifier": "Coût de l'équipement",
    "production_cost_air_base_factor": "Coût des bases aériennes",
    "repair_speed_air_base_factor": "Réparation des bases aériennes",
    "repair_speed_dockyard_factor": "Vitesse de réparation navale",
    "experience_gain_army_factor": "Expérience d'armée gagnée",
    "experience_gain_army_unit_factor": "Expérience gagnée par les divisions",
    "experience_gain_air_factor": "Expérience aérienne gagnée",
    "experience_gain_navy_unit_factor": "Expérience gagnée par les navires",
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


def _doctrine_files(layers: Layers, part: str) -> list[Path]:
    """Le mod remplace toutes les doctrines du jeu."""
    return sorted((layers.mod / "common" / "doctrines" / part).rglob("*.txt"))


def _reward_name(names: dict, did: str, rid: str) -> str:
    """Les variantes mixtes (« …_mar_rng ») n'ont pas toutes de libellé."""
    for key in (f"{did}_{rid}", f"{did.rsplit('_', 2)[0]}_{rid}"):
        if key in names:
            return names[key]
    return rid.replace("_", " ").capitalize()


def doctrines(layers: Layers, names: dict) -> dict:
    result: dict = {f: {} for f in ("grandes", "sous_doctrines")}
    folder_of_track: dict[str, str] = {}
    for path in _doctrine_files(layers, "grand_doctrines"):
        for did, body in _read(path):
            folder = get(body, "folder")
            tracks = words(get(body, "tracks", []))
            folder_of_track.update((t, folder) for t in tracks)
            result["grandes"][did] = {
                "nom": names.get(get(body, "name"), did), "domaine": FOLDERS[folder],
                "dossier": folder, "branches": tracks, "effets": effects(body),
                "etapes": [effects(m) for _, m in get(body, "milestones", [])]}
    for path in _doctrine_files(layers, "subdoctrines"):
        for did, body in _read(path):
            track = get(body, "track")
            tracks = words(track) if isinstance(track, list) else [track]
            result["sous_doctrines"][did] = {
                "nom": names.get(get(body, "name"), did), "branches": tracks,
                "dossier": folder_of_track[tracks[0]],
                "exclut": words(get(body, "xor", [])), "effets": effects(body),
                "recompenses": [{"nom": _reward_name(names, did, rid), "effets": effects(r)}
                                for rid, r in get(body, "rewards", [])]}
    result["branches"] = {
        tid: TRACK_NAMES.get(tid) or names.get(get(body, "name"), tid)
        for path in _doctrine_files(layers, "tracks") for tid, body in _read(path)
        if tid in folder_of_track}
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
        gain = re.fullmatch(r"experience_gain_(.+)_(combat|training)_factor", key)
        if gain and gain[1] in names:
            how = "au combat" if gain[2] == "combat" else "à l'entraînement"
            found[key] = f"Expérience gagnée {how} : {names[gain[1]].strip()}"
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


def traits(layers: Layers, names: dict) -> dict:
    result = {}
    for path in layers.files("common/unit_leader"):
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
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--game", required=True, type=Path)
    parser.add_argument("--mod", required=True, type=Path)
    args = parser.parse_args(argv)
    layers = Layers(args.game, args.mod)
    names = load_names(layers)
    found, commanders = doctrines(layers, names), traits(layers, names)
    effects_only = [[d["effets"], d.get("etapes"), d.get("recompenses")]
                    for part in ("grandes", "sous_doctrines") for d in found[part].values()]
    found["libelles"] = labels(names, effects_only, [
        [t.get(k) for k in ("commun", "corps", "marechal", "unites")]
        for t in commanders["traits"].values()])
    write("doctrines.json", found)
    write("commander_traits.json", commanders)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
