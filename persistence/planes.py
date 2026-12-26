"""Persistance des avions aux stats écrites à la main (saves/avions.json)."""
from __future__ import annotations

import json
from pathlib import Path


class PlaneStore:
    def __init__(self, path: Path | str):
        self.path = Path(path)

    def list_planes(self) -> list[dict]:
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []
        return sorted((p for p in payload if isinstance(p, dict) and p.get("nom")),
                      key=lambda p: p["nom"].lower())

    def _write(self, planes: list[dict]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(planes, ensure_ascii=False, indent=1), encoding="utf-8")

    def save(self, plane: dict) -> None:
        self._write([*(p for p in self.list_planes() if p["nom"] != plane["nom"]), plane])

    def delete(self, name: str) -> None:
        self._write([p for p in self.list_planes() if p["nom"] != name])
