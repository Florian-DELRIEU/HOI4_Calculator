"""Chargement des tables de référence depuis le dossier data/.

Les tables (terrains, météo, expérience, bataillons, tactiques) vivent dans
des fichiers JSON séparés du code métier (exigence CDC §3) ; ce module les
charge une fois et les expose sous forme d'objets simples.
"""
from __future__ import annotations

import json
from dataclasses import dataclass

from engine.paths import data_dir

DATA_DIR = data_dir()


def _load(name: str) -> dict:
    with open(DATA_DIR / name, encoding="utf-8") as f:
        return json.load(f)


@dataclass(frozen=True)
class Terrain:
    id: str
    nom: str
    combat_width: float
    extra_width_per_direction: float
    movement_cost: float
    attrition: float
    attack_modifier: float        # pénalité d'attaque pour l'attaquant (§7.1)
    enemy_air_mitigation: float   # atténuation de la sup. aérienne ennemie
    max_fort: int
    defense_modifier: float = 0.0  # bonus de défense du défenseur (terrain MD)

    def __str__(self):
        return self.nom


@dataclass(frozen=True)
class WeatherCondition:
    id: str
    nom: str
    attack: float
    breakthrough: float
    defense: float
    attacker_speed: float

    def __str__(self):
        return self.nom


@dataclass(frozen=True)
class TemperatureLevel:
    """Extra optionnel (CDC §7.3) — approximation non officielle, voir
    data/temperature.json."""
    id: str
    nom: str
    attack: float
    speed: float
    breakthrough: float = 0.0

    def __str__(self):
        return self.nom


def _load_terrains() -> dict[str, Terrain]:
    return {t["id"]: Terrain(**t) for t in _load("terrains.json")["terrains"]}


def _load_weather() -> dict[str, WeatherCondition]:
    return {w["id"]: WeatherCondition(**w) for w in _load("weather.json")["conditions"]}


def _load_weather_transitions() -> dict[str, dict[str, float]]:
    return _load("weather.json").get("transitions", {})


def _load_experience() -> dict[str, dict]:
    return {lvl["id"]: lvl for lvl in _load("experience.json")["levels"]}


def _load_temperature() -> dict[str, TemperatureLevel]:
    return {t["id"]: TemperatureLevel(**t) for t in _load("temperature.json")["levels"]}


TERRAINS: dict[str, Terrain] = _load_terrains()
WEATHER: dict[str, WeatherCondition] = _load_weather()
WEATHER_TRANSITIONS: dict[str, dict[str, float]] = _load_weather_transitions()
EXPERIENCE: dict[str, dict] = _load_experience()
TEMPERATURE: dict[str, TemperatureLevel] = _load_temperature()

# Mer et régions aériennes (tools/import_designer.py)
NAVAL: dict[str, dict] = _load("naval.json")
REGION_WEATHER: dict[str, dict] = NAVAL["meteo"]
BONUS: dict[str, dict] = NAVAL["bonus"]          # escorte, expérience des équipages et pilotes
_DEFINES = _load("defines.json")
AIR_LEVELS = len(_DEFINES["NAir"]["AIR_WING_XP_LEVELS"]) + 1
SHIP_LEVELS = len(_DEFINES["NMilitary"]["UNIT_EXP_LEVELS"]) + 1
