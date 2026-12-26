"""Agrégation d'une composition en bataillons vers les stats de division
(CDC §6.1), selon les règles des fichiers du jeu :

- HP = somme ; Organisation = moyenne de tous (compagnies incluses) ;
- attaques/défense/percée/attaque aérienne = somme ;
- Blindage = 40 % du max + 60 % de la moyenne (``ARMOR_VS_AVERAGE``) ;
- Perce-blindage = PEN_VS_AVERAGE du max + le reste de la moyenne (MD : 42,5 %) ;
- Largeur = somme des unités, soutiens régimentaires exclus (MD donne une
  largeur à certaines compagnies de soutien) ;
- Dureté = moyenne des bataillons de ligne ;
- Vitesse = celle de l'unité la plus lente, bataillons de ligne et compagnies
  de soutien comprises, sauf celles qui ne comptent pas (``affects_speed = no``
  dans le jeu, soutiens régimentaires) ;
- les compagnies modifient les unités des catégories visées (``battalion_mult``) ;
- Initiative/Recon = sommes.

Concepteur : les bataillons de ligne occupent une grille de 5 colonnes × 5
rangées (une seule catégorie de bataillons par colonne), les compagnies de
soutien 5 emplacements, les soutiens régimentaires un emplacement par colonne.
Deux compagnies d'une même famille (``exclusion``) sont incompatibles.
L'équipement de chaque unité dépend de la génération choisie.

Un bataillon personnalisé a des stats saisies à la main ou, avec ``computed``,
calculées comme en jeu depuis les équipements choisis : ceux du mod (qui
suivent l'année, ou un modèle précis) et ceux du joueur.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, fields, replace

from engine import custom_equipment
from engine.defines import MILITARY
from engine.division import DivisionStats
from engine.effects import Effects, merge
from engine.equipment import choose, compute, pick_variant
from engine.gamedata import DATA_DIR
from engine.rules import RULES
from engine.paths import saves_dir

GRID_COLS = RULES.brigade_width          # MAX_DIVISION_BRIGADE_WIDTH
GRID_ROWS = RULES.brigade_height         # MAX_DIVISION_BRIGADE_HEIGHT (rangées fixes)
MAX_LINE_BATTALIONS = GRID_COLS * GRID_ROWS
MAX_SUPPORT_COMPANIES = RULES.support_height
# Soutien régimentaire : REGIMENTAL_ROWS rangées sous chaque colonne ; la
# rangée r n'est accessible qu'à partir de REGIMENTAL_REQUIRED[r] bataillons
# dans la colonne (MD : 3 rangées, seuils 1, 3 et 5).
REGIMENTAL_ROWS = RULES.regimental_height            # MAX_REGIMENTAL_SUPPORT_HEIGHT
REGIMENTAL_REQUIRED = tuple(RULES.regimental_required)   # REGIMENTAL_SUPPORT_REQUIRED_BATTALIONS
MAX_REGIMENTAL_SUPPORTS = RULES.regimental_width * REGIMENTAL_ROWS
REGIMENTAL_MIN_BATTALIONS = REGIMENTAL_REQUIRED[0]
ARMOR_VS_AVERAGE = RULES.armor_vs_average   # NDefines.NMilitary.ARMOR_VS_AVERAGE
PEN_VS_AVERAGE = RULES.pen_vs_average       # NDefines.NMilitary.PEN_VS_AVERAGE

# Catégorie de colonne du jeu -> libellé, et valeur par défaut d'un bataillon
# personnalisé d'après son groupe d'affichage.
COLUMN_LABELS = {
    "infantry": "infanterie", "special_forces": "forces spéciales",
    "marine_infantry": "infanterie de marine", "mobile": "mobile",
    "airborne_infantry": "aéroporté", "light_bat": "bataillons légers",
    "armor": "blindés", "militia": "milice", "airmobile": "aéromobile",
    "combat_support": "appui", "support": "soutien",
}
# groupe d'affichage d'un bataillon personnalisé -> catégorie de colonne
_DEFAULT_COLUMN = {**{c: c for c in COLUMN_LABELS},
                   "soutien": "support", "regimentaire": "support"}
# stat du jeu modifiée par une compagnie -> attribut du bataillon
_MULT_STATS = {"soft_attack": "soft", "hard_attack": "hard",
               "breakthrough": "breakthrough", "max_strength": "hp",
               "initiative": "initiative", "supply_consumption": "supply_use",
               "max_organisation": "org", "recon": "recon", "entrenchment": "entrenchment",
               "ap_attack": "piercing", "armor_value": "armor", "defense": "defense",
               "air_attack": "air", "maximum_speed": "speed"}
# bonus de doctrine : ajoutés aux pourcentages de l'unité sur son équipement…
_DOCTRINE_PERCENT = {"soft_attack": "soft", "hard_attack": "hard", "air_attack": "air",
                     "defense": "defense", "breakthrough": "breakthrough",
                     "armor_value": "armor", "ap_attack": "piercing",
                     "maximum_speed": "speed"}
# … ou ajoutés tels quels
_DOCTRINE_FLAT = {"max_strength": "hp", "max_organisation": "org", "combat_width": "width",
                  "recon": "recon", "initiative": "initiative",
                  "entrenchment": "entrenchment", "casualty_trickleback": "trickleback",
                  "equipment_capture_factor": "capture", "reliability": "reliability",
                  "reliability_factor": "reliability"}
# bonus d'une doctrine sur un équipement (× 1 + bonus) -> statistique de la variante
_EQUIPMENT_BONUS = {**_DOCTRINE_PERCENT, "hardness": "hardness", "build_cost_ic": "ic",
                    "fuel_consumption": "fuel", "fuel_consumption_factor": "fuel",
                    "reliability": "reliability"}
MIN_SUPPLY_USE = MILITARY["MIN_SUPPLY_CONSUMPTION"]

CUSTOM_BATTALIONS_PATH = saves_dir() / "battalions_custom.json"


@dataclass(frozen=True)
class BattalionDef:
    id: str
    nom: str
    group: str
    line: bool
    width: float
    hp: float
    org: float
    soft: float
    hard: float
    air: float
    defense: float
    breakthrough: float
    armor: float
    piercing: float
    hardness: float
    speed: float
    artillery: bool = False
    recon: float = 0.0
    initiative: float = 0.0
    special: str = ""
    # Infos de conception (affichage uniquement, pas utilisées par le combat)
    manpower: float = 0.0
    training_days: float = 0.0
    ic_cost: float = 0.0
    supply_use: float = 0.0
    fuel_capacity: float = 0.0
    fuel_use: float = 0.0
    exclusion: str = ""        # famille de compagnies mutuellement exclusives
    slows_division: bool = False   # sa vitesse limite celle de la division
    note: str = ""             # réserve sur la fiabilité des données source
    custom: bool = False       # bataillon personnalisé (créé par l'utilisateur)
    computed: bool = False     # personnalisé : stats calculées depuis ``need``
    # --- données du jeu (data/battalions.json)
    jeu: str = ""              # identifiant dans les fichiers du jeu
    categorie_colonne: str = ""    # une seule catégorie par colonne
    categories: list = field(default_factory=list)   # visées par les compagnies
    battalion_mult: list = field(default_factory=list)
    terrain: dict = field(default_factory=dict)
    need: dict = field(default_factory=dict)         # équipement requis
    transport: str = ""
    modifiers: dict = field(default_factory=dict)    # modificateurs d'équipement
    ignores_speed: bool = False    # bataillon sans effet sur la vitesse
    regimental: bool = False       # soutien rattaché à une colonne
    types: list = field(default_factory=list)      # infantry, armor, motorized…
    entrenchment: float = 0.0      # points de retranchement ajoutés à la division
    trickleback: float = 0.0       # part des pertes humaines récupérée
    capture: float = 0.0           # part de l'équipement ennemi perdu récupérée
    reliability: float = 0.0       # bonus de fiabilité de l'équipement
    allowed_columns: list = field(default_factory=list)

    def __str__(self):
        return self.nom

    def to_dict(self) -> dict:
        d = asdict(self)
        d.pop("custom", None)   # ne pas persister le drapeau interne
        return d


_FIELD_NAMES = {f.name for f in fields(BattalionDef)}


def _def_from_dict(data: dict, custom: bool = False) -> BattalionDef:
    kwargs = {k: v for k, v in data.items() if k in _FIELD_NAMES}
    kwargs["custom"] = custom
    if not kwargs.get("categorie_colonne"):
        kwargs["categorie_colonne"] = _DEFAULT_COLUMN.get(kwargs.get("group"), "")
    return BattalionDef(**kwargs)


def _load_official() -> dict[str, BattalionDef]:
    with open(DATA_DIR / "battalions.json", encoding="utf-8") as f:
        payload = json.load(f)
    return {b["id"]: _def_from_dict(b) for b in payload["battalions"]}


def load_custom() -> dict[str, BattalionDef]:
    """Bataillons personnalisés (saves/battalions_custom.json)."""
    if not CUSTOM_BATTALIONS_PATH.exists():
        return {}
    try:
        with open(CUSTOM_BATTALIONS_PATH, encoding="utf-8") as f:
            payload = json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}
    result = {}
    for entry in payload:
        if isinstance(entry, dict) and entry.get("id"):
            result[entry["id"]] = _def_from_dict(entry, custom=True)
    return result


# ------------------------------------------------- générations d'équipement

DEFAULT_EQUIPMENT = "basic"


def _load_equipment() -> tuple[dict[str, dict], dict[str, list[dict]]]:
    with open(DATA_DIR / "equipment.json", encoding="utf-8") as f:
        payload = json.load(f)
    return ({g["id"]: g for g in payload["generations"]}, payload["equipment"])


EQUIPMENT_GENERATIONS, _GAME_EQUIPMENT = _load_equipment()
# Équipement requis -> modèles triés par année. Aux familles du jeu s'ajoutent
# chacun de leurs modèles, seul, et les équipements du joueur.
EQUIPMENT_TABLE: dict[str, list[dict]] = {}
CUSTOM_EQUIPMENT: dict[str, dict] = {}
# modèle précis ou équipement du joueur -> famille du mod, visée par les doctrines
EQUIPMENT_FAMILY: dict[str, str] = {}


def _reload_equipment() -> None:
    CUSTOM_EQUIPMENT.clear()
    CUSTOM_EQUIPMENT.update(custom_equipment.load())
    EQUIPMENT_TABLE.clear()
    EQUIPMENT_TABLE.update({v["id"]: [v] for variants in _GAME_EQUIPMENT.values()
                            for v in variants})
    EQUIPMENT_TABLE.update(_GAME_EQUIPMENT)
    EQUIPMENT_TABLE.update({i: [custom_equipment.variant(e)]
                            for i, e in CUSTOM_EQUIPMENT.items()})
    EQUIPMENT_FAMILY.clear()
    EQUIPMENT_FAMILY.update({v["id"]: family for family, variants in _GAME_EQUIPMENT.items()
                             for v in variants})
    EQUIPMENT_FAMILY.update({i: e.get("famille", "") for i, e in CUSTOM_EQUIPMENT.items()})


def equipment_family(equipment_id: str) -> str:
    return EQUIPMENT_FAMILY.get(equipment_id, equipment_id)


def equipment_name(equipment_id: str) -> str:
    """Nom d'un équipement du joueur, d'un modèle du mod ou d'une famille."""
    first = EQUIPMENT_TABLE[equipment_id][0]
    if equipment_id in _GAME_EQUIPMENT:
        return first["nom"].replace(str(first["year"]), "").strip()
    return first["nom"]


