"""Concepteurs d'avions et de navires.

Une conception = une cellule (avion) ou coque (navire), des
modules dans ses emplacements et, pour certains matériels, des niveaux
d'amélioration. Données : ``data/designer.json`` (``tools/import_designer.py``).

Calcul des statistiques, d'après le comportement du concepteur du jeu :

* les ajouts des modules (``add_stats``) s'additionnent à la base ;
* ``add_average_stats`` ajoute la **moyenne** des modules concernés (perforation
  des canons de navire) ;
* les pourcentages (``multiply_stats``) s'additionnent entre eux, puis
  multiplient le total.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache

from engine.defines import AIR
from engine.gamedata import _load

DOMAINS: dict[str, dict] = _load("designer.json")
AVIONS, NAVIRES = "avions", "navires"

THRUST_WEIGHT_AGILITY_FACTOR = AIR["THRUST_WEIGHT_AGILITY_FACTOR"]
# « seul l'armement naval qui fait le plus de dégâts compte »
NAVAL_MISSIONS = ("naval_bomber", "port_strike")
MAIN_WEAPON_SLOT = "fixed_main_weapon_slot"

ROLE_NAMES = {
    "fighter": "Chasseur", "interceptor": "Supériorité aérienne", "cas": "Appui au sol",
    "naval_bomber": "Patrouille maritime", "suicide": "Drone",
    "tactical_bomber": "Multirôle", "strategic_bomber": "Bombardier stratégique",
    "scout_plane": "Reconnaissance / AWACS",
}


@dataclass
class Design:
    domain: str
    frame: str
    name: str = ""
    modules: dict[str, str] = field(default_factory=dict)      # emplacement -> module
    upgrades: dict[str, int] = field(default_factory=dict)     # amélioration -> niveau

    def __post_init__(self):
        self.name = self.name or self.frame_data["nom"]

    # --- données -------------------------------------------------------
    @property
    def data(self) -> dict:
        return DOMAINS[self.domain]

    @property
    def frame_data(self) -> dict:
        return self.data["cellules"][self.frame]

    def module(self, slot: str) -> dict | None:
        return self.data["modules"].get(self.modules.get(slot, ""))

    def fitted(self) -> list[tuple[str, str, dict]]:
        """(emplacement, identifiant, données) des modules montés."""
        return [(slot, self.modules[slot], self.module(slot))
                for slot in self.frame_data["slots"] if self.module(slot)]

    # --- choix permis --------------------------------------------------
    def allowed_categories(self, slot: str) -> list[str]:
        categories = list(self.frame_data["slots"][slot]["categories"])
        for _, _, module in self.fitted():
            categories += module.get("ouvre", {}).get(slot, [])
        return categories

    def allowed_modules(self, slot: str) -> list[str]:
        categories = self.allowed_categories(slot)
        return [m for m, d in self.data["modules"].items() if d["categorie"] in categories]

    # --- nature du matériel --------------------------------------------
    @property
    def kind(self) -> str:
        """Rôle d'un avion, classe d'un navire."""
        archetype = self.frame_data["archetype"]
        if self.domain == AVIONS:
            types = self.data["types"][archetype]
            main = self.module(MAIN_WEAPON_SLOT) or {}
            return next((t for t in main.get("add_equipment_type", [])
                         if t in types["permis"]), types["base"])
        # une conduite de tir ou un module de navire capital change de classe
        capital = any("capital_ship" in m.get("add_equipment_type", [])
                      for _, _, m in self.fitted())
        return {("destroyer", False): "screen_destroyer",
                ("frigate", True): "heavy_frigate"}.get((archetype, capital), archetype)

    @property
    def carrier(self) -> bool:
        return self.frame_data["archetype"].startswith("cv_")

    def _role(self) -> tuple[str, dict]:
        """(famille d'équipement, données) du rôle donné par l'arme principale."""
        archetype = self.frame_data["archetype"]
        return next(((name, role) for name, role in self.data["roles"].items()
                     if role["archetype"] == archetype and self.kind in role["type"]),
                    (archetype, {}))

    def missions(self) -> list[str]:
        """Missions qu'un avion peut remplir grâce à ses modules."""
        return sorted({m for _, _, module in self.fitted() for m in module.get("permet", [])})

    # --- validité ------------------------------------------------------
    def problems(self) -> list[str]:
        """Raisons pour lesquelles le jeu refuserait cette conception."""
        found = []
        names = self.data["modules"]
        for slot, info in self.frame_data["slots"].items():
            mid = self.modules.get(slot)
            if not mid:
                if info["requis"]:
                    found.append(f"Emplacement obligatoire vide : {slot_name(slot)}.")
                continue
            if mid not in self.allowed_modules(slot):
                found.append(f"{names.get(mid, {}).get('nom', mid)} : interdit dans "
                             f"« {slot_name(slot)} ».")
        fitted = self.fitted()
        categories = {m["categorie"] for _, _, m in fitted}
        for _, _, module in fitted:
            clash = categories & set(module.get("interdit", []))
            if clash:
                found.append(f"{module['nom']} : incompatible avec un autre module monté.")
        for limit in self.frame_data["limites"]:
            count = sum(1 for _, mid, m in fitted if any(
                (kind == "module" and value == mid) or
                (kind == "category" and value == m["categorie"])
                for kind, value in limit["cible"]))
            if count > limit["max"]:
                found.append("Trop d'exemplaires du même module "
                             f"({limit['cible'][0][1]} : {limit['max']} au plus).")
        if self.domain == AVIONS:
            # l'armement ne pèse que dans les missions où il sert : on prend la pire
            for mission in [None, *self.missions()]:
                stats = self.raw_stats(mission)
                if stats.get("thrust", 0) < stats.get("weight", 0):
                    found.append("Poussée inférieure au poids : moteur trop faible.")
                    break
        return found

    # --- statistiques --------------------------------------------------
    def _naval_category(self) -> str | None:
        """Catégorie d'armement naval retenue (celle qui frappe le plus fort)."""
        totals: dict[str, float] = {}
        for _, _, module in self.fitted():
            for block in module.get("missions", []):
                stats = {**block.get("add_stats", {}), **block.get("add_average_stats", {})}
                if (set(block["missions"]) & set(NAVAL_MISSIONS)
                        and "naval_strike_attack" in stats
                        and "naval_strike_targetting" in stats):
                    cat = module["categorie"]
                    totals[cat] = totals.get(cat, 0) + stats["naval_strike_attack"]
        return max(totals, key=totals.get) if totals else None

    def raw_stats(self, mission: str | None = None) -> dict[str, float]:
        """Statistiques avant pourcentages (base et ajouts)."""
        return self._collect(mission)[0]

    def _collect(self, mission):
        base = dict(self.frame_data["stats"])
        base.update(self._role()[1].get("fixe", {}))
        percent: dict[str, float] = {}
        averages: dict[str, list[float]] = {}
        naval = self._naval_category() if mission in NAVAL_MISSIONS else None

        def add(target, stats, factor=1.0):
            for key, value in stats.items():
                target[key] = target.get(key, 0) + value * factor

        def average(stats):
            for key, value in stats.items():
                averages.setdefault(key, []).append(value)

        for _, _, module in self.fitted():
            add(base, module.get("add_stats", {}))
            add(percent, module.get("multiply_stats", {}))
            average(module.get("add_average_stats", {}))
            for block in module.get("missions", []):
                if mission not in block["missions"]:
                    continue
                stats = block.get("add_stats", {})
                means = block.get("add_average_stats", {})
                if (naval and module["categorie"] != naval
                        and "naval_strike_attack" in stats
                        and "naval_strike_targetting" in {**stats, **means}):
                    stats = {k: v for k, v in stats.items() if not k.startswith("naval_strike")}
                    means = {}
                add(base, stats)
                average(means)
                add(percent, block.get("multiply_stats", {}))
        for key, values in averages.items():
            base[key] = base.get(key, 0) + sum(values) / len(values)
        for uid, level in self.upgrades.items():
            upgrade = self.data["ameliorations"].get(uid)
            if upgrade is None or uid not in self.frame_data["ameliorations"]:
                continue
            level = max(0, min(level, upgrade["max"]))
            add(base, upgrade.get("add_stats", {}), level)
            stats = dict(upgrade["stats"])
            if "carrier_size" in stats:   # une unité de capacité par niveau
                add(base, {"carrier_size": stats.pop("carrier_size")}, level)
            add(percent, stats, level)
        if self.domain == AVIONS:
            surplus = base.get("thrust", 0) - base.get("weight", 0)
            if surplus > 0:
                base["air_agility"] = (base.get("air_agility", 0)
                                       + THRUST_WEIGHT_AGILITY_FACTOR * surplus)
        return base, percent

    def stats(self, mission: str | None = None) -> dict[str, float]:
        base, percent = self._collect(mission)
        return {k: v * max(1.0 + percent.get(k, 0.0), 0.0) for k, v in base.items()}

    def critical_parts(self) -> dict[str, int]:
        """Avaries ajoutées par les modules -> nombre de modules concernés."""
        parts: dict[str, int] = {}
        for _, _, module in self.fitted():
            for part in module.get("avaries", []):
                parts[part] = parts.get(part, 0) + 1
        return parts

    def equipment_archetype(self) -> str:
        """Famille d'équipement, selon le rôle : elle fixe l'escadrille."""
        return self._role()[0]

    # --- sérialisation -------------------------------------------------
    def to_dict(self) -> dict:
        return {"domaine": self.domain, "nom": self.name, "cellule": self.frame,
                "modules": {s: m for s, m in self.modules.items() if m},
                "ameliorations": self.upgrades}

    @classmethod
    def from_dict(cls, data: dict) -> "Design":
        return cls(data["domaine"], data["cellule"], data.get("nom", ""),
                   dict(data.get("modules", {})), dict(data.get("ameliorations", {})))


def default_design(domain: str, frame: str) -> Design:
    """Conception de départ : modules par défaut du jeu."""
    data = DOMAINS[domain]["cellules"][frame]
    return Design(domain, frame, modules=dict(data.get("defaut", {})))


@lru_cache(maxsize=None)
def _models() -> tuple[dict, ...]:
    return tuple(_load("models.json")["modeles"])


def ready_models(domain: str) -> dict[str, Design]:
    """Modèles prêts à l'emploi : navires et avions réels que le mod crée au
    départ de 2000, et navires types de l'IA (ceux-ci sans pays)."""
    found = {}
    for data in _models():
        if data["domaine"] == domain:
            label = f"{data['nom']} [{data['pays']}]" if data["pays"] else data["nom"]
            found[label] = Design(domain, data["cellule"], data["nom"], dict(data["modules"]),
                                  dict(data.get("ameliorations", {})))
    return found


_SLOT_WORDS = {
    "fixed_main_weapon_slot": "Arme principale", "fixed_gun_slot": "Canon",
    "engine_type_slot": "Moteur", "avionics_type_slot": "Avionique",
    "wingform_type_slot": "Voilure",
    "fixed_ship_battery_slot": "Batterie", "fixed_ship_engine_slot": "Propulsion",
    "fixed_ship_radar_slot": "Radar / sonar", "fixed_ship_flight_deck": "Pont d'envol",
    "fixed_ship_missile_ammo_slot": "Missiles", "fixed_ship_auxillary_slot": "Équipement",
    "fixed_ship_fire_control_system_slot": "Conduite de tir",
}
_SLOT_PREFIXES = (
    ("fixed_auxiliary_weapon_slot_", "Arme auxiliaire "),
    ("special_slot_type_", "Module spécial "),
    ("fixed_ship_battery_slot_", "Batterie "), ("fixed_ship_auxillary_slot_", "Équipement "),
)


def slot_name(slot: str) -> str:
    if slot in _SLOT_WORDS:
        return _SLOT_WORDS[slot]
    for prefix, label in _SLOT_PREFIXES:
        if slot.startswith(prefix):
            return label + slot[len(prefix):]
    for prefix, label in (("front_", "Avant"), ("mid_", "Milieu"), ("rear_", "Arrière")):
        if slot.startswith(prefix):
            return f"{label} {slot.split('_')[1]}"
    return slot
