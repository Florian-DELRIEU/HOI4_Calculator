"""Modèle de division : statistiques de template + état en bataille."""
from __future__ import annotations

import itertools
import math
from dataclasses import dataclass, field, asdict

from engine.gamedata import EXPERIENCE

# Niveaux d'expérience (CDC §8.5) — chargés depuis data/experience.json.
EXPERIENCE_BONUS = {k: float(v["bonus"]) for k, v in EXPERIENCE.items()}
EXPERIENCE_LABELS = {k: v["nom"] for k, v in EXPERIENCE.items()}
# niveau par défaut d'un template : celui sans bonus ni malus
DEFAULT_EXPERIENCE = next((k for k, v in EXPERIENCE.items() if float(v["bonus"]) == 0.0),
                          next(iter(EXPERIENCE)))

# statistique de division -> modificateur général des doctrines
_GENERAL_FACTORS = {"hp": "army_strength_factor", "organisation": "army_org_factor",
                    "width": "combat_width_factor", "initiative": "initiative_factor"}

_id_counter = itertools.count(1)


@dataclass
class DivisionStats:
    """Statistiques finales d'une division (mode manuel ou agrégées)."""

    hp: float = 0.0
    organisation: float = 0.0
    soft_attack: float = 0.0
    hard_attack: float = 0.0
    defense: float = 0.0
    breakthrough: float = 0.0
    armor: float = 0.0
    piercing: float = 0.0
    hardness: float = 0.0          # 0..1
    width: float = 0.0
    initiative: float = 0.0        # 0..1 (apport transmissions)
    air_attack: float = 0.0
    speed: float = 4.0

    def copy(self) -> "DivisionStats":
        return DivisionStats(**asdict(self))


@dataclass
class DivisionTemplate:
    """Template nommé, persistable, éventuellement composé de bataillons."""

    name: str
    stats: DivisionStats = field(default_factory=DivisionStats)
    experience: str = field(default_factory=lambda: DEFAULT_EXPERIENCE)
    recon: float = 0.0
    # Composition optionnelle : liste de noms de bataillons (jusqu'à 25)
    # et de compagnies de soutien (jusqu'à 5). Vide = mode manuel pur.
    battalions: list[str] = field(default_factory=list)
    support_companies: list[str] = field(default_factory=list)
    # Emplacements de la grille 5×5 du concepteur (25 entrées, None = vide,
    # indice = colonne*5 + rangée). Vide = pas de disposition mémorisée :
    # on suppose alors ``battalions`` rangé colonne par colonne.
    grid: list[str | None] = field(default_factory=list)
    # Année du matériel utilisée pour calculer les stats depuis la composition
    # (« 2005 ») ; « basic » = première année de data/equipment.json.
    equipment: str = "basic"
    # Soutiens régimentaires, un emplacement par colonne de la grille
    # (None = vide). Liste vide = aucun.
    regimental: list[str | None] = field(default_factory=list)
    # Pays dont on affiche les noms de matériel (« AMX-56 Leclerc ») ; vide =
    # noms génériques. Sans effet sur les stats.
    country: str = ""
    folder: str = ""  # sous-dossier de rangement dans saves/divisions
    favorite: bool = False  # division favorite (étoile, listée en tête)

    def spawn(self) -> "Division":
        return Division(self)

    @property
    def composed(self) -> bool:
        """La division a une composition (sinon : stats saisies à la main)."""
        return bool(self.battalions or self.support_companies or any(self.regimental))

    @property
    def regiments(self) -> list[str]:
        return [r for r in self.regimental if r]

    def terrain_modifiers(self, effects=None) -> dict[str, dict[str, float]]:
        """Ajustements de terrain des unités de la composition."""
        if not self.composed:
            return {}
        from engine.composition import terrain_modifiers
        return terrain_modifiers(self.battalions, self.support_companies, self.regiments,
                                 effects)

    def units(self, effects=None, equipment: str = "") -> list:
        """Unités de la composition, équipement et doctrine compris."""
        if not self.composed:
            return []
        from engine.composition import effective_units
        return effective_units(self.battalions, self.support_companies,
                               equipment or self.equipment, self.regiments, effects)

    def artillery_ratio(self) -> float:
        """Part de bataillons d'artillerie dans la composition (déclencheur
        des tactiques Assault / Street by Street Barrage)."""
        if not self.battalions:
            return 0.0
        try:
            from engine.composition import is_artillery
        except ImportError:
            return 0.0
        count = sum(1 for b in self.battalions if is_artillery(b))
        return count / len(self.battalions)