def families() -> list[tuple[str, str]]:
    """(nom, identifiant) des familles d'équipement du mod."""
    return sorted((equipment_name(a), a) for a in _GAME_EQUIPMENT)


def game_models() -> list[tuple[str, dict]]:
    """(libellé, modèle) de chaque équipement précis du jeu."""
    return sorted(((_dated(v["nom"], v["year"]), v)
                   for variants in _GAME_EQUIPMENT.values() for v in variants),
                  key=lambda choice: choice[0])


def equipment_choices() -> list[tuple[str, str]]:
    """(libellé, identifiant) des équipements qu'un bataillon peut recevoir."""
    own = sorted((f"★ {e['nom']}", i) for i, e in CUSTOM_EQUIPMENT.items())
    by_year = [(f"{name} — modèle de l'année", a) for name, a in families()]
    return own + by_year + [(label, v["id"]) for label, v in game_models()]


def computed_unit(unit: BattalionDef) -> BattalionDef:
    """Bataillon personnalisé avec les stats de ses équipements de base. Un
    équipement supprimé depuis est retiré."""
    need = {a: q for a, q in unit.need.items() if a in EQUIPMENT_TABLE}
    transport = unit.transport if unit.transport in need else ""
    year = EQUIPMENT_GENERATIONS[DEFAULT_EQUIPMENT]["year"]
    return replace(unit, need=need, transport=transport,
                   **compute(transport, unit.modifiers,
                             choose(need, EQUIPMENT_TABLE, year), need))


