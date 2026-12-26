"""Paramètres configurables du simulateur (bouton « Paramètres »).

Un unique objet :data:`SETTINGS` est partagé par tout le moteur. Il est
modifié **en place** (jamais rebindé) afin que toutes les références déjà
importées (``from engine.settings import SETTINGS``) voient immédiatement les
changements. La persistance est un JSON dans ``saves/settings.json``.

Les valeurs par défaut correspondent aux constantes officielles du moteur ;
elles ne sont PAS chargées automatiquement à l'import (pour que les tests
restent déterministes) — c'est ``main.py`` qui appelle :func:`load` au
démarrage de l'application.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from engine.paths import saves_dir
from engine.rules import RULES


@dataclass
class Settings:
    # --- Combat (leviers directs sur la durée des batailles) ---
    # Valeurs par défaut = règles du jeu et du mod (data/rules.json).
    hp_damage_coef: float = RULES.str_damage            # dégâts PV par coup
    org_damage_coef: float = RULES.org_damage           # dégâts organisation par coup
    hit_chance_defended: float = RULES.hit_chance_defended      # cible avec défenses
    hit_chance_undefended: float = RULES.hit_chance_undefended  # cible sans défense
    reinforce_chance: float = RULES.reinforce_chance    # chance/tour qu'une réserve rejoigne le front
    # --- Aviation ---
    cas_damage_enabled: bool = True
    cas_interval: int = 8               # heures entre deux passes d'appui au sol
    # --- Tactiques ---
    tactics_enabled: bool = True
    tactic_reselect_interval: int = RULES.tactic_swap_hours  # heures entre deux re-sélections
    # --- Fortifications ---
    fort_erosion_enabled: bool = True   # les combats érodent le niveau de fort
    # --- Environnement dynamique ---
    day_night_cycle_enabled: bool = False   # la nuit tombe et se lève au fil des tours
    battle_start_hour: int = 8              # heure (0-23) du tour 1
    dynamic_weather_enabled: bool = False   # la météo évolue au fil des tours
    weather_change_period: int = 24         # heures entre deux re-tirages de météo
    # --- Déroulement de la bataille ---
    auto_stop_on_victory: bool = True   # « Lancer N tours » s'arrête à la victoire
    use_fixed_seed: bool = False        # batailles reproductibles
    fixed_seed: int = 0

    def to_dict(self) -> dict:
        return asdict(self)

    def update_from(self, data: dict) -> None:
        """Applique en place les clés reconnues (ignore les inconnues)."""
        valid = {f.name for f in fields(self)}
        for key, value in data.items():
            if key in valid:
                setattr(self, key, value)

    def reset(self) -> None:
        """Rétablit toutes les valeurs par défaut, en place."""
        self.update_from(asdict(Settings()))


# Métadonnées pour construire automatiquement le dialogue de paramètres.
# (clé, libellé, type, min, max, pas, groupe, aide)
FIELD_META = [
    ("hp_damage_coef", "Dégâts PV par coup (coefficient)", "float", 0.0, 5.0, 0.01, "Combat",
     f"Plus élevé = les PV chutent plus vite = batailles plus courtes. Défaut (MD) : {RULES.str_damage:g}."),
    ("org_damage_coef", "Dégâts organisation par coup (coefficient)", "float", 0.0, 5.0, 0.001, "Combat",
     f"Plus élevé = l'organisation chute plus vite = replis plus rapides. Défaut (MD) : {RULES.org_damage:g}."),
    ("hit_chance_defended", "Chance de toucher (cible avec défenses)", "float", 0.0, 1.0, 0.01, "Combat",
     f"Probabilité qu'un coup porte tant que la cible a des défenses. Défaut (MD) : {RULES.hit_chance_defended:g}."),
    ("hit_chance_undefended", "Chance de toucher (cible sans défense)", "float", 0.0, 1.0, 0.01, "Combat",
     f"Probabilité qu'un coup porte quand la cible n'a plus de défense. Défaut (MD) : {RULES.hit_chance_undefended:g}."),
    ("reinforce_chance", "Chance de renfort depuis la réserve (par tour)", "float", 0.0, 1.0, 0.01, "Combat",
     f"Chance/heure qu'une division en réserve rejoigne le front. Défaut (MD) : {RULES.reinforce_chance:g}."),

    ("cas_damage_enabled", "Dégâts directs de l'appui au sol", "bool", 0, 0, 0, "Aviation",
     "Les avions infligent aussi des dégâts aux divisions. Formule du wiki officiel ; à confirmer par un relevé en jeu."),
    ("cas_interval", "Intervalle entre deux passes d'appui au sol (heures)", "int", 1, 72, 1, "Aviation",
     "Officiel : 8."),

    ("tactics_enabled", "Activer le système de tactiques", "bool", 0, 0, 0, "Tactiques",
     "Si désactivé, aucune tactique n'est sélectionnée (combat neutre)."),
    ("tactic_reselect_interval", "Intervalle de re-sélection des tactiques (heures)", "int", 1, 72, 1, "Tactiques",
     f"Nombre de tours entre deux re-tirages de tactique. Défaut (MD) : {RULES.tactic_swap_hours}."),

    ("fort_erosion_enabled", "Érosion des forts par les combats", "bool", 0, 0, 0, "Fortifications",
     "Si activé, les attaques dégradent progressivement le niveau de fort (§8.6)."),

    ("day_night_cycle_enabled", "Cycle jour / nuit", "bool", 0, 0, 0, "Environnement",
     f"12 h de jour puis 12 h de nuit. La nuit inflige {100 * RULES.night_penalty:+g} % à l'attaque des deux camps. "
     "Quand activé, la case « Nuit » des paramètres est ignorée (calculée depuis l'heure)."),
    ("battle_start_hour", "Heure de début de la bataille (0-23)", "int", 0, 23, 1, "Environnement",
     "Heure du premier tour. La nuit court de 18 h à 6 h."),
    ("dynamic_weather_enabled", "Météo dynamique", "bool", 0, 0, 0, "Environnement",
     "La météo évolue au fil des tours par tirage pondéré (persiste et dérive entre conditions "
     "voisines). La météo choisie dans les paramètres devient la météo de départ."),
    ("weather_change_period", "Période de changement de météo (heures)", "int", 1, 168, 1, "Environnement",
     "Nombre de tours entre deux re-tirages de météo. Défaut : 24 (une fois par jour)."),

    ("auto_stop_on_victory", "Arrêt automatique des « N tours » à la victoire", "bool", 0, 0, 0, "Déroulement",
     "Interrompt un lot de N tours dès qu'un camp est vaincu."),
    ("use_fixed_seed", "Graine aléatoire fixe (batailles reproductibles)", "bool", 0, 0, 0, "Déroulement",
     "Si activé, chaque nouvelle bataille utilise la graine ci-dessous."),
    ("fixed_seed", "Graine aléatoire", "int", 0, 2_000_000_000, 1, "Déroulement",
     "Valeur de la graine utilisée quand la graine fixe est activée."),
]

GROUP_ORDER = ["Combat", "Aviation", "Tactiques", "Fortifications", "Environnement", "Déroulement"]

DEFAULTS = Settings()
SETTINGS = Settings()

SETTINGS_PATH = saves_dir() / "settings.json"


def load(path=None) -> None:
    """Charge les paramètres depuis le disque dans SETTINGS (en place)."""
    target = Path(path or SETTINGS_PATH)
    try:
        with open(target, encoding="utf-8") as f:
            SETTINGS.update_from(json.load(f))
    except (OSError, json.JSONDecodeError):
        pass


def save(path=None) -> None:
    """Écrit SETTINGS sur le disque."""
    target = Path(path or SETTINGS_PATH)
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "w", encoding="utf-8") as f:
        json.dump(SETTINGS.to_dict(), f, ensure_ascii=False, indent=4)


def reset_to_defaults() -> None:
    """Rétablit les valeurs par défaut en mémoire (sans écrire sur le disque)."""
    SETTINGS.reset()
