"""Construit data/battalions.json et data/equipment.json depuis l'extraction
des fichiers du jeu (tools/sources/vanilla_concepteur.json).

    python tools/build_data.py            # réécrit les deux fichiers
    python tools/build_data.py --check    # n'écrit rien, affiche le rapport

Périmètre : unités génériques. Les unités dont l'équipement n'existe que sous
forme de châssis à équiper (chars lance-flammes, amphibies) ont les stats du
châssis nu : il faut leur affecter une conception. Les unités de quartier
général d'armée sont écartées.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from engine.equipment import compute   # noqa: E402

SOURCE = Path(__file__).resolve().parent / "sources" / "vanilla_concepteur.json"
BATTALIONS = ROOT / "data" / "battalions.json"
EQUIPMENT = ROOT / "data" / "equipment.json"

# identifiant du calculateur -> (identifiant du jeu, nom français). Les
# identifiants historiques sont conservés : les templates restent valides.
UNITS = {
    "infantry": ("infantry", "Infanterie"),
    "bicycle": ("bicycle_battalion", "Vélo"),
    "penal_battalion": ("penal_battalion", "Bataillon disciplinaire"),
    "irregular_infantry": ("irregular_infantry", "Infanterie irrégulière"),
    "militia": ("militia", "Milice"),
    "mountain": ("mountaineers", "Montagne"),
    "marines": ("marine", "Marines"),
    "marine_commandos": ("marine_commando", "Commandos de marine"),
    "paratrooper": ("paratrooper", "Parachutistes"),
    "rangers": ("ranger_battalion", "Rangers"),
    "cavalry": ("cavalry", "Cavalerie"),
    "camelry": ("camelry", "Chameliers"),
    "motorized": ("motorized", "Motorisée"),
    "mechanized": ("mechanized", "Mécanisée"),
    "amtrac": ("amphibious_mechanized", "Véhicules amphibies (Amtrac)"),
    "armored_car": ("armored_car", "Voitures blindées"),
    "bus": ("bus", "Bus (focus suédois)"),
    "anti_tank": ("anti_tank_brigade", "Antichar"),
    "anti_air": ("anti_air_brigade", "Antiaérien"),
    "artillery": ("artillery_brigade", "Artillerie"),
    "rocket_artillery": ("rocket_artillery_brigade", "Artillerie de roquettes"),
    "motorized_anti_tank": ("mot_anti_tank_brigade", "Antichar motorisé"),
    "motorized_anti_air": ("mot_anti_air_brigade", "Antiaérien motorisé"),
    "motorized_artillery": ("mot_artillery_brigade", "Artillerie motorisée"),
    "truck_rocket_artillery": ("mot_rocket_artillery_brigade", "Roquettes tractées (camions)"),
    "motorized_rocket_artillery": ("motorized_rocket_brigade", "Artillerie de roquettes motorisée"),
    "light_tank": ("light_armor", "Char léger"),
    "medium_tank": ("medium_armor", "Char moyen"),
    "heavy_tank": ("heavy_armor", "Char lourd"),
    "modern_tank": ("modern_armor", "Char moderne"),
    "amphibious_tank": ("amphibious_armor", "Char amphibie"),
    "light_td": ("light_tank_destroyer_brigade", "Chasseur de chars léger"),
    "medium_td": ("medium_tank_destroyer_brigade", "Chasseur de chars moyen"),
    "heavy_td": ("heavy_tank_destroyer_brigade", "Chasseur de chars lourd"),
    "modern_td": ("modern_tank_destroyer_brigade", "Chasseur de chars moderne"),
    "light_spg": ("light_sp_artillery_brigade", "Artillerie automotrice légère"),
    "medium_spg": ("medium_sp_artillery_brigade", "Artillerie automotrice moyenne"),
    "heavy_spg": ("heavy_sp_artillery_brigade", "Artillerie automotrice lourde"),
    "modern_spg": ("modern_sp_artillery_brigade", "Artillerie automotrice moderne"),
    "light_spaa": ("light_sp_anti_air_brigade", "Antiaérien automoteur léger"),
    "medium_spaa": ("medium_sp_anti_air_brigade", "Antiaérien automoteur moyen"),
    "heavy_spaa": ("heavy_sp_anti_air_brigade", "Antiaérien automoteur lourd"),
    "modern_spaa": ("modern_sp_anti_air_brigade", "Antiaérien automoteur moderne"),
    # compagnies de soutien de division
    "support_anti_tank": ("anti_tank", "Antichar (soutien)"),
    "support_anti_air": ("anti_air", "Antiaérien (soutien)"),
    "support_artillery": ("artillery", "Artillerie (soutien)"),
    "support_rocket_artillery": ("rocket_artillery", "Artillerie de roquettes (soutien)"),
    "super_heavy_artillery": ("super_heavy_artillery", "Artillerie super-lourde"),
    "sp_super_heavy_howitzer": ("self_propelled_super_heavy_artillery", "Obusier super-lourd automoteur"),
    "recon": ("recon", "Reconnaissance (cavalerie)"),
    "recon_rangers": ("rangers_support", "Rangers de reconnaissance"),
    "northern_territory_recon": ("northern_territory_recon_support",
                                 "Reconnaissance du Territoire du Nord"),
    "long_range_patrol": ("long_range_patrol_support", "Patrouille longue portée"),
    "motorized_recon": ("mot_recon", "Reconnaissance motorisée"),
    "armored_car_recon": ("armored_car_recon", "Reconnaissance en voitures blindées"),
    "light_tank_recon": ("light_tank_recon", "Reconnaissance en chars légers"),
    "airborne_light_armor": ("airborne_light_armor", "Blindés légers aéroportés"),
    "elephantry": ("elephantry", "Éléphants de guerre"),
    "helicopter_recon": ("helicopter_recon", "Reconnaissance en hélicoptère"),
    "helicopter_brigade": ("helicopter_brigade", "Brigade d'hélicoptères"),
    "engineer": ("engineer", "Génie"),
    "armored_engineer": ("armored_engineer", "Génie blindé"),
    "assault_engineer": ("assault_engineer", "Génie d'assaut"),
    "pioneers": ("pioneer_support", "Pionniers"),
    "jungle_pioneers": ("jungle_pioneers_support", "Pionniers de jungle"),
    "field_hospital": ("field_hospital", "Hôpital de campagne"),
    "helicopter_med_evac": ("helicopter_field_hospital", "Évacuation sanitaire en hélicoptère"),
    "logistics": ("logistics_company", "Compagnie de logistique"),
    "helicopter_transports": ("helicopter_transport", "Transports par hélicoptère"),
    "maintenance": ("maintenance_company", "Compagnie de maintenance"),
    "armored_maintenance": ("armored_maintenance", "Maintenance blindée"),
    "military_police": ("military_police", "Police militaire"),
    "motorized_military_police": ("motorized_military_police", "Police militaire motorisée"),
    "signal": ("signal_company", "Compagnie de transmission"),
    "armored_signal": ("armored_signal", "Transmissions blindées"),
    "super_heavy_tank": ("super_heavy_armor", "Char super-lourd"),
    "super_heavy_spg": ("super_heavy_sp_artillery_brigade", "Artillerie automotrice super-lourde"),
    "super_heavy_td": ("super_heavy_tank_destroyer_brigade", "Chasseur de chars super-lourd"),
    "super_heavy_spaa": ("super_heavy_sp_anti_air_brigade", "Antiaérien automoteur super-lourd"),
    "land_cruiser": ("land_cruiser", "Croiseur terrestre"),
    "assault_battalion": ("blackshirt_assault_battalion", "Bataillon d'assaut"),
    "winter_logistics": ("winter_logistics_support", "Logistique hivernale"),
    "sturmtruppe": ("sturmtruppe_battalion", "Sturmtruppen"),
    # chars à concevoir soi-même : pas de modèle générique dans le jeu
    "amphibious_light_tank": ("amphibious_light_armor", "Char amphibie léger"),
    "amphibious_medium_tank": ("amphibious_medium_armor", "Char amphibie moyen"),
    "amphibious_heavy_tank": ("amphibious_heavy_armor", "Char amphibie lourd"),
    "light_flame_tank": ("light_flame_tank", "Char lance-flammes léger"),
    "medium_flame_tank": ("medium_flame_tank", "Char lance-flammes moyen"),
    "heavy_flame_tank": ("heavy_flame_tank", "Char lance-flammes lourd"),
    # compagnies de soutien régimentaire
    "fire_support": ("fire_support", "Armes lourdes (régiment)"),
    "mot_fire_support": ("mot_fire_support", "Armes lourdes motorisées (régiment)"),
    "field_guns": ("field_guns", "Canons d'infanterie (régiment)"),
    "rocket_battery": ("rocket_battery", "Batterie de roquettes (régiment)"),
    "anti_air_battery": ("anti_air_battery", "Batterie antiaérienne (régiment)"),
    "anti_tank_battery": ("anti_tank_battery", "Batterie antichar (régiment)"),
    "light_spaa_support": ("light_sp_anti_air_support", "DCA automotrice légère (régiment)"),
    "medium_spaa_support": ("medium_sp_anti_air_support", "DCA automotrice moyenne (régiment)"),
    "heavy_spaa_support": ("heavy_sp_anti_air_support", "DCA automotrice lourde (régiment)"),
    "modern_spaa_support": ("modern_sp_anti_air_support", "DCA automotrice moderne (régiment)"),
    "light_td_support": ("light_tank_destroyer_support", "Chasseurs de chars légers (régiment)"),
    "medium_td_support": ("medium_tank_destroyer_support", "Chasseurs de chars moyens (régiment)"),
    "heavy_td_support": ("heavy_tank_destroyer_support", "Chasseurs de chars lourds (régiment)"),
    "modern_td_support": ("modern_tank_destroyer_support", "Chasseurs de chars modernes (régiment)"),
}

# Unités du jeu volontairement absentes (en plus de « hq_* », quartiers
# généraux d'armée, qui ont leur propre concepteur).
EXCLUDED = {
    "fake_intel_unit": "leurre de renseignement",
}

# Comptent comme artillerie pour les déclencheurs de tactiques.
ARTILLERY = {"artillery", "rocket_artillery", "motorized_artillery",
             "truck_rocket_artillery", "motorized_rocket_artillery", "light_spg",
             "medium_spg", "heavy_spg", "modern_spg", "support_artillery",
             "support_rocket_artillery", "super_heavy_artillery",
             "sp_super_heavy_howitzer", "super_heavy_spg"}

# Générations proposées : « basic » = première génération de chaque équipement,
# puis chaque année où un équipement change.
GENERATIONS = [("basic", "Équipement de base", 1918)] + [
    (str(y), f"Équipement de {y}", y)
    for y in (1936, 1939, 1940, 1941, 1942, 1943, 1944, 1945)]
# Variantes ignorées : char de la Grande Guerre, camion d'essai, variante
# antichar de l'automitrailleuse (à choisir à la main dans le jeu).
IGNORED_EQUIPMENT = {"gw_tank_equipment", "motorized_equipment_0",
                     "armored_car_at_equipment"}

_EQUIPMENT_KEYS = {"soft_attack": "soft", "hard_attack": "hard", "air_attack": "air",
                   "defense": "defense", "breakthrough": "breakthrough",
                   "armor_value": "armor", "ap_attack": "piercing",
                   "hardness": "hardness", "maximum_speed": "speed",
                   "build_cost_ic": "ic", "fuel_consumption": "fuel",
                   "reliability": "reliability"}
_MODIFIER_KEYS = {k: v for k, v in _EQUIPMENT_KEYS.items() if v not in ("ic", "fuel", "reliability")}
# effets propres aux unités, repris tels quels
_EFFECT_FIELDS = {"entrenchment": "entrenchment", "casualty_trickleback": "trickleback",
                  "equipment_capture_factor": "capture", "reliability_factor": "reliability"}

_GROUPS = {"infantry": "infanterie", "mobile": "mobile",
           "combat_support": "artillerie", "mobile_combat_support": "artillerie",
           "armor": "blinde", "armor_combat_support": "blinde", "support": "soutien"}

# ------------------------------------------------------- textes d'info-bulle

_STAT_LABELS = {"soft": "attaque douce", "hard": "attaque dure", "air": "attaque air",
                "defense": "défense", "breakthrough": "percée", "armor": "blindage",
                "piercing": "perforation", "hardness": "dureté", "speed": "vitesse",
                "soft_attack": "attaque douce", "hard_attack": "attaque dure",
                "max_strength": "PV", "initiative": "initiative",
                "supply_consumption": "ravitaillement", "entrenchment": "retranchement",
                "casualty_trickleback": "pertes récupérées",
                "reliability_factor": "fiabilité",
                "equipment_capture_factor": "capture d'équipement"}
_OTHER_LABELS = {
    "default_morale": "récupération",
    "suppression_factor": "suppression",
    "experience_loss_factor": "perte d'expérience",
    "supply_consumption_factor": "consommation de ravitaillement",
    "recovery": "récupération",
    "acclimatization_hot_climate_gain_factor": "acclimatation à la chaleur",
    "acclimatization_cold_climate_gain_factor": "acclimatation au froid",
}
_CATEGORY_LABELS = {
    "category_artillery": "artillerie", "category_all_armor": "blindés",
    "category_all_infantry": "infanterie", "category_light_infantry": "infanterie légère",
    "category_marines": "marines", "category_vehicle_infantry": "infanterie portée",
}


def _signed(value: float, percent: bool) -> str:
    return f"{value * 100:+g} %" if percent else f"{value:+g}"


def _special(unit: dict, modifiers: dict) -> str:
    parts = [f"{_STAT_LABELS[k]} {_signed(v, True)}" for k, v in modifiers.items()
             if k in _STAT_LABELS and v]
    skipped = []
    for mult in unit.get("battalion_mult", []):
        label = _CATEGORY_LABELS.get(mult["category"], mult["category"])
        for stat, value in mult.items():
            if stat in ("category", "add"):
                continue
            percent = not mult.get("add") and True
            if stat in ("initiative", "entrenchment"):
                percent = False
            text_value = _signed(value, percent)
            if stat in _STAT_LABELS:
                parts.append(f"{text_value} {_STAT_LABELS[stat]} ({label})")
            else:
                skipped.append(f"{_OTHER_LABELS.get(stat, stat)} {text_value} ({label})")
    for stat, value in unit.get("effects", {}).items():
        if stat in _EFFECT_FIELDS:
            parts.append(f"{_STAT_LABELS[stat]} {_signed(value, stat != 'entrenchment')}")
        elif stat in _OTHER_LABELS:
            skipped.append(f"{_OTHER_LABELS[stat]} {_signed(value, True)}")
    if skipped:
        parts.append("non calculé : " + ", ".join(skipped))
    return " ; ".join(parts)


# ------------------------------------------------------------ construction

def build_equipment(source: dict) -> dict[str, list[dict]]:
    raw = source["equipment"]
    wanted = {a for uid, (game, _) in UNITS.items() for a in source["units"][game]["need"]}
    table: dict[str, list[dict]] = {}
    for archetype in sorted(wanted):
        base = raw.get(archetype, {"stats": {}})
        variants = []
        for eid, item in raw.items():
            if (item.get("archetype") != archetype or item.get("designer")
                    or eid in IGNORED_EQUIPMENT):
                continue
            # une variante hérite de son archétype tout ce qu'elle ne redéfinit pas
            stats = {**base["stats"], **item["stats"]}
            variants.append({
                "id": eid, "year": item.get("year", base.get("year")),
                "stats": {new: stats[old] for old, new in _EQUIPMENT_KEYS.items()
                          if old in stats}})
        if not variants:   # châssis nu, à équiper dans le concepteur
            if archetype not in raw:
                raise ValueError(f"équipement inconnu : {archetype}")
            variants = [{"id": archetype, "year": base["year"], "a_concevoir": True,
                         "stats": {new: base["stats"][old] for old, new
                                   in _EQUIPMENT_KEYS.items() if old in base["stats"]}}]
        table[archetype] = sorted(variants, key=lambda v: (v["year"], v["id"]))
    return table


def build_unit(uid: str, source: dict, table: dict) -> dict:
    game_id, name = UNITS[uid]
    unit = source["units"][game_id]
    stats = unit["stats"]
    support = unit["group"] == "support"
    regimental = support and unit.get("divisional") is False
    modifiers = {new: stats[old] for old, new in _MODIFIER_KEYS.items() if old in stats}
    fuel_mult = unit.get("effects", {}).get("own_equipment_fuel_consumption_mult")
    if fuel_mult is not None:
        modifiers["fuel_mult"] = fuel_mult
    transport = unit.get("transport", "")
    computed = compute(unit["need"], transport, modifiers, table, GENERATIONS[0][2])
    affects_speed = unit.get("affects_speed") is not False and not regimental
    entry = {
        "id": uid, "jeu": game_id, "nom": name,
        "group": "regimentaire" if regimental else _GROUPS[unit["group"]],
        "categorie_colonne": unit["group"], "line": not support,
        "width": stats.get("combat_width", 0), "hp": stats["max_strength"],
        "org": stats["max_organisation"],
        **{k: computed[k] for k in ("soft", "hard", "air", "defense", "breakthrough",
                                    "armor", "piercing", "hardness", "speed")},
    }
    if uid in ARTILLERY:
        entry["artillery"] = True
    if stats.get("recon"):
        entry["recon"] = stats["recon"]
    if stats.get("initiative"):
        entry["initiative"] = stats["initiative"]
    if unit.get("same_support_type"):
        # plusieurs familles possibles (brigade d'hélicoptères) : séparées par « , »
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
    special = _special(unit, modifiers)
    if special:
        entry["special"] = special
    entry.update({
        "manpower": stats.get("manpower", 0), "training_days": stats.get("training_time", 0),
        "ic_cost": computed["ic_cost"], "supply_use": stats.get("supply_consumption", 0),
        "fuel_capacity": computed["fuel_capacity"], "fuel_use": computed["fuel_use"],
        "categories": unit["categories"], "types": unit.get("types", []),
        "need": unit["need"],
        **{new: unit["effects"][old] for old, new in _EFFECT_FIELDS.items()
           if unit.get("effects", {}).get(old)},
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


def build() -> tuple[list[dict], dict]:
    """``(bataillons, contenu d'equipment.json)``."""
    source = json.loads(SOURCE.read_text(encoding="utf-8"))
    table = build_equipment(source)
    units = [build_unit(uid, source, table) for uid in UNITS]
    equipment = {
        "_comment": f"Généré par tools/build_data.py depuis les fichiers du jeu "
                    f"({source['version']}). Ne pas éditer à la main.",
        "generations": [{"id": i, "nom": n, "year": y} for i, n, y in GENERATIONS],
        "equipment": table,
    }
    return units, equipment


def _dump_lines(header: str, entries: list[str], footer: str) -> str:
    return header + ",\n".join(entries) + footer


def write(units: list[dict], equipment: dict) -> None:
    dumps = lambda v: json.dumps(v, ensure_ascii=False)
    comment = equipment["_comment"] + (" Stats : première génération d'équipement ; "
                                       "unités génériques, sans concepteur de chars.")
    BATTALIONS.write_text(_dump_lines(
        f'{{\n  "_comment": {dumps(comment)},\n  "battalions": [\n',
        ["    " + dumps(u) for u in units], "\n  ]\n}\n"), encoding="utf-8")
    blocks = [f'    {dumps(arch)}: [\n' + ",\n".join("      " + dumps(v) for v in variants)
              + "\n    ]" for arch, variants in equipment["equipment"].items()]
    generations = ",\n".join("    " + dumps(g) for g in equipment["generations"])
    EQUIPMENT.write_text(_dump_lines(
        f'{{\n  "_comment": {dumps(equipment["_comment"])},\n  "generations": [\n'
        f'{generations}\n  ],\n  "equipment": {{\n',
        blocks, "\n  }\n}\n"), encoding="utf-8")


def main(argv: list[str]) -> int:
    units, equipment = build()
    line = sum(1 for u in units if u["line"])
    regimental = sum(1 for u in units if u.get("regimental"))
    print(f"{line} bataillons de ligne, {len(units) - line - regimental} compagnies de "
          f"soutien, {regimental} soutiens régimentaires.")
    for uid, why in EXCLUDED.items():
        print(f"  écarté : {uid} — {why}")
    if "--check" not in argv:
        write(units, equipment)
        print("Écrits : data/battalions.json, data/equipment.json")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