_OFFICIAL: dict[str, BattalionDef] = _load_official()
BATTALIONS: dict[str, BattalionDef] = {}
LINE_BATTALIONS: dict[str, BattalionDef] = {}
SUPPORT_COMPANIES: dict[str, BattalionDef] = {}


def reload() -> None:
    """Recompose les équipements, puis BATTALIONS = officiels + personnalisés
    (les personnalisés de même identifiant priment). À rappeler après toute
    édition."""
    global BATTALIONS, LINE_BATTALIONS, SUPPORT_COMPANIES
    _reload_equipment()
    merged = dict(_OFFICIAL)
    merged.update({i: computed_unit(b) if b.computed else b for i, b in load_custom().items()})
    BATTALIONS = merged
    LINE_BATTALIONS = {k: b for k, b in merged.items() if b.line}
    SUPPORT_COMPANIES = {k: b for k, b in merged.items() if not b.line}


reload()


FIRST_YEAR = EQUIPMENT_GENERATIONS[DEFAULT_EQUIPMENT]["year"]
LAST_YEAR = max(g["year"] for g in EQUIPMENT_GENERATIONS.values())


def _load_countries() -> dict[str, str]:
    path = DATA_DIR / "countries.json"
    if not path.exists():
        return {}
    with open(path, encoding="utf-8") as f:
        return json.load(f)["countries"]


