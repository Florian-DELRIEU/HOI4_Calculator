"""Concepteurs d'avions, de navires et de chars.

Une conception = une cellule (avion), coque (navire) ou châssis (char), des
modules dans ses emplacements et, pour certains matériels, des niveaux
d'amélioration. Données : ``data/designer.json`` (``tools/import_game.py``).

Calcul des statistiques, d'après le comportement du concepteur du jeu :

* les ajouts des modules (``add_stats``) s'additionnent à la base ;
* ``add_average_stats`` ajoute la **moyenne** des modules concernés (perforation
  des canons de navire) ;
* les pourcentages (``multiply_stats``) s'additionnent entre eux, puis
  multiplient le total.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from engine.gamedata import _load

DOMAINS: dict[str, dict] = _load("designer.json")
AVIONS, NAVIRES, CHARS = "avions", "navires", "chars"

THRUST_WEIGHT_AGILITY_FACTOR = 0.5   # agilité par point de poussée au-dessus du poids
# « seul l'armement naval qui fait le plus de dégâts compte »
NAVAL_MISSIONS = ("naval_bomber", "port_strike")
MAIN_WEAPON_SLOT = "fixed_main_weapon_slot"

ROLE_NAMES = {
    "fighter": "Chasseur", "interceptor": "Intercepteur", "heavy_fighter": "Chasseur lourd",
    "cas": "Appui au sol", "naval_bomber": "Bombardier naval", "suicide": "Avion-suicide",
    "tactical_bomber": "Bombardier tactique", "strategic_bomber": "Bombardier stratégique",
    "scout_plane": "Reconnaissance", "maritime_patrol_plane": "Patrouille maritime",
    "armor": "Char", "anti_air": "Antiaérien", "artillery": "Artillerie automotrice",
    "anti_tank": "Chasseur de chars", "amphibious": "Amphibie", "flame": "Lance-flammes",
}
SHIP_CLASS_NAMES = {
    "destroyer": "Destroyer", "light_cruiser": "Croiseur léger",
    "heavy_cruiser": "Croiseur lourd", "battle_cruiser": "Croiseur de bataille",
    "battleship": "Cuirassé", "carrier": "Porte-avions", "submarine": "Sous-marin",
}


@dataclass
class Design:
    domain: str
    frame: str
    name: str = ""
    modules: dict[str, str] = field(default_factory=dict)      # emplacement -> module
    role: str = ""                                             # chars : rôle choisi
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

    def roles(self) -> list[str]:
        """Rôles qu'un char de ce châssis peut prendre."""
        if self.domain != CHARS:
            return []
        archetype = self.frame_data["archetype"]
        return ["armor"] + [r["type"][-1] for r in self.data["roles"].values()
                            if r["archetype"] == archetype]

    # --- nature du matériel --------------------------------------------
    @property
    def kind(self) -> str:
        """Rôle d'un avion ou d'un char, classe d'un navire."""
        if self.domain == CHARS:
            return self.role or "armor"
        archetype = self.frame_data["archetype"]
        if self.domain == AVIONS:
            types = self.data["types"][archetype]
            main = self.module(MAIN_WEAPON_SLOT) or {}
            return next((t for t in main.get("add_equipment_type", [])
                         if t in types["permis"]), types["base"])
        if archetype == "ship_hull_cruiser":
            capital = any("capital_ship" in m.get("add_equipment_type", [])
                          for _, _, m in self.fitted())
            return "heavy_cruiser" if capital else "light_cruiser"
        if archetype == "ship_hull_heavy":
            armor = self.modules.get("fixed_ship_armor_slot", "")
            return "battle_cruiser" if armor.startswith("ship_armor_bc") else "battleship"
        return {"ship_hull_light": "destroyer", "ship_hull_carrier": "carrier",
                "ship_hull_submarine": "submarine"}[archetype]

    @property
    def carrier(self) -> bool:
        return self.frame_data["archetype"].startswith("cv_")

    def _role_data(self) -> dict:
        archetype = self.frame_data["archetype"]
        for role in self.data["roles"].values():
            if role["archetype"] == archetype and role["type"][-1] == self.kind:
                return role["fixe"]
        return {}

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
        if self.domain == CHARS:
            found += self._role_problems(fitted)
        return found

    def _role_problems(self, fitted) -> list[str]:
        role, found = self.kind, []
        if role == "armor":
            found += [f"{m['nom']} : impose un rôle particulier." for _, _, m in fitted
                      if m.get("role_requis")]
        elif not any(role in m.get("allow_equipment_type", []) for _, _, m in fitted):
            found.append(f"Aucun module ne permet le rôle « {ROLE_NAMES.get(role, role)} ».")
        for _, _, module in fitted:
            if role in module.get("forbid_equipment_type", []):
                found.append(f"{module['nom']} : interdit le rôle « {ROLE_NAMES[role]} ».")
            forbidden = module.get("interdit_role", {})
            for _, _, other in fitted:
                if forbidden.get(other["categorie"]) == role:
                    found.append(f"{other['nom']} : demande un rôle particulier avec "
                                 f"{module['nom']}.")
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
        base.update(self._role_data())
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
        """Équipement que ce char fournit aux bataillons, selon son rôle."""
        archetype = self.frame_data["archetype"]
        return next((name for name, role in self.data["roles"].items()
                     if role["archetype"] == archetype and role["type"][-1] == self.kind),
                    archetype)

    # --- sérialisation -------------------------------------------------
    def to_dict(self) -> dict:
        return {"domaine": self.domain, "nom": self.name, "cellule": self.frame,
                "modules": {s: m for s, m in self.modules.items() if m},
                "role": self.role, "ameliorations": self.upgrades}

    @classmethod
    def from_dict(cls, data: dict) -> "Design":
        return cls(data["domaine"], data["cellule"], data.get("nom", ""),
                   dict(data.get("modules", {})), data.get("role", ""),
                   dict(data.get("ameliorations", {})))


