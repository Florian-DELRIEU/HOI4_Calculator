"""Extrait les avions génériques (sans le concepteur).

    python tools/import_planes.py "<dossier d'installation de HOI4>"

Source : ``common/units/equipment/x_plane_airframes.txt``. Écrit
``data/planes.json``. Un avion hérite des statistiques de son ``parent``.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from import_vanilla import get, number, parse  # noqa: E402

OUTPUT = Path(__file__).resolve().parents[1] / "data" / "planes.json"
STATS = ("air_attack", "air_defence", "air_agility", "maximum_speed", "air_range",
         "air_superiority", "air_ground_attack", "air_bombing",
         "naval_strike_attack", "naval_strike_targetting", "build_cost_ic")
# préfixe de l'identifiant -> (rôle, nom français) ; l'ordre compte
FAMILIES = (
    ("jet_tac_bomber", "bomber", "Bombardier tactique à réaction"),
    ("jet_strat_bomber", "bomber", "Bombardier stratégique à réaction"),
    ("jet_fighter", "fighter", "Chasseur à réaction"),
    ("supersonic_fighter", "fighter", "Chasseur supersonique"),
    ("rocket_interceptor", "fighter", "Intercepteur fusée"),
    ("rocket_suicide", "bomber", "Avion-fusée suicide"),
    ("heavy_fighter", "fighter", "Chasseur lourd"),
    ("fighter", "fighter", "Chasseur"),
    ("CAS", "bomber", "Avion d'appui au sol"),
    ("nav_bomber", "bomber", "Bombardier naval"),
    ("tac_bomber", "bomber", "Bombardier tactique"),
    ("strat_bomber", "bomber", "Bombardier stratégique"),
    ("scout_plane", "bomber", "Avion de reconnaissance"),
)


def extract(game: Path) -> list[dict]:
    path = game / "common" / "units" / "equipment" / "x_plane_airframes.txt"
    raw: dict[str, list] = {}
    for key, entries in parse(path.read_text(encoding="utf-8-sig")):
        if key == "equipments":
            raw.update(entries)

    def stat(eid: str, name: str):
        while eid in raw:
            value = get(raw[eid], name)
            if value is not None:
                return number(value)
            eid = get(raw[eid], "parent")
        return None

    planes = []
    for eid, body in raw.items():
        carrier = eid.startswith("cv_")
        stem = eid[3:] if carrier else eid
        match = next((f for f in FAMILIES if stem.startswith(f[0])), None)
        if match is None or get(body, "year") is None:
            continue
        _, role, label = match
        year = int(number(get(body, "year")))
        plane = {"id": eid, "role": role, "year": year, "carrier": carrier,
                 "nom": f"{label}{' embarqué' if carrier else ''} ({year})"}
        for name in STATS:
            plane[name.replace("air_ground_attack", "ground_attack")] = stat(eid, name) or 0
        planes.append(plane)
    return planes


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__)
        return 2
    planes = extract(Path(argv[0]))
    OUTPUT.write_text(json.dumps({"planes": planes}, ensure_ascii=False, indent=1) + "\n",
                      encoding="utf-8", newline="\n")
    print(f"{len(planes)} avions -> {OUTPUT.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