COUNTRIES = _load_countries()      # pays qui ont au moins un nom de variante


def normalize_country(country: str | None) -> str:
    return country if country in COUNTRIES else ""


def chosen_variants(units: list[BattalionDef], equipment: str) -> dict[str, dict]:
    """Variante retenue pour chaque équipement requis par ces unités."""
    year = equipment_year(equipment)
    chosen: dict[str, dict] = {}
    for unit in units:
        if unit.custom and not unit.computed:
            continue
        for archetype in unit.need:
            if archetype in EQUIPMENT_TABLE and archetype not in chosen:
                chosen[archetype] = pick_variant(EQUIPMENT_TABLE[archetype], year)
    return chosen


def variant_label(variant: dict, country: str = "") -> str:
    """« AMX-56 Leclerc (CCP 1995) » pour un pays qui nomme la variante,
    sinon le nom générique."""
    named = variant.get("pays", {}).get(country) if country else None
    return f"{named} ({variant['nom']})" if named else variant["nom"]


def _dated(label: str, year: int) -> str:
    return label if not year or str(year) in label else f"{label} — {year}"


def equipment_names(battalions: list[str], supports: list[str], equipment: str,
                    country: str = "", regimental: list[str] = ()) -> list[str]:
    """Noms et années des matériels de la division (pour l'affichage)."""
    units = [BATTALIONS[u] for u in [*battalions, *supports, *regimental] if u in BATTALIONS]
    return [_dated(variant_label(v, country), v["year"])
            for v in chosen_variants(units, equipment).values()]


def equipment_year(equipment: str | None) -> int:
    """Année du matériel : celle d'une génération, ou l'année écrite telle quelle."""
    key = normalize_equipment(equipment)
    return FIRST_YEAR if key == DEFAULT_EQUIPMENT else int(key)


def equipment_of_year(year: int) -> str:
    """Identifiant de l'année ; « basic » pour la première (anciennes sauvegardes)."""
    year = min(max(int(year), FIRST_YEAR), LAST_YEAR)
    return DEFAULT_EQUIPMENT if year == FIRST_YEAR else str(year)


def equipment_label(equipment: str) -> str:
    return f"Matériel de {equipment_year(equipment)}"


def is_equipment(equipment) -> bool:
    return equipment == DEFAULT_EQUIPMENT or (
        str(equipment).isdigit() and FIRST_YEAR < int(equipment) <= LAST_YEAR)


def normalize_equipment(equipment: str | None) -> str:
    """Identifiant valide (retombe sur l'équipement de base si inconnu)."""
    return str(equipment) if is_equipment(equipment) else DEFAULT_EQUIPMENT


def improved(variant: dict, bonus: dict) -> dict:
    """Variante × (1 + bonus) pour chaque statistique que la doctrine améliore."""
    stats = dict(variant["stats"])
    for key, attr in _EQUIPMENT_BONUS.items():
        if key in bonus and attr in stats:
            stats[attr] *= 1 + bonus[key]
    return {**variant, "stats": stats}


def fitted_variants(need: dict, year: int, effects: Effects | None) -> dict[str, dict]:
    """Variante de chaque équipement requis, bonus d'équipement de la doctrine compris."""
    chosen = choose(need, EQUIPMENT_TABLE, year)
    if effects is None or not effects.equipment:
        return chosen
    return {arch: improved(v, effects.equipment.get(equipment_family(arch), {})) for arch, v in chosen.items()}


