"""Divisions d'exemple de Millennium Dawn, tirées des modèles de divisions de
l'IA (``data/examples.json``, généré depuis ``common/ai_templates/MD_generic.txt``).

Chaque modèle est disposé dans la grille (une catégorie par colonne), ses
compagnies régimentaires placées sous les colonnes qui les acceptent, et ses
stats calculées avec l'équipement de l'an 2000 (début de partie).

    python -m persistence.examples            # crée les fichiers manquants
    python -m persistence.examples --force    # réécrit aussi les existants
"""
from __future__ import annotations

import json
import sys

from engine import composition
from engine.division import DivisionTemplate
from engine.gamedata import DATA_DIR
from persistence.divisions import DivisionStore

FOLDER = "MD"
START_YEAR = 2000


def start_equipment() -> str:
    """Génération d'équipement disponible au début de partie (2000)."""
    best = composition.DEFAULT_EQUIPMENT
    for gen_id, gen in composition.EQUIPMENT_GENERATIONS.items():
        if gen["year"] <= START_YEAR:
            best = gen_id if gen["year"] >= composition.EQUIPMENT_GENERATIONS[best]["year"] else best
    return best


def place_regimental(slots: list[str | None], wanted: list[tuple[str, int]]) -> tuple[list, list]:
    """Place chaque compagnie régimentaire ``n`` fois, rangée par rangée, sous
    les colonnes qui l'acceptent. Renvoie (emplacements, non placés)."""
    regimental: list[str | None] = [None] * composition.MAX_REGIMENTAL_SUPPORTS
    left = []
    for unit, count in wanted:
        placed = 0
        for row in range(composition.REGIMENTAL_ROWS):
            for col in range(composition.GRID_COLS):
                index = col * composition.REGIMENTAL_ROWS + row
                if placed >= count or regimental[index]:
                    continue
                if composition.regimental_problem(slots, index, unit) is None:
                    regimental[index] = unit
                    placed += 1
        if placed < count:
            left.append((unit, count - placed))
    return regimental, left


def build() -> list[tuple[DivisionTemplate, list]]:
    """``(template, compagnies régimentaires non placées)`` par exemple."""
    with open(DATA_DIR / "examples.json", encoding="utf-8") as f:
        examples = json.load(f)["examples"]
    equipment = start_equipment()
    result = []
    for example in examples:
        battalions = [u for u, n in example["battalions"] for _ in range(n)]
        battalions = battalions[:composition.MAX_LINE_BATTALIONS]
        slots = composition.slots_from_list(battalions)
        support, extra_regimental = [], []
        for unit in example["support"]:
            target = composition.SUPPORT_COMPANIES.get(unit)
            if target is not None and target.regimental:
                extra_regimental.append((unit, 1))     # mal rangé dans le modèle de l'IA
            elif unit not in support and composition.blocked_by(unit, support) is None:
                support.append(unit)
        support = support[:composition.MAX_SUPPORT_COMPANIES]
        regimental, left = place_regimental(
            slots, [(u, n) for u, n in example["regimental"]] + extra_regimental)
        stats, recon = composition.aggregate(battalions, support, equipment,
                                             [r for r in regimental if r])
        template = DivisionTemplate(
            name=f"{example['role']} — {example['nom']}", stats=stats, recon=recon,
            battalions=composition.list_from_slots(slots), grid=slots,
            support_companies=support, regimental=regimental, equipment=equipment,
            folder=f"{FOLDER}/{example['role']}")
        result.append((template, left))
    return result


def install(store: DivisionStore | None = None, force: bool = False) -> int:
    """Enregistre les exemples ; sans ``force``, les noms déjà présents sont
    conservés tels quels (modifications de l'utilisateur comprises)."""
    store = store or DivisionStore()
    existing = {t.name for t in store.list_templates()}
    count = 0
    for template, _ in build():
        if force or template.name not in existing:
            store.save(template)
            count += 1
    return count


def main(argv: list[str]) -> int:
    for template, left in build():
        s = template.stats
        extra = f"  (non placées : {left})" if left else ""
        print(f"{template.name:60} larg. {s.width:g}  AS {s.soft_attack:g}  "
              f"déf {s.defense:g}  org {s.organisation:g}{extra}")
    print(f"Écrites : {install(force='--force' in argv)}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
