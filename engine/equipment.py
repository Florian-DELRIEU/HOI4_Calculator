"""Stats d'un bataillon à partir de son équipement (modèle du jeu).

Un bataillon = somme des stats de chacun des équipements qu'il requiert
(``need``), multipliée par (1 + modificateur du bataillon). La dureté suit la
même règle. La vitesse est celle du transport s'il y en a un, sinon la plus
basse des équipements qui en ont une, × (1 + modificateur). Le coût IC est la
somme des quantités × coût unitaire. La capacité en carburant vaut la
consommation horaire × ``FUEL_CAPACITY_DEFAULT_HOURS`` heures.

Un char conçu par le joueur remplace la variante générique (``chosen``). À
court de carburant, les équipements qui en consomment perdent leurs stats.

Module pur (aucune lecture de fichier) : utilisé par le moteur et par
``tools/build_data.py``.
"""
from __future__ import annotations

ADDED_STATS = ("soft", "hard", "air", "defense", "breakthrough", "armor",
               "piercing", "hardness")
FUEL_HOURS = 96      # NDefines.NMilitary.FUEL_CAPACITY_DEFAULT_HOURS (1.14 à 1.20)
FUEL_PENALTY_START = 0.25        # FUEL_PENALTY_START_RATIO
OUT_OF_FUEL_STATS = 0.1          # OUT_OF_FUEL_EQUIPMENT_MULT
OUT_OF_FUEL_SPEED = 0.4          # OUT_OF_FUEL_SPEED_MULT


def fuel_factors(reserve: float) -> tuple[float, float]:
    """(facteur des stats, facteur de vitesse) selon la réserve de carburant :
    pleins au-dessus de 25 %, puis en baisse régulière jusqu'à la panne sèche."""
    left = min(max(reserve, 0.0) / FUEL_PENALTY_START, 1.0)
    return (OUT_OF_FUEL_STATS + (1 - OUT_OF_FUEL_STATS) * left,
            OUT_OF_FUEL_SPEED + (1 - OUT_OF_FUEL_SPEED) * left)


def pick_variant(variants: list[dict], year: int) -> dict:
    """Variante la plus récente disponible en ``year`` ; à défaut, la plus
    ancienne (ex. mécanisée avant 1940). ``variants`` : triées par année."""
    available = [v for v in variants if v["year"] <= year]
    return available[-1] if available else variants[0]


def choose(need: dict[str, float], table: dict[str, list[dict]], year: int,
           designs: dict[str, dict] | None = None) -> dict[str, dict]:
    """Variante de chaque équipement requis : conception du joueur, sinon générique."""
    return {arch: (designs or {}).get(arch) or pick_variant(table[arch], year)
            for arch in need}


def compute(need: dict[str, float], transport: str, modifiers: dict[str, float],
            table: dict[str, list[dict]], year: int,
            designs: dict[str, dict] | None = None, fuel: float = 1.0) -> dict[str, float]:
    chosen = choose(need, table, year, designs)
    power, pace = fuel_factors(fuel)

    def share(variant: dict) -> float:
        return power if variant["stats"].get("fuel", 0) > 0 else 1.0

    stats = {key: sum(v["stats"].get(key, 0.0) * share(v) for v in chosen.values())
             * (1 + modifiers.get(key, 0.0)) for key in ADDED_STATS}
    stats = {key: max(value, 0.0) for key, value in stats.items()}
    stats["hardness"] = min(stats["hardness"], 1.0)

    if transport in chosen:
        speeds = [chosen[transport]["stats"].get("speed", 0.0)]
    else:
        speeds = [v["stats"]["speed"] for v in chosen.values() if "speed" in v["stats"]]
    stats["speed"] = min(speeds, default=0.0) * (1 + modifiers.get("speed", 0.0))
    if any(v["stats"].get("fuel", 0) > 0 for v in chosen.values()):
        stats["speed"] *= pace

    stats["ic_cost"] = sum(qty * chosen[arch]["stats"].get("ic", 0.0)
                           for arch, qty in need.items())
    stats["fuel_use"] = (sum(v["stats"].get("fuel", 0.0) for v in chosen.values())
                         * modifiers.get("fuel_mult", 1.0))
    stats["fuel_capacity"] = stats["fuel_use"] * FUEL_HOURS
    return {key: round(value, 4) for key, value in stats.items()}
