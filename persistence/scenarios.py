"""Scénarios aériens et navals (saves/aerien, saves/naval), un fichier par nom."""
from __future__ import annotations

import json
import re
from pathlib import Path

from engine.paths import saves_dir


class ScenarioStore:
    def __init__(self, folder: str, root: Path | None = None):
        self.root = (root or saves_dir()) / folder

    def _path(self, name: str) -> Path:
        return self.root / (re.sub(r'[<>:"/\\|?*]', "_", name).strip(". ") + ".json")

    def names(self) -> list[str]:
        return sorted(p.stem for p in self.root.glob("*.json")) if self.root.exists() else []

    def save(self, name: str, data: dict) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        self._path(name).write_text(json.dumps(data, ensure_ascii=False, indent=1),
                                    encoding="utf-8")

    def load(self, name: str) -> dict | None:
        try:
            return json.loads(self._path(name).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None

    def delete(self, name: str) -> None:
        self._path(name).unlink(missing_ok=True)
