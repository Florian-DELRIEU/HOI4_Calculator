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

Un bataillon personnalisé a des stats saisies à la main ou, avec ``computed``,
calculées comme en jeu depuis les équipements choisis : ceux du jeu (qui
suivent la génération, ou un modèle précis) et ceux du joueur.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, fields, replace

from engine import custom_equipment
from engine.designer import CHARS, Design
from engine.division import DivisionStats
from engine.effects import Effects, merge
from engine.equipment import choose, compute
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
               "initiative": "initiative", "supply_consumption": "supply_use",
               "max_organisation": "org", "entrenchment": "entrenchment",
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
                  "equipment_capture_factor": "capture", "reliability": "reliability"}
_DESIGN_STATS = {"soft_attack": "soft", "hard_attack": "hard", "air_attack": "air",
                 "defense": "defense", "breakthrough": "breakthrough", "armor_value": "armor",
                 "ap_attack": "piercing", "hardness": "hardness", "maximum_speed": "speed",
                 "build_cost_ic": "ic", "fuel_consumption": "fuel",
                 "reliability": "reliability", "entrenchment": "entrenchment",
                 "recon": "recon"}
MIN_SUPPLY_USE = 0.05                    # MIN_SUPPLY_CONSUMPTION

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
EQUIPMENT_NAMES: dict[str, str] = json.loads(
    (DATA_DIR / "equipment_names.json").read_text(encoding="utf-8"))["noms"]
# Équipement requis -> modèles triés par année. Aux familles du jeu s'ajoutent
# chacun de leurs modèles, seul, et les équipements du joueur.
EQUIPMENT_TABLE: dict[str, list[dict]] = {}
CUSTOM_EQUIPMENT: dict[str, dict] = {}


def _reload_equipment() -> None:
    CUSTOM_EQUIPMENT.clear()
    CUSTOM_EQUIPMENT.update(custom_equipment.load())
    EQUIPMENT_TABLE.clear()
    EQUIPMENT_TABLE.update({v["id"]: [v] for variants in _GAME_EQUIPMENT.values()
                            for v in variants})
    EQUIPMENT_TABLE.update(_GAME_EQUIPMENT)
    EQUIPMENT_TABLE.update({i: [custom_equipment.variant(e)]
                            for i, e in CUSTOM_EQUIPMENT.items()})


def game_models() -> list[tuple[str, dict]]:
    """(libellé, modèle) de chaque équipement précis du jeu."""
    return sorted(((f"{equipment_name(v['id'])} ({v['year']})", v)
                   for variants in _GAME_EQUIPMENT.values() for v in variants
                   if not v.get("a_concevoir")), key=lambda choice: choice[0])


def equipment_choices() -> list[tuple[str, str]]:
    """(libellé, identifiant) des équipements qu'un bataillon peut recevoir."""
    own = sorted((f"★ {e['nom']}", i) for i, e in CUSTOM_EQUIPMENT.items())
    families = sorted((f"{equipment_name(a)} — modèle de l'année", a) for a in _GAME_EQUIPMENT)
    return own + families + [(label, v["id"]) for label, v in game_models()]


def computed_unit(unit: BattalionDef) -> BattalionDef:
    """Bataillon personnalisé avec les stats de ses équipements de base. Un
    équipement supprimé depuis est retiré."""
    need = {a: q for a, q in unit.need.items() if a in EQUIPMENT_TABLE}
    transport = unit.transport if unit.transport in need else ""
    year = EQUIPMENT_GENERATIONS[DEFAULT_EQUIPMENT]["year"]
    return replace(unit, need=need, transport=transport,
                   **compute(need, transport, unit.modifiers, EQUIPMENT_TABLE, year))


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


def equipment_name(equipment_id: str) -> str:
    """Nom français d'un équipement du jeu ; une conception garde le sien."""
    if equipment_id in CUSTOM_EQUIPMENT:
        return CUSTOM_EQUIPMENT[equipment_id]["nom"]
    return EQUIPMENT_NAMES.get(equipment_id, equipment_id)


def equipment_label(equipment: str) -> str:
    gen = EQUIPMENT_GENERATIONS.get(equipment)
    return gen["nom"] if gen else equipment


def normalize_equipment(equipment: str | None) -> str:
    """Identifiant valide (retombe sur l'équipement de base si inconnu)."""
    return equipment if equipment in EQUIPMENT_GENERATIONS else DEFAULT_EQUIPMENT


def tank_equipment(design: Design) -> dict:
    """Conception de char sous la forme d'une variante d'équipement."""
    stats = design.stats()
    return {"id": design.name, "year": 0,
            "stats": {new: stats[old] for old, new in _DESIGN_STATS.items() if old in stats}}


def resolve_designs(designs: dict[str, dict] | None) -> dict[str, dict]:
    """Conceptions choisies par le joueur : équipement requis -> variante."""
    return {arch: tank_equipment(Design.from_dict(data))
            for arch, data in (designs or {}).items() if data.get("domaine") == CHARS}


