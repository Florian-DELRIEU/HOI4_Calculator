"""Persistance des conceptions (saves/conceptions.json)."""
from __future__ import annotations

import json
from pathlib import Path

from engine.air import PLANES
from engine.aircombat import PlaneModel
from engine.designer import AVIONS, DOMAINS, NAVIRES, Design, generic_ships
from engine.naval import CONVOY, ShipModel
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


# --- avions : modèles génériques du jeu et conceptions du joueur ---------

def plane_choices(store: DesignStore) -> list[tuple[str, dict]]:
    """(libellé, référence) ; la référence se range telle quelle en JSON."""
    own = [(f"★ {d.name}", {"conception": d.to_dict()}) for d in store.list_designs(AVIONS)]
    manual = [(f"★ {p['nom']}", {"manuel": p}) for p in store.planes.list_planes()]
    return own + manual + [(p["nom"], {"avion": pid}) for pid, p in PLANES.items()]


def saved_plane(reference: dict) -> dict | None:
    """Données à ranger avec la bataille : conception ou avion aux stats manuelles."""
    return reference.get("conception") or reference.get("manuel")


def plane_reference(plane: str, saved: dict | None) -> dict:
    """Référence d'un avion d'appui rangé dans une bataille."""
    if not saved:
        return {"avion": plane}
    return {"conception" if "cellule" in saved else "manuel": saved}


def resolve_plane(reference: dict | None) -> PlaneModel:
    saved = saved_plane(reference or {})
    if saved:
        return PlaneModel.from_dict(saved)
    plane = (reference or {}).get("avion")
    return PlaneModel.generic(plane if plane in PLANES else next(iter(PLANES)))


# --- navires : mêmes règles, plus les convois ----------------------------

def ship_choices(store: DesignStore) -> list[tuple[str, dict]]:
    own = [(f"★ {d.name}", {"conception": d.to_dict()}) for d in store.list_designs(NAVIRES)]
    generic = [(d.frame_data["nom"], {"navire": sid}) for sid, d in generic_ships().items()]
    return own + generic + [("Convoi", {"navire": CONVOY})]


def resolve_ship(reference: dict | None) -> ShipModel:
    if reference and "conception" in reference:
        return ShipModel.from_design(Design.from_dict(reference["conception"]))
    ship = (reference or {}).get("navire")
    if ship == CONVOY:
        return ShipModel.convoy()
    ships = generic_ships()
    return ShipModel.from_design(ships.get(ship) or next(iter(ships.values())))
