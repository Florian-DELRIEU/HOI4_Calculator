"""Constantes du jeu et du mod (``NDefines``), lues dans ``data/defines.json``.

Le fichier est écrit par ``tools/import_designer.py`` : defines du jeu, puis
celles de Millennium Dawn par-dessus. Un nom absent est une erreur : le moteur
ne remplace jamais une constante manquante par une valeur supposée.
"""
from __future__ import annotations

import json

from engine.paths import data_dir

_DEFINES: dict[str, dict] = json.loads(
    (data_dir() / "defines.json").read_text(encoding="utf-8"))
MILITARY: dict = _DEFINES["NMilitary"]
NAVY: dict = _DEFINES["NNavy"]
AIR: dict = _DEFINES["NAir"]
SKILLS: dict = _DEFINES["competences"]      # poste -> compétence -> bonus par niveau


def skill_effects(post: str, skill: str, level: int) -> dict:
    """Modificateurs d'une compétence de commandant à ce niveau."""
    table = SKILLS[post][skill]
    if level <= 0:
        return {}
    if level <= len(table):
        return dict(table[level - 1])
    # au-delà de la table (points donnés par les traits), même pas que le dernier niveau
    return {k: v * level / len(table) for k, v in table[-1].items()}