def default_design(domain: str, frame: str) -> Design:
    """Conception de départ : modules par défaut du jeu."""
    data = DOMAINS[domain]["cellules"][frame]
    return Design(domain, frame, modules=dict(data.get("defaut", {})))


def generic_ships() -> dict[str, Design]:
    """Navires génériques du jeu : prêts à l'emploi, sans passer par le concepteur."""
    return {f: default_design(NAVIRES, f) for f, d in DOMAINS[NAVIRES]["cellules"].items()
            if d.get("generique")}


_SLOT_WORDS = {
    "fixed_main_weapon_slot": "Arme principale", "engine_type_slot": "Moteur",
    "fixed_ship_battery_slot": "Batterie principale", "fixed_ship_anti_air_slot": "DCA",
    "fixed_ship_fire_control_system_slot": "Conduite de tir", "fixed_ship_radar_slot": "Radar / sonar",
    "fixed_ship_torpedo_slot": "Torpilles", "fixed_ship_engine_slot": "Moteur",
    "fixed_ship_armor_slot": "Blindage", "fixed_ship_secondaries_slot": "Batterie secondaire",
    "turret_type_slot": "Tourelle", "main_armament_slot": "Armement principal",
    "suspension_type_slot": "Suspension", "armor_type_slot": "Blindage",
    "lc_main_armament_slot": "Armement principal", "lc_secondary_armament_slot": "Armement secondaire",
}
_SLOT_PREFIXES = (
    ("fixed_auxiliary_weapon_slot_", "Arme auxiliaire "), ("special_type_slot_", "Module spécial "),
    ("fixed_ship_deck_slot_", "Pont d'envol "), ("lc_additional_armament_slot_", "Armement additionnel "),
    ("lc_special_features_slot_", "Équipement spécial "),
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
