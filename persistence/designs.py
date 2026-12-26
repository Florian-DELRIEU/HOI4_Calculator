"""Persistance des conceptions (saves/conceptions.json)."""
from __future__ import annotations

import json
from pathlib import Path

from engine.air import DEFAULT_PLANE, PLANES
from engine.aircombat import PlaneModel
from engine.designer import AVIONS, DOMAINS, NAVIRES, ROLE_NAMES, Design, ready_models
from engine.naval import CLASS_NAMES, CONVOY, ShipModel
from engine.paths import saves_dir
from persistence.planes import PlaneStore

DEFAULT_PATH = saves_dir() / "conceptions.json"


class DesignStore:
    def __init__(self, path: Path | str = DEFAULT_PATH):
        self.path = Path(path)

    @property
    def planes(self) -> PlaneStore:
        """Avions aux stats manuelles, rangés à côté des conceptions."""
        return PlaneStore(self.path.with_name("avions.json"))

    def list_designs(self, domain: str | None = None) -> list[Design]:
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []
        designs = [Design.from_dict(e) for e in payload
                   if e.get("cellule") in DOMAINS.get(e.get("domaine"), {}).get("cellules", {})]
        return [d for d in designs if domain in (None, d.domain)]

    def get(self, domain: str, name: str) -> Design | None:
        return next((d for d in self.list_designs(domain) if d.name == name), None)

    def _write(self, designs: list[Design]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        ordered = sorted(designs, key=lambda d: (d.domain, d.name))
        self.path.write_text(json.dumps([d.to_dict() for d in ordered], ensure_ascii=False,
                                        indent=1), encoding="utf-8")

    def save(self, design: Design) -> None:
        others = [d for d in self.list_designs()
                  if (d.domain, d.name) != (design.domain, design.name)]
        self._write(others + [design])

    def delete(self, domain: str, name: str) -> None:
        self._write([d for d in self.list_designs() if (d.domain, d.name) != (domain, name)])


# --- modèles proposés dans les onglets ------------------------------------
# Une référence se range telle quelle en JSON : {"conception": …} (joueur),
# {"modele": libellé} (modèle prêt du mod), {"avion": id} (générique sans
# concepteur), {"manuel": …} (avion aux stats manuelles) ou {"navire": "convoy"}.

def _ready(domain: str, names: dict[str, str]) -> list[tuple[str, dict]]:
    models = sorted(ready_models(domain).items(), key=lambda kv: (kv[0].rpartition("[")[2]))
    return [(f"{label} — {names.get(d.kind, d.kind)}", {"modele": label}) for label, d in models]


def _own(store: DesignStore, domain: str) -> list[tuple[str, dict]]:
    return [(f"★ {d.name}", {"conception": d.to_dict()}) for d in store.list_designs(domain)]


def _design(reference: dict | None, domain: str) -> Design | None:
    if reference and "conception" in reference:
        return Design.from_dict(reference["conception"])
    return ready_models(domain).get((reference or {}).get("modele"))


def plane_choices(store: DesignStore) -> list[tuple[str, dict]]:
    """(libellé, référence) : conceptions, modèles génériques, avions réels."""
    generic = [(p["nom"], {"avion": pid}) for pid, p in PLANES.items()]
    manual = [(f"★ {p['nom']}", {"manuel": p}) for p in store.planes.list_planes()]
    return _own(store, AVIONS) + manual + generic + _ready(AVIONS, ROLE_NAMES)


def saved_plane(reference: dict) -> dict | None:
    """Données rangées dans la référence : conception ou avion aux stats manuelles."""
    return reference.get("conception") or reference.get("manuel")


def plane_reference(plane: str, design: dict | None) -> dict:
    """Référence d'un avion d'appui rangé dans une bataille."""
    if not design:
        return {"avion": plane}
    if "cellule" not in design:
        return {"manuel": design}
    model = next((label for label, d in ready_models(AVIONS).items() if d.to_dict() == design),
                 None)
    return {"modele": model} if model else {"conception": design}


def resolve_plane(reference: dict | None) -> PlaneModel:
    if reference and "manuel" in reference:
        return PlaneModel.from_dict(reference["manuel"])
    design = _design(reference, AVIONS)
    if design is not None:
        return PlaneModel.from_design(design)
    plane = (reference or {}).get("avion")
    return PlaneModel.generic(plane if plane in PLANES else DEFAULT_PLANE)


def ship_choices(store: DesignStore) -> list[tuple[str, dict]]:
    return (_own(store, NAVIRES) + _ready(NAVIRES, CLASS_NAMES)
            + [(CLASS_NAMES[CONVOY], {"navire": CONVOY})])


def resolve_ship(reference: dict | None) -> ShipModel:
    if (reference or {}).get("navire") == CONVOY:
        return ShipModel.convoy()
    design = _design(reference, NAVIRES) or next(iter(ready_models(NAVIRES).values()))
    return ShipModel.from_design(design)