def with_equipment(unit: BattalionDef, equipment: str, fuel: float = 1.0,
                   bonus: dict | None = None, effects: Effects | None = None) -> BattalionDef:
    """Stats d'une unité avec le matériel d'une année : pour chaque équipement
    requis, la variante la plus récente de cette année-là. ``bonus`` :
    pourcentages de doctrine, ajoutés à ceux de l'unité ; ``effects`` : bonus de
    doctrine sur les équipements. Les bataillons personnalisés aux stats
    manuelles les gardent."""
    if (unit.custom and not unit.computed) or not unit.need:
        return replace(unit, **{k: getattr(unit, k) * (1 + v) for k, v in (bonus or {}).items()})
    if (equipment == DEFAULT_EQUIPMENT and not bonus and fuel >= 1
            and not (effects and set(map(equipment_family, unit.need)) & set(effects.equipment))):
        return unit
    modifiers = dict(unit.modifiers)
    merge(modifiers, bonus or {})
    return replace(unit, **compute(unit.transport, modifiers, fitted_variants(
        unit.need, equipment_year(equipment), effects), unit.need, fuel))


def _doctrine_stats(unit: BattalionDef, effects: Effects | None) -> dict:
    return effects.unit_stats([unit.jeu, *unit.categories]) if effects else {}


def _with_doctrine(unit: BattalionDef, stats: dict) -> BattalionDef:
    """Bonus fixes d'une doctrine et ajustements de terrain."""
    if not stats:
        return unit
    changes = {attr: getattr(unit, attr) + stats[key]
               for key, attr in _DOCTRINE_FLAT.items() if key in stats}
    if "max_strength_factor" in stats:
        changes["hp"] = changes.get("hp", unit.hp) * (1 + stats["max_strength_factor"])
    if "supply_consumption" in stats or "supply_consumption_factor" in stats:
        changes["supply_use"] = max(
            (unit.supply_use + stats.get("supply_consumption", 0.0))
            * (1 + stats.get("supply_consumption_factor", 0.0)),
            min(unit.supply_use, MIN_SUPPLY_USE))
    if "fuel_consumption_factor" in stats:
        rate = 1 + stats["fuel_consumption_factor"]
        changes["fuel_use"], changes["fuel_capacity"] = unit.fuel_use * rate, unit.fuel_capacity * rate
    terrain = {k: v for k, v in stats.items() if isinstance(v, dict)}
    if terrain:
        changes["terrain"] = {k: dict(v) for k, v in unit.terrain.items()}
        merge(changes["terrain"], terrain)
    return replace(unit, **changes)


def _company_bonuses(units: list[BattalionDef], effects: Effects | None) -> list[dict]:
    bonuses = [mult for unit in units for mult in unit.battalion_mult]
    if effects:
        present = {key for unit in units for key in (unit.jeu, *unit.categories)}
        bonuses += [{"category": s["cible"], "add": s["ajout"], **s["stats"]}
                    for s in effects.support if s["source"] in present]
    return bonuses


def _apply_company_effects(units: list[BattalionDef],
                           effects: Effects | None = None) -> list[BattalionDef]:
    """Applique les ``battalion_mult`` des compagnies présentes (les leurs et
    ceux de la doctrine) à toutes les unités des catégories visées : bonus en
    pourcentage cumulés, puis ajouts."""
    bonuses = _company_bonuses(units, effects)
    result = []
    for unit in units:
        percent: dict[str, float] = {}
        flat: dict[str, float] = {}
        for mult in bonuses:
            if mult["category"] not in unit.categories:
                continue
            for stat, value in mult.items():
                if stat in _MULT_STATS:
                    # l'initiative est une part : toujours ajoutée, comme en jeu
                    add = mult.get("add") or stat == "initiative"
                    target = flat if add else percent
                    attr = _MULT_STATS[stat]
                    target[attr] = target.get(attr, 0.0) + value
        if percent or flat:
            unit = replace(unit, **{
                a: getattr(unit, a) * (1 + percent.get(a, 0.0)) + flat.get(a, 0.0)
                for a in {*percent, *flat}})
        result.append(unit)
    return result


