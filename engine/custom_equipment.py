"""Équipements terrestres créés par le joueur (saves/equipements.json).

Leurs statistiques sont écrites à la main. Un bataillon les demande par leur
identifiant (``perso:…``), comme un équipement du jeu : voir
``engine.composition``. Leur famille leur donne les bonus de doctrine du mod.
"""
from __future__ import annotations

import json

from engine.paths import saves_dir

PATH = saves_dir() / "equipements.json"
PREFIX = "perso:"
KINDS = ("Arme d'infanterie", "Artillerie", "Antichar", "Antiaérien", "Char ou blindé",
         "Véhicule de transport", "Matériel de soutien", "Autre")
STATS = ("soft", "hard", "air", "defense", "breakthrough", "armor", "piercing", "hardness",
         "speed", "reliability", "fuel", "ic")


def _number(value) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def clean(entry: dict) -> dict:
    """Équipement au format enregistré ; une statistique nulle est omise."""
    raw = entry.get("stats") or {}
    stats = {key: _number(raw.get(key)) for key in STATS}
    return {"id": entry["id"], "nom": entry.get("nom") or entry["id"],
            "type": entry.get("type") if entry.get("type") in KINDS else KINDS[-1],
            "famille": entry.get("famille") or "",
            "stats": {k: v for k, v in stats.items() if v}}


def load() -> dict[str, dict]:
    """Identifiant -> équipement ; fichier absent ou illisible : aucun."""
    try:
        payload = json.loads(PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return {e["id"]: clean(e) for e in payload
            if isinstance(e, dict) and str(e.get("id", "")).startswith(PREFIX)}


def variant(equipment: dict) -> dict:
    """Équipement sous la forme d'un modèle du mod, disponible chaque année."""
    stats = {"reliability": 0.0, **equipment["stats"]}
    return {"id": equipment["id"], "nom": equipment["nom"], "year": 0, "stats": stats}
