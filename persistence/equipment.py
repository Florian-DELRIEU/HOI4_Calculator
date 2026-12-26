"""Persistance des équipements terrestres du joueur (saves/equipements.json)."""
from __future__ import annotations

import json
import re

from engine import composition, custom_equipment


class EquipmentStore:
    """Toute modification recharge les bataillons calculés qui en dépendent."""

    def list_equipment(self) -> list[dict]:
        return sorted(custom_equipment.load().values(), key=lambda e: e["nom"].lower())

    def new_id(self, name: str) -> str:
        """Identifiant libre tiré du nom ; il ne change plus ensuite."""
        base = custom_equipment.PREFIX + (
            re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "equipement")
        used, candidate, index = custom_equipment.load(), base, 2
        while candidate in used:
            candidate, index = f"{base}_{index}", index + 1
        return candidate

    def users(self, equipment_id: str) -> list[str]:
        """Noms des bataillons qui utilisent cet équipement."""
        return sorted(b.nom for b in composition.load_custom().values()
                      if b.computed and equipment_id in b.need)

    def _write(self, entries: list[dict]) -> None:
        custom_equipment.PATH.parent.mkdir(parents=True, exist_ok=True)
        custom_equipment.PATH.write_text(json.dumps(entries, ensure_ascii=False, indent=1),
                                         encoding="utf-8")
        composition.reload()

    def save(self, equipment: dict) -> None:
        others = [e for e in self.list_equipment() if e["id"] != equipment["id"]]
        self._write([*others, custom_equipment.clean(equipment)])

    def delete(self, equipment_id: str) -> bool:
        """Refuse tant qu'un bataillon utilise l'équipement."""
        if self.users(equipment_id):
            return False
        self._write([e for e in self.list_equipment() if e["id"] != equipment_id])
        return True