def effective_units(battalions: list[str], supports: list[str],
                    equipment: str = DEFAULT_EQUIPMENT,
                    regimental: list[str] = (),
                    effects: Effects | None = None, fuel: float = 1.0) -> list[BattalionDef]:
    """Unités de la division (lignes, puis soutiens) avec leur équipement, la
    doctrine du pays et les effets des compagnies. Les identifiants inconnus
    sont ignorés."""
    ids = [*battalions, *supports, *regimental]
    units = []
    for unit in (BATTALIONS[u] for u in ids if u in BATTALIONS):
        stats = _doctrine_stats(unit, effects)
        bonus = {attr: stats[key] for key, attr in _DOCTRINE_PERCENT.items() if key in stats}
        units.append(_with_doctrine(
            with_equipment(unit, equipment, fuel, bonus, effects), stats))
    return _apply_company_effects(units, effects)


def equipment_used(units: list[BattalionDef], equipment: str,
                   country: str = "", effects: Effects | None = None) -> dict[str, dict]:
    """Équipement nécessaire à la division : modèle -> quantité, coût, fiabilité."""
    total: dict[str, dict] = {}
    for unit in units:
        if unit.custom and not unit.computed:
            continue
        for arch, variant in fitted_variants(unit.need, equipment_year(equipment),
                                             effects).items():
            entry = total.setdefault(variant["id"], {"nom": variant_label(variant, country),
                                            "quantite": 0.0,
                                            "ic": variant["stats"].get("ic", 0.0),
                                            "fiabilite": variant["stats"].get("reliability", 1.0)})
            entry["quantite"] += unit.need[arch]
    return total


def is_artillery(battalion_id: str) -> bool:
    b = BATTALIONS.get(battalion_id)
    return b is not None and b.artillery


def validate(battalions: list[str], supports: list[str],
             regimental: list[str] = ()) -> list[str]:
    """Renvoie la liste des problèmes de composition (vide = valide), hors
    disposition dans la grille (voir ``validate_grid``)."""
    problems = []
    if len(battalions) > MAX_LINE_BATTALIONS:
        problems.append(f"Plus de {MAX_LINE_BATTALIONS} bataillons de ligne.")
    if len(supports) > MAX_SUPPORT_COMPANIES:
        problems.append(f"Plus de {MAX_SUPPORT_COMPANIES} compagnies de soutien.")
    if len(regimental) > MAX_REGIMENTAL_SUPPORTS:
        problems.append(f"Plus de {MAX_REGIMENTAL_SUPPORTS} soutiens régimentaires.")
    for bid in battalions:
        if bid not in LINE_BATTALIONS:
            problems.append(f"Bataillon inconnu ou non de ligne : {bid}")
    for rid in regimental:
        if rid not in SUPPORT_COMPANIES or not SUPPORT_COMPANIES[rid].regimental:
            problems.append(f"Soutien régimentaire inconnu : {rid}")
    seen = set()
    for sid in supports:
        if sid not in SUPPORT_COMPANIES:
            problems.append(f"Compagnie de soutien inconnue : {sid}")
        elif SUPPORT_COMPANIES[sid].regimental:
            problems.append(f"« {SUPPORT_COMPANIES[sid].nom} » est un soutien "
                            f"régimentaire (emplacement sous une colonne).")
        elif sid in seen:
            problems.append(f"Compagnie de soutien en double : {sid}")
        seen.add(sid)
    families: dict[str, str] = {}
    for sid in supports:
        support = SUPPORT_COMPANIES.get(sid)
        if support is None:
            continue
        for family in exclusion_families(support):
            other = families.get(family)
            if other is not None and other != sid:
                problems.append(f"« {support.nom} » est incompatible avec "
                                f"« {SUPPORT_COMPANIES[other].nom} » (même famille).")
            families.setdefault(family, sid)
    return problems


def exclusion_families(unit: BattalionDef) -> set[str]:
    """Familles d'exclusion d'une compagnie (``same_support_type`` du jeu ;
    plusieurs possibles, séparées par des virgules)."""
    return {f.strip() for f in unit.exclusion.split(",") if f.strip()}


def blocked_by(support_id: str, supports: list[str]) -> str | None:
    """Id de la compagnie déjà présente qui interdit ``support_id``
    (famille d'exclusion commune), ou ``None``."""
    candidate = SUPPORT_COMPANIES.get(support_id)
    if candidate is None:
        return None
    mine = exclusion_families(candidate)
    if not mine:
        return None
    for sid in supports:
        other = SUPPORT_COMPANIES.get(sid)
        if other is not None and sid != support_id and mine & exclusion_families(other):
            return sid
    return None


# ------------------------------------------------------------------ grille

