"""Effets des doctrines et des traits : lecture et cumul.

Les données viennent de ``data/doctrines.json`` et
``data/commander_traits.json`` (``tools/import_doctrines.py``). Les
modificateurs gardent leur nom de jeu ; plusieurs sources s'additionnent.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field

from engine.paths import data_dir

_DOCTRINES = json.loads((data_dir() / "doctrines.json").read_text(encoding="utf-8"))
GRAND_DOCTRINES: dict = _DOCTRINES["grandes"]
SUBDOCTRINES: dict = _DOCTRINES["sous_doctrines"]
TRACK_NAMES: dict = _DOCTRINES["branches"]
LABELS: dict = _DOCTRINES["libelles"]        # noms français des modificateurs et unités
TRAITS: dict = json.loads(
    (data_dir() / "commander_traits.json").read_text(encoding="utf-8"))["traits"]

LAND, EQUIPMENT, AIR = "land", "equipment", "air"
NAVAL, SPECIAL = "naval", "special_forces"
CORPS, MARSHAL, NAVY = "corps_commander", "field_marshal", "navy"
_TRAIT_KINDS = {CORPS: {"land", "all", CORPS}, MARSHAL: {"land", "all", CORPS, MARSHAL},
                NAVY: {"all", NAVY}}

SKILL_NAMES = {"attack": "Attaque", "defense": "Défense", "logistics": "Logistique",
               "planning": "Planification", "maneuvering": "Manœuvre",
               "coordination": "Coordination"}


def merge(target: dict, source: dict, factor: float = 1.0) -> None:
    """Ajoute ``source`` × ``factor`` à ``target``, blocs de terrain compris."""
    for key, value in source.items():
        if isinstance(value, dict):
            merge(target.setdefault(key, {}), value, factor)
        elif isinstance(value, (int, float)):
            target[key] = target.get(key, 0) + value * factor


@dataclass
class Effects:
    mods: dict = field(default_factory=dict)        # modificateur -> valeur
    units: dict = field(default_factory=dict)       # unité ou catégorie -> statistiques
    support: list = field(default_factory=list)     # bonus donnés par une compagnie
    equipment: dict = field(default_factory=dict)   # modèle d'équipement -> statistiques
    tactics: list = field(default_factory=list)     # tactiques débloquées

    def add(self, block: dict) -> "Effects":
        """Ajoute un bloc d'effets de ``doctrines.json``."""
        merge(self.mods, block.get("mods", {}))
        merge(self.units, block.get("unites", {}))
        merge(self.equipment, block.get("equipement", {}))
        self.support += block.get("soutien", [])
        self.tactics += [t for t in block.get("tactiques", []) if t not in self.tactics]
        return self

    def include(self, other: "Effects") -> "Effects":
        return self.add({"mods": other.mods, "unites": other.units,
                         "equipement": other.equipment, "soutien": other.support,
                         "tactiques": other.tactics})

    def mod(self, *names: str) -> float:
        """Somme des modificateurs simples demandés."""
        return sum(v for n in names if isinstance(v := self.mods.get(n, 0), (int, float)))

    def terrain(self, name: str) -> dict:
        """Bonus de terrain (``attack``, ``defence``, ``movement``)."""
        value = self.mods.get(name)
        return value if isinstance(value, dict) else {}

    def unit_stats(self, keys) -> dict:
        """Bonus cumulés d'une unité désignée par ses noms et catégories."""
        total: dict = {}
        for key in dict.fromkeys(keys):
            merge(total, self.units.get(key, {}))
        return total

    def equipment_stats(self, keys) -> dict:
        total: dict = {}
        for key in dict.fromkeys(keys):
            merge(total, self.equipment.get(key, {}))
        return total


def slots(grand: str) -> list[tuple[str, str]]:
    """[(emplacement, branche)] d'une grande doctrine."""
    found, seen = [], {}
    for track in GRAND_DOCTRINES.get(grand, {}).get("branches", ()):
        seen[track] = seen.get(track, 0) + 1
        found.append((track if seen[track] == 1 else f"{track}#{seen[track]}", track))
    return found


@dataclass
class DoctrineChoice:
    """Grande doctrine et sous-doctrines d'un pays, avec leur avancement.

    ``tracks`` : emplacement -> (sous-doctrine, nombre de récompenses
    obtenues). Une doctrine de Millennium Dawn peut avoir plusieurs fois la même
    branche : le deuxième emplacement s'appelle « branche#2 » (``slots``).
    """
    grand: str = ""
    tracks: dict[str, tuple[str, int]] = field(default_factory=dict)

    def effects(self) -> Effects:
        total = Effects()
        data = GRAND_DOCTRINES.get(self.grand)
        if data is None:
            return total
        total.add(data["effets"])
        for index, (track, _) in enumerate(slots(self.grand)):
            sub, level = self.tracks.get(track, ("", 0))
            chosen = SUBDOCTRINES.get(sub)
            if chosen is None:
                continue
            rewards = chosen["recompenses"]
            total.add(chosen["effets"])
            for reward in rewards[:level]:
                total.add(reward["effets"])
            # l'étape d'une branche s'obtient quand la branche est terminée
            if level >= len(rewards) and index < len(data["etapes"]):
                total.add(data["etapes"][index])
        return total

    def to_dict(self) -> dict:
        return {"grande": self.grand, "branches": {t: list(v) for t, v in self.tracks.items()}}

    @classmethod
    def from_dict(cls, data: dict | None) -> "DoctrineChoice":
        data = data or {}
        return cls(data.get("grande", ""),
                   {t: (v[0], int(v[1])) for t, v in data.get("branches", {}).items()})


def doctrine_tactics(did: str) -> list[str]:
    """Tactiques qu'une doctrine peut débloquer, toutes récompenses comprises."""
    data = GRAND_DOCTRINES.get(did) or SUBDOCTRINES.get(did)
    if data is None:
        return []
    blocks = [data["effets"], *data.get("etapes", []),
              *(r["effets"] for r in data.get("recompenses", []))]
    return [t for b in blocks for t in b.get("tactiques", [])]


def grand_doctrines(folder: str) -> dict[str, dict]:
    return {k: v for k, v in GRAND_DOCTRINES.items() if v["dossier"] == folder}


def subdoctrines(track: str) -> dict[str, dict]:
    return {k: v for k, v in SUBDOCTRINES.items() if track in v["branches"]}


def available_traits(command: str) -> dict[str, dict]:
    """Traits qu'un commandant peut avoir : corps, maréchal ou amiral."""
    return {k: v for k, v in TRAITS.items() if set(v["pour"]) & _TRAIT_KINDS[command]}


def trait_effects(traits, command: str) -> Effects:
    """Effets des traits d'un commandant dans son poste actuel."""
    total = Effects()
    for name in traits:
        trait = TRAITS.get(name)
        if trait is None:
            continue
        merge(total.mods, trait.get("commun", {}))
        if command == CORPS:
            merge(total.mods, trait.get("corps", {}))
        elif command == MARSHAL:
            merge(total.mods, trait.get("marechal", {}))
        merge(total.units, trait.get("unites", {}))
    return total


def trait_skills(traits, skill: str) -> int:
    return sum(TRAITS.get(t, {}).get("competences", {}).get(skill, 0) for t in traits)