class Division:
    """Instance d'une division engagée dans une bataille."""

    def __init__(self, template: DivisionTemplate, custom_name: str = ""):
        self.template = template
        self.name = custom_name or template.name
        self.stats = template.stats.copy()
        self.experience = template.experience
        self.recon = template.recon
        self.terrain = template.terrain_modifiers()
        self.id = f"div{next(_id_counter)}"
        self.dig_in = 0.0              # retranchement ajouté par les unités
        self.equipment = template.equipment    # année du matériel en service
        self._units: list = template.units()
        self._bonus: dict[str, float] = {}     # stats ajoutées par la doctrine, le carburant
        self._bonus_key: object = None
        self._read_units()
        # État courant
        self.current_hp = self.stats.hp
        self.current_org = self.stats.organisation
        self.defense_pool = 0          # défenses restantes ce tour (§8.4)
        self.in_frontline = False
        self.paradropped_rounds_left = 0   # pénalité de parachutage (PARADROP_PENALTY / _HOURS)
        self.multiple_combats = False      # engagée dans un autre combat en même temps
        self.target_list: list["Division"] = []
        self.primary_target: "Division | None" = None

    # ---------------------------------------------------------- composition

    def _read_units(self) -> None:
        self.dig_in = sum(u.entrenchment for u in self._units)

    def share(self, attribute: str, value: str) -> float:
        """Part des bataillons de ligne dont l'attribut (type, catégorie,
        identifiant du jeu) vaut ``value`` ; 0 sans composition."""
        line = [u for u in self._units if u.line]
        if not line:
            return 0.0
        hits = sum(1 for u in line if getattr(u, attribute) == value
                   or (attribute != "jeu" and value in getattr(u, attribute)))
        return hits / len(line)

    def has_unit(self, *names: str) -> bool:
        return any(u.jeu in names for u in self._units)

    def refresh(self, effects, fuel: float = 1.0, keep_state: bool = False,
                equipment: str = "") -> None:
        """Applique la doctrine du pays, l'état du carburant et l'année du
        matériel du camp (``equipment``, vide = celle de la division).

        L'écart avec les stats sans bonus s'ajoute à celles de la division :
        une valeur modifiée à la main reste donc prise en compte. PV et
        organisation gardent leur proportion, sauf ``keep_state``.
        """
        template = self.template
        general = {name: 1 + effects.mod(mod) for name, mod in _GENERAL_FACTORS.items()}
        key = (tuple(general.values()), repr(effects.units), repr(effects.support), repr(effects.equipment),
               round(fuel, 4), equipment)
        if key == self._bonus_key or not template.composed:
            return
        from engine.composition import aggregate, validate
        if validate(template.battalions, template.support_companies, template.regiments):
            return
        parts = template.battalions, template.support_companies
        self.equipment = equipment or template.equipment
        base, base_recon = aggregate(*parts, template.equipment, template.regiments)
        full, recon = aggregate(*parts, self.equipment, template.regiments, effects, fuel)
        for name, factor in general.items():
            setattr(full, name, getattr(full, name) * factor)
        bonus = {k: v - getattr(base, k) for k, v in asdict(full).items()}
        bonus["recon"] = recon - base_recon
        ratios = self.strength_ratio, self.org_ratio
        for name, value in bonus.items():
            target = self if name == "recon" else self.stats
            setattr(target, name, max(
                round(getattr(target, name) + value - self._bonus.get(name, 0.0), 4), 0.0))
        if not keep_state:
            self.current_hp = round(self.stats.hp * ratios[0], 3)
            self.current_org = round(self.stats.organisation * ratios[1], 3)
        self._bonus, self._bonus_key = bonus, key
        self._units = template.units(effects, self.equipment)
        self._read_units()
        self.terrain = template.terrain_modifiers(effects)

    # ------------------------------------------------------------------ état

    @property
    def strength_ratio(self) -> float:
        return self.current_hp / self.stats.hp if self.stats.hp > 0 else 0.0

    @property
    def strength_step(self) -> float:
        """Force arrondie au palier de 10 % inférieur (§8.4.6).

        Une division entre 90 et 100 % de ses PV inflige ×0,9 ; on plancher
        à 0,1 pour qu'une division encore vivante inflige toujours quelque
        chose.
        """
        if self.stats.hp <= 0:
            return 0.0
        step = math.floor(self.strength_ratio * 10) / 10
        return max(min(step, 1.0), 0.1)

    @property
    def org_ratio(self) -> float:
        if self.stats.organisation <= 0:
            return 0.0
        return self.current_org / self.stats.organisation

    @property
    def is_broken(self) -> bool:
        """Plus d'organisation : la division se replie."""
        return self.current_org <= 0

    @property
    def is_destroyed(self) -> bool:
        return self.current_hp <= 0

    @property
    def can_fight(self) -> bool:
        return not self.is_broken and not self.is_destroyed

    @property
    def experience_bonus(self) -> float:
        return EXPERIENCE_BONUS.get(self.experience, 0.0)

    # ------------------------------------------------------------- combat

    def take_damage(self, hp_damage: float, org_damage: float) -> None:
        self.current_hp = max(round(self.current_hp - hp_damage, 3), 0.0)
        self.current_org = max(round(self.current_org - org_damage, 3), 0.0)

    def __repr__(self):
        return f"<Division {self.name} PV={self.current_hp:.1f} ORG={self.current_org:.1f}>"