def column_category(unit_id: str) -> str:
    unit = LINE_BATTALIONS.get(unit_id)
    return unit.categorie_colonne if unit else ""


def column_units(slots: list[str | None], column: int) -> list[str]:
    return [b for b in slots[column * GRID_ROWS:(column + 1) * GRID_ROWS] if b]


def _category_names(categories: set[str]) -> str:
    return ", ".join(sorted(COLUMN_LABELS.get(c, c) for c in categories))


def regimental_position(index: int) -> tuple[int, int]:
    """Emplacement régimentaire -> (colonne, rangée) ; indice =
    ``colonne * REGIMENTAL_ROWS + rangée``."""
    return index // REGIMENTAL_ROWS, index % REGIMENTAL_ROWS


def regimental_problem(slots: list[str | None], index: int,
                       regimental_id: str) -> str | None:
    """Raison qui interdit ce soutien régimentaire à cet emplacement."""
    unit = SUPPORT_COMPANIES.get(regimental_id)
    if unit is None or not unit.regimental:
        return f"Soutien régimentaire inconnu : {regimental_id}"
    column, row = regimental_position(index)
    cells = column_units(slots, column)
    required = REGIMENTAL_REQUIRED[min(row, len(REGIMENTAL_REQUIRED) - 1)]
    if len(cells) < required:
        return (f"Colonne {column + 1}, rangée {row + 1} : « {unit.nom} » demande au "
                f"moins {required} bataillon{'s' if required > 1 else ''} dans la colonne.")
    refused = {column_category(b) for b in cells} - set(unit.allowed_columns)
    if refused:
        return (f"Colonne {column + 1} : « {unit.nom} » ne va pas avec la catégorie "
                f"{_category_names(refused)}.")
    return None


def grid_problems(slots: list[str | None],
                  regimental_slots: list[str | None] = ()) -> list[str]:
    """Problèmes de disposition : colonnes mélangées, soutiens régimentaires."""
    problems = []
    for column in range(GRID_COLS):
        categories = {column_category(b) for b in column_units(slots, column)} - {""}
        if len(categories) > 1:
            problems.append(f"Colonne {column + 1} : catégories mélangées "
                            f"({_category_names(categories)}).")
    for index, rid in enumerate(regimental_slots):
        problem = regimental_problem(slots, index, rid) if rid else None
        if problem:
            problems.append(problem)
    return problems


def validate_grid(slots: list[str | None], supports: list[str],
                  regimental_slots: list[str | None] = ()) -> list[str]:
    """Tous les problèmes d'une division disposée dans la grille."""
    return (validate(list_from_slots(slots), supports,
                     [r for r in regimental_slots if r])
            + grid_problems(slots, regimental_slots))


