"""Extrait les avions génériques capables d'appui au sol.

    python tools/import_planes.py "<dossier d'installation de HOI4>"

Source : ``common/units/equipment/x_plane_airframes.txt`` (avions sans le
concepteur). Écrit ``data/planes.json``.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from import_vanilla import get, number, parse  # noqa: E402

OUTPUT = Path(__file__).resolve().parents[1] / "data" / "planes.json"
NAMES = {"CAS_equipment": "Avion d'appui au sol", "tac_bomber_equipment": "Bombardier tactique"}


def extract(game: Path) -> list[dict]:
    path = game / "common" / "units" / "equipment" / "x_plane_airframes.txt"
    planes = []
    for key, entries in parse(path.read_text(encoding="utf-8-sig")):
        if key != "equipments":
            continue
        for eid, body in entries:
            family = eid.rsplit("_", 1)[0]
            attack = get(body, "air_ground_attack")
            if family in NAMES and attack is not None:
                year = number(get(body, "year"))
                planes.append({"id": eid, "nom": f"{NAMES[family]} ({year})",
                               "year": year, "ground_attack": number(attack)})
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
