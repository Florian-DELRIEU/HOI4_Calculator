"""Agrégation d'une composition en bataillons vers les stats de division
(CDC §6.1), selon les règles des fichiers du jeu :

- HP = somme ; Organisation = moyenne de tous (compagnies incluses) ;
- attaques/défense/percée/attaque aérienne = somme ;
- Blindage = 40 % du max + 60 % de la moyenne (``ARMOR_VS_AVERAGE``) ;
- Perce-blindage = 40 % du max + 60 % de la moyenne (``PEN_VS_AVERAGE``) ;
- Largeur = somme des bataillons de ligne (soutiens = 0) ;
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
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, fields, replace

from engine.division import DivisionStats
from engine.equipment import compute
from engine.gamedata import DATA_DIR
from engine.paths import saves_dir

GRID_COLS = 5
GRID_ROWS = 5
MAX_LINE_BATTALIONS = GRID_COLS * GRID_ROWS
MAX_SUPPORT_COMPANIES = 5
MAX_REGIMENTAL_SUPPORTS = GRID_COLS      # un emplacement sous chaque colonne
REGIMENTAL_MIN_BATTALIONS = 3            # REGIMENTAL_SUPPORT_REQUIRED_BATTALIONS
ARMOR_VS_AVERAGE = 0.4                   # NDefines.NMilitary.ARMOR_VS_AVERAGE
PEN_VS_AVERAGE = 0.4                     # NDefines.NMilitary.PEN_VS_AVERAGE

# Catégorie de colonne du jeu -> libellé, et valeur par défaut d'un bataillon
# personnalisé d'après son groupe d'affichage.
COLUMN_LABELS = {
    "infantry": "infanterie", "mobile": "mobile", "combat_support": "appui",
    "mobile_combat_support": "appui mobile", "armor": "blindés",
    "armor_combat_support": "appui blindé", "support": "soutien",
}
_DEFAULT_COLUMN = {"infanterie": "infantry", "mobile": "mobile",
                   "artillerie": "combat_support", "blinde": "armor",
                   "soutien": "support", "regimentaire": "support"}
# stat du jeu modifiée par une compagnie -> attribut du bataillon
_MULT_STATS = {"soft_attack": "soft", "hard_attack": "hard",
               "breakthrough": "breakthrough", "max_strength": "hp",
               "initiative": "initiative", "supply_consumption": "supply_use"}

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


_OFFICIAL: dict[str, BattalionDef] = _load_official()
BATTALIONS: dict[str, BattalionDef] = {}
LINE_BATTALIONS: dict[str, BattalionDef] = {}
SUPPORT_COMPANIES: dict[str, BattalionDef] = {}


def reload() -> None:
    """Recompose BATTALIONS = officiels + personnalisés (les personnalisés
    de même identifiant priment). À rappeler après toute édition."""
    global BATTALIONS, LINE_BATTALIONS, SUPPORT_COMPANIES
    merged = dict(_OFFICIAL)
    merged.update(load_custom())
    BATTALIONS = merged
    LINE_BATTALIONS = {k: b for k, b in merged.items() if b.line}
    SUPPORT_COMPANIES = {k: b for k, b in merged.items() if not b.line}


reload()


# ------------------------------------------------- générations d'équipement

DEFAULT_EQUIPMENT = "basic"


def _load_equipment() -> tuple[dict[str, dict], dict[str, list[dict]]]:
    with open(DATA_DIR / "equipment.json", encoding="utf-8") as f:
        payload = json.load(f)
    return ({g["id"]: g for g in payload["generations"]}, payload["equipment"])


EQUIPMENT_GENERATIONS, EQUIPMENT_TABLE = _load_equipment()


def equipment_label(equipment: str) -> str:
    gen = EQUIPMENT_GENERATIONS.get(equipment)
    return gen["nom"] if gen else equipment


def normalize_equipment(equipment: str | None) -> str:
    """Identifiant valide (retombe sur l'équipement de base si inconnu)."""
    return equipment if equipment in EQUIPMENT_GENERATIONS else DEFAULT_EQUIPMENT


def with_equipment(unit: BattalionDef, equipment: str) -> BattalionDef:
    """Stats d'une unité pour une génération d'équipement : pour chaque
    équipement requis, la variante la plus récente disponible cette année-là.
    Les bataillons personnalisés sont inchangés."""
    if unit.custom or not unit.need or equipment == DEFAULT_EQUIPMENT:
        return unit
    year = EQUIPMENT_GENERATIONS[equipment]["year"]
    return replace(unit, **compute(unit.need, unit.transport, unit.modifiers,
                                   EQUIPMENT_TABLE, year))


def _apply_company_effects(units: list[BattalionDef]) -> list[BattalionDef]:
    """Applique les ``battalion_mult`` des compagnies présentes à toutes les
    unités des catégories visées (bonus en pourcentage cumulés, puis ajouts)."""
    bonuses = [mult for unit in units for mult in unit.battalion_mult]
    result = []
    for unit in units:
        percent: dict[str, float] = {}
        flat: dict[str, float] = {}
        for mult in bonuses:
            if mult["category"] not in unit.categories:
                continue
            for stat, value in mult.items():
                if stat in _MULT_STATS:
                    target = flat if mult.get("add") else percent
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
                    regimental: list[str] = ()) -> list[BattalionDef]:
    """Unités de la division (lignes, puis soutiens) avec leur équipement et
    les effets des compagnies. Les identifiants inconnus sont ignorés."""
    ids = [*battalions, *supports, *regimental]
    return _apply_company_effects(
        [with_equipment(BATTALIONS[u], equipment) for u in ids if u in BATTALIONS])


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


def regimental_problem(slots: list[str | None], column: int,
                       regimental_id: str) -> str | None:
    """Raison qui interdit ce soutien régimentaire sous cette colonne."""
    unit = SUPPORT_COMPANIES.get(regimental_id)
    if unit is None or not unit.regimental:
        return f"Soutien régimentaire inconnu : {regimental_id}"
    cells = column_units(slots, column)
    if len(cells) < REGIMENTAL_MIN_BATTALIONS:
        return (f"Colonne {column + 1} : « {unit.nom} » demande au moins "
                f"{REGIMENTAL_MIN_BATTALIONS} bataillons.")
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
    for column, rid in enumerate(regimental_slots):
        problem = regimental_problem(slots, column, rid) if rid else None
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
                      regimental: list[str] = ()) -> dict[str, dict[str, float]]:
    """Modificateurs de terrain de la division : moyenne des bataillons de
    ligne, plus la somme des compagnies (appliqués au combat par ``engine.modifiers``)."""
    line = [BATTALIONS[b] for b in battalions if b in BATTALIONS]
    companies = [BATTALIONS[s] for s in [*supports, *regimental] if s in BATTALIONS]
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
              regimental: list[str] = ()) -> tuple[DivisionStats, float]:
    """Calcule les stats finales d'une division composée.

    ``equipment`` : génération d'équipement (voir ``data/equipment.json``).
    Renvoie ``(stats, recon)``. Lève ``ValueError`` si la composition ou la
    génération est invalide.
    """
    if equipment not in EQUIPMENT_GENERATIONS:
        raise ValueError(f"Génération d'équipement inconnue : {equipment}")
    problems = validate(battalions, supports, regimental)
    if problems:
        raise ValueError(" ; ".join(problems))

    all_units = effective_units(battalions, supports, equipment, regimental)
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

    stats.width = float(sum(u.width for u in line))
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