def slots_from_list(battalions: list[str]) -> list[str | None]:
    """Liste compacte -> 25 emplacements, colonne par colonne (indice =
    ``colonne * GRID_ROWS + rangée``). Chaque catégorie commence une nouvelle
    colonne ; si cela dépasse la grille, les cases sont remplies à la suite."""
    compact = battalions[:MAX_LINE_BATTALIONS]
    groups: dict[str, list[str]] = {}
    for bid in compact:
        groups.setdefault(column_category(bid), []).append(bid)
    slots: list[str | None] = [None] * MAX_LINE_BATTALIONS
    columns = [-(-len(g) // GRID_ROWS) for g in groups.values()]
    if sum(columns) <= GRID_COLS:
        start = 0
        for group, count in zip(groups.values(), columns):
            slots[start:start + len(group)] = group
            start += count * GRID_ROWS
    else:
        slots[:len(compact)] = compact
    return slots


def list_from_slots(slots: list[str | None]) -> list[str]:
    """25 emplacements -> liste compacte (ordre des emplacements)."""
    return [bid for bid in slots if bid]


@dataclass
class DesignInfo:
    """Chiffres de conception d'une division (hors stats de combat)."""
    manpower: float = 0.0
    training_days: float = 0.0
    ic_cost: float = 0.0
    supply_use: float = 0.0
    fuel_capacity: float = 0.0
    fuel_use: float = 0.0


def design_info(battalions: list[str], supports: list[str],
                equipment: str = DEFAULT_EQUIPMENT,
                regimental: list[str] = ()) -> DesignInfo:
    """Effectif, entraînement (le plus long), coût IC, ravitaillement et
    carburant. Les identifiants inconnus sont ignorés."""
    units = effective_units(battalions, supports,
                            normalize_equipment(equipment), regimental)
    return DesignInfo(
        manpower=sum(u.manpower for u in units),
        training_days=max((u.training_days for u in units), default=0.0),
        ic_cost=round(sum(u.ic_cost for u in units), 2),
        supply_use=round(sum(u.supply_use for u in units), 3),
        fuel_capacity=round(sum(u.fuel_capacity for u in units), 1),
        fuel_use=round(sum(u.fuel_use for u in units), 2),
    )


def terrain_modifiers(battalions: list[str], supports: list[str],
                      regimental: list[str] = (),
                      effects: Effects | None = None) -> dict[str, dict[str, float]]:
    """Modificateurs de terrain de la division : moyenne des bataillons de
    ligne, plus la somme des compagnies (appliqués au combat par ``engine.modifiers``)."""
    def known(ids):
        units = [BATTALIONS[u] for u in ids if u in BATTALIONS]
        return [_with_doctrine(u, _doctrine_stats(u, effects)) for u in units]

    line, companies = known(battalions), known([*supports, *regimental])
    result: dict[str, dict[str, float]] = {}
    for units, weight in ((line, 1 / len(line) if line else 0.0), (companies, 1.0)):
        for unit in units:
            for terrain, values in unit.terrain.items():
                for key, value in values.items():
                    entry = result.setdefault(terrain, {})
                    entry[key] = entry.get(key, 0.0) + value * weight
    rounded = {t: {k: round(v, 4) for k, v in values.items() if round(v, 4)}
               for t, values in result.items()}
    return {t: values for t, values in rounded.items() if values}


def aggregate(battalions: list[str], supports: list[str],
              equipment: str = DEFAULT_EQUIPMENT,
              regimental: list[str] = (),
              effects: Effects | None = None, fuel: float = 1.0) -> tuple[DivisionStats, float]:
    """Calcule les stats finales d'une division composée.

    ``equipment`` : année du matériel (« 2005 », ou « basic » pour la première) ;
    ``effects`` : doctrine du pays ;
    ``fuel`` : réserve de carburant (0 à 1).
    Renvoie ``(stats, recon)``. Lève ``ValueError`` si la composition ou la
    génération est invalide.
    """
    if not is_equipment(equipment):
        raise ValueError(f"Année de matériel inconnue : {equipment}")
    problems = validate(battalions, supports, regimental)
    if problems:
        raise ValueError(" ; ".join(problems))

    all_units = effective_units(battalions, supports, equipment, regimental,
                                effects, fuel)
    if not all_units:
        return DivisionStats(), 0.0
    line = all_units[:len(battalions)]
    companies = all_units[len(battalions):]

    stats = DivisionStats()
    stats.hp = sum(u.hp for u in all_units)
    stats.organisation = sum(u.org for u in all_units) / len(all_units)
    stats.soft_attack = sum(u.soft for u in all_units)
    stats.hard_attack = sum(u.hard for u in all_units)
    stats.air_attack = sum(u.air for u in all_units)
    stats.defense = sum(u.defense for u in all_units)
    stats.breakthrough = sum(u.breakthrough for u in all_units)

    armors = [u.armor for u in all_units]
    stats.armor = (ARMOR_VS_AVERAGE * max(armors)
                   + (1 - ARMOR_VS_AVERAGE) * sum(armors) / len(armors))
    piercings = [u.piercing for u in all_units]
    stats.piercing = (PEN_VS_AVERAGE * max(piercings)
                      + (1 - PEN_VS_AVERAGE) * sum(piercings) / len(piercings))

    # Largeur : toutes les unités (MD donne une largeur à certaines compagnies
    # de soutien), sauf les soutiens régimentaires, qui n'élargissent pas.
    stats.width = float(sum(u.width for u in all_units if not u.regimental))
    stats.hardness = (sum(u.hardness for u in line) / len(line)) if line else 0.0
    speeds = [u.speed for u in line if not u.ignores_speed]
    speeds += [u.speed for u in companies if u.slows_division and u.speed > 0]
    stats.speed = float(round(min(speeds, default=4.0), 2))
    stats.initiative = float(round(sum(u.initiative for u in all_units), 4))
    recon = sum(u.recon for u in all_units)

    # Arrondis d'affichage raisonnables
    for attr in ("hp", "organisation", "soft_attack", "hard_attack", "air_attack",
                 "defense", "breakthrough", "armor", "piercing"):
        setattr(stats, attr, float(round(getattr(stats, attr), 2)))
    stats.hardness = float(round(stats.hardness, 3))
    return stats, float(recon)