def to_design(units: list[str]) -> list[str]:
    """Équipements sans modèle générique : une conception est nécessaire."""
    needs = {arch for u in units if u in BATTALIONS for arch in BATTALIONS[u].need}
    return sorted(a for a in needs if EQUIPMENT_TABLE[a][0].get("a_concevoir"))


def tank_needs(units: list[str]) -> list[str]:
    """Équipements de la division qu'un char conçu par le joueur peut fournir."""
    needs = {arch for u in units if u in BATTALIONS for arch in BATTALIONS[u].need}
    return sorted(a for a in needs if a.endswith("_chassis") and a in _GAME_EQUIPMENT)


def with_equipment(unit: BattalionDef, equipment: str, designs: dict[str, dict] | None = None,
                   fuel: float = 1.0, bonus: dict | None = None) -> BattalionDef:
    """Stats d'une unité pour une génération d'équipement : pour chaque
    équipement requis, le char conçu par le joueur (``designs``, voir
    :func:`resolve_designs`) ou la variante la plus récente de cette année-là.
    ``bonus`` : pourcentages de doctrine, ajoutés à ceux de l'unité.
    Les bataillons personnalisés aux stats manuelles les gardent."""
    if (unit.custom and not unit.computed) or not unit.need:
        return replace(unit, **{k: getattr(unit, k) * (1 + v) for k, v in (bonus or {}).items()})
    if (equipment == DEFAULT_EQUIPMENT and not bonus and fuel >= 1
            and not set(unit.need) & set(designs or {})):
        return unit
    modifiers = dict(unit.modifiers)
    merge(modifiers, bonus or {})
    year = EQUIPMENT_GENERATIONS[equipment]["year"]
    fitted = [(designs or {})[a]["stats"] for a in unit.need if a in (designs or {})]
    extra = {k: getattr(unit, k) + sum(s.get(k, 0.0) for s in fitted)
             for k in ("entrenchment", "recon")}
    return replace(unit, **extra, **compute(unit.need, unit.transport, modifiers,
                                            EQUIPMENT_TABLE, year, designs, fuel))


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
    if "supply_consumption" in stats:
        changes["supply_use"] = max(unit.supply_use + stats["supply_consumption"],
                                    min(unit.supply_use, MIN_SUPPLY_USE))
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
                    regimental: list[str] = (), designs: dict[str, dict] | None = None,
                    effects: Effects | None = None, fuel: float = 1.0) -> list[BattalionDef]:
    """Unités de la division (lignes, puis soutiens) avec leur équipement, la
    doctrine du pays et les effets des compagnies. Les identifiants inconnus
    sont ignorés ; ``designs`` : conceptions de chars (équipement -> données)."""
    ids = [*battalions, *supports, *regimental]
    variants = resolve_designs(designs)
    units = []
    for unit in (BATTALIONS[u] for u in ids if u in BATTALIONS):
        stats = _doctrine_stats(unit, effects)
        bonus = {attr: stats[key] for key, attr in _DOCTRINE_PERCENT.items() if key in stats}
        units.append(_with_doctrine(
            with_equipment(unit, equipment, variants, fuel, bonus), stats))
    return _apply_company_effects(units, effects)


def equipment_used(units: list[BattalionDef], equipment: str,
                   designs: dict[str, dict] | None = None) -> dict[str, dict]:
    """Équipement nécessaire à la division : modèle -> quantité, coût, fiabilité."""
    year = EQUIPMENT_GENERATIONS[normalize_equipment(equipment)]["year"]
    variants, total = resolve_designs(designs), {}
    for unit in units:
        for arch, variant in choose(unit.need, EQUIPMENT_TABLE, year, variants).items():
            entry = total.setdefault(arch, {"nom": variant["id"], "quantite": 0.0,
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
                regimental: list[str] = (), designs: dict[str, dict] | None = None) -> DesignInfo:
    """Effectif, entraînement (le plus long), coût IC, ravitaillement et
    carburant. Les identifiants inconnus sont ignorés."""
    units = effective_units(battalions, supports,
                            normalize_equipment(equipment), regimental, designs)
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
              regimental: list[str] = (), designs: dict[str, dict] | None = None,
              effects: Effects | None = None, fuel: float = 1.0) -> tuple[DivisionStats, float]:
    """Calcule les stats finales d'une division composée.

    ``equipment`` : génération d'équipement (voir ``data/equipment.json``) ;
    ``designs`` : chars conçus par le joueur ; ``effects`` : doctrine du pays ;
    ``fuel`` : réserve de carburant (0 à 1).
    Renvoie ``(stats, recon)``. Lève ``ValueError`` si la composition ou la
    génération est invalide.
    """
    if equipment not in EQUIPMENT_GENERATIONS:
        raise ValueError(f"Génération d'équipement inconnue : {equipment}")
    problems = validate(battalions, supports, regimental)
    if problems:
        raise ValueError(" ; ".join(problems))

    all_units = effective_units(battalions, supports, equipment, regimental,
                                designs, effects, fuel)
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
