"""Persistance des templates de division.

Format JSON compatible avec le projet de référence (clés françaises :
``Nom de Template``, ``PV``, ``Organisation``, ``Soft Attack``…), étendu
avec l'expérience, la reconnaissance et la composition en bataillons.

Organisation sur disque : un fichier par template dans
``saves/divisions/<dossier>/<nom>.json``. Les anciens fichiers « liste »
(tableau JSON de plusieurs templates) sont également lus.
"""
from __future__ import annotations

import json
import re
import shutil
from contextlib import contextmanager
from pathlib import Path

from engine import composition
from engine.composition import (DEFAULT_EQUIPMENT, MAX_LINE_BATTALIONS,
                                list_from_slots, normalize_country,
                                normalize_equipment, slots_from_list)
from engine.division import DivisionStats, DivisionTemplate
from engine.paths import saves_dir

DEFAULT_ROOT = saves_dir() / "divisions"

# Clés héritées du projet de référence — à conserver telles quelles.
_LEGACY_KEYS = {
    "PV": "hp",
    "Organisation": "organisation",
    "Soft Attack": "soft_attack",
    "Hard Attack": "hard_attack",
    "Defense": "defense",
    "Attaque": "breakthrough",     # « Attaque » = percée dans l'ancien format
    "Piercing": "piercing",
    "Armor": "armor",
    "Hardness": "hardness",
    "Width": "width",
    "Initiative": "initiative",
}
_EXTENDED_KEYS = {
    "Attaque Aerienne": "air_attack",
    "Vitesse": "speed",
}


def template_to_dict(template: DivisionTemplate) -> dict:
    data = {"Nom de Template": template.name}
    for key, attr in _LEGACY_KEYS.items():
        data[key] = getattr(template.stats, attr)
    for key, attr in _EXTENDED_KEYS.items():
        data[key] = getattr(template.stats, attr)
    data["Experience"] = template.experience
    data["Recon"] = template.recon
    if template.battalions:
        data["Bataillons"] = list(template.battalions)
        # Disposition dans la grille du concepteur (colonne par colonne).
        data["Grille"] = list(template.grid) if template.grid \
            else slots_from_list(template.battalions)
    if template.support_companies:
        data["Compagnies de soutien"] = list(template.support_companies)
    if any(template.regimental):
        data["Soutien regimentaire"] = list(template.regimental)
    if template.equipment != DEFAULT_EQUIPMENT:   # absent = équipement de base
        data["Equipement"] = template.equipment
    if template.country:                          # absent = noms génériques
        data["Pays"] = template.country
    if template.favorite:                         # absent = pas favorite
        data["Favori"] = True
    return data


def template_from_dict(data: dict) -> DivisionTemplate:
    stats = DivisionStats()
    for key, attr in {**_LEGACY_KEYS, **_EXTENDED_KEYS}.items():
        if key in data:
            setattr(stats, attr, float(data[key]))
    battalions = list(data.get("Bataillons", []))
    grid: list[str | None] = []
    raw_grid = data.get("Grille")
    if isinstance(raw_grid, list) and len(raw_grid) == MAX_LINE_BATTALIONS:
        grid = [bid or None for bid in raw_grid]
        battalions = list_from_slots(grid)   # la grille fait foi
    return DivisionTemplate(
        name=data.get("Nom de Template", "Sans nom"),
        stats=stats,
        experience=data.get("Experience", "regular"),
        recon=float(data.get("Recon", 0.0)),
        battalions=battalions,
        support_companies=list(data.get("Compagnies de soutien", [])),
        grid=grid,
        equipment=normalize_equipment(data.get("Equipement")),
        regimental=[rid or None for rid in data.get("Soutien regimentaire", [])],
        country=normalize_country(data.get("Pays")),
        favorite=bool(data.get("Favori", False)),
    )


def _composed_stats(template: DivisionTemplate) -> tuple[DivisionStats, float] | None:
    """Stats données par la composition ; ``None`` si elle est vide ou invalide."""
    if not template.composed:
        return None
    try:
        return composition.aggregate(template.battalions, template.support_companies,
                                     template.equipment, template.regiments)
    except ValueError:
        return None


def _safe_filename(name: str) -> str:
    return re.sub(r'[<>:"/\\|?*]', "_", name).strip() or "sans_nom"


def normalize_folder(folder: str) -> str:
    """Chemin de dossier propre : séparateur « / », sans segment vide, ni « . »
    ni « .. », caractères interdits remplacés."""
    parts = [_safe_filename(p) for p in folder.replace("\\", "/").split("/")
             if p.strip() and p.strip() not in (".", "..")]
    return "/".join(parts)


class DivisionStore:
    """Gestion des templates : lister, sauver, dupliquer, renommer, ranger."""

    def __init__(self, root: Path | str = DEFAULT_ROOT):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------- lecture

    def list_templates(self) -> list[DivisionTemplate]:
        templates: list[DivisionTemplate] = []
        for path in sorted(self.root.rglob("*.json")):
            # séparateur « / » sur toutes les plateformes
            folder = path.parent.relative_to(self.root).as_posix()
            folder = "" if folder == "." else folder
            try:
                with open(path, encoding="utf-8") as f:
                    payload = json.load(f)
            except (OSError, json.JSONDecodeError):
                continue
            entries = payload if isinstance(payload, list) else [payload]
            for entry in entries:
                if isinstance(entry, dict) and "Nom de Template" in entry:
                    template = template_from_dict(entry)
                    template.folder = folder
                    templates.append(template)
        return templates

    def get(self, name: str) -> DivisionTemplate | None:
        return next((t for t in self.list_templates() if t.name == name), None)

    def folders(self) -> list[str]:
        found = {t.folder for t in self.list_templates()}
        found.update(p.relative_to(self.root).as_posix()
                     for p in self.root.rglob("*") if p.is_dir())
        return sorted(f for f in found if f)

    # ------------------------------------------------------------ écriture

    def _path_for(self, template: DivisionTemplate) -> Path:
        directory = self.root / template.folder if template.folder else self.root
        directory.mkdir(parents=True, exist_ok=True)
        return directory / f"{_safe_filename(template.name)}.json"

    def save(self, template: DivisionTemplate) -> Path:
        path = self._path_for(template)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(template_to_dict(template), f, ensure_ascii=False, indent=4)
        return path

    def delete(self, name: str) -> bool:
        deleted = False
        for path in list(self.root.rglob("*.json")):
            try:
                with open(path, encoding="utf-8") as f:
                    payload = json.load(f)
            except (OSError, json.JSONDecodeError):
                continue
            if isinstance(payload, dict) and payload.get("Nom de Template") == name:
                path.unlink()
                deleted = True
            elif isinstance(payload, list):
                remaining = [e for e in payload if e.get("Nom de Template") != name]
                if len(remaining) != len(payload):
                    deleted = True
                    if remaining:
                        with open(path, "w", encoding="utf-8") as f:
                            json.dump(remaining, f, ensure_ascii=False, indent=4)
                    else:
                        path.unlink()
        return deleted

    def rename(self, old_name: str, new_name: str) -> bool:
        template = self.get(old_name)
        if template is None:
            return False
        self.delete(old_name)
        template.name = new_name
        self.save(template)
        return True

    def duplicate(self, name: str, copy_name: str | None = None) -> DivisionTemplate | None:
        template = self.get(name)
        if template is None:
            return None
        copy = template_from_dict(template_to_dict(template))
        copy.folder = template.folder
        copy.favorite = False                       # la copie n'hérite pas de l'étoile
        copy.name = copy_name or f"{template.name} (copie)"
        self.save(copy)
        return copy

    # ---------------------------------------------- unités personnalisées

    @contextmanager
    def following_units(self):
        """Pendant une édition de bataillons ou d'équipements : les divisions
        dont les stats venaient de la composition sont recalculées ensuite.
        Celles aux stats retouchées à la main ne changent pas."""
        custom = set(composition.load_custom())
        before = {}
        for template in self.list_templates():
            if custom & {*template.battalions, *template.support_companies, *template.regiments}:
                stats = _composed_stats(template)
                if stats == (template.stats, template.recon):
                    before[template.folder, template.name] = stats
        yield
        for template in self.list_templates():
            old = before.get((template.folder, template.name))
            new = _composed_stats(template) if old else None
            if new and new != old:
                template.stats, template.recon = new
                self._replace(template)

    def _replace(self, template: DivisionTemplate) -> None:
        """Réécrit une division dans le fichier qui la contient déjà."""
        for path in (self.root / template.folder).glob("*.json"):
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            entries = payload if isinstance(payload, list) else [payload]
            for index, entry in enumerate(entries):
                if isinstance(entry, dict) and entry.get("Nom de Template") == template.name:
                    entries[index] = template_to_dict(template)
                    path.write_text(json.dumps(
                        entries if isinstance(payload, list) else entries[0],
                        ensure_ascii=False, indent=4), encoding="utf-8")
                    return

    # ------------------------------------------------- favoris et dossiers

    def favorites(self) -> list[DivisionTemplate]:
        return [t for t in self.list_templates() if t.favorite]

    def set_favorite(self, name: str, favorite: bool = True) -> bool:
        template = self.get(name)
        if template is None:
            return False
        template.favorite = favorite
        self.save(template)
        return True

    def move(self, name: str, folder: str) -> bool:
        """Range une division dans ``folder`` (chaîne vide = racine)."""
        template = self.get(name)
        if template is None:
            return False
        folder = normalize_folder(folder)
        if folder == template.folder:
            return True
        self.delete(name)
        template.folder = folder
        self.save(template)
        return True

    def create_folder(self, folder: str) -> str | None:
        """Crée un dossier (et ses parents). Renvoie son chemin normalisé,
        ou ``None`` si le nom est vide."""
        folder = normalize_folder(folder)
        if not folder:
            return None
        (self.root / folder).mkdir(parents=True, exist_ok=True)
        return folder

    def rename_folder(self, old: str, new: str) -> bool:
        """Renomme (ou déplace) un dossier avec tout son contenu. Refuse si
        la destination existe déjà ou se trouve dans le dossier lui-même."""
        old, new = normalize_folder(old), normalize_folder(new)
        source, target = self.root / old, self.root / new
        if (not old or not new or not source.is_dir() or target.exists()
                or new == old or new.startswith(old + "/")):
            return False
        target.parent.mkdir(parents=True, exist_ok=True)
        source.rename(target)
        return True

    def delete_folder(self, folder: str) -> bool:
        """Supprime un dossier **vide** (sous-dossiers vides compris). Renvoie
        ``False`` s'il contient encore des divisions."""
        folder = normalize_folder(folder)
        path = self.root / folder
        if not folder or not path.is_dir() or any(path.rglob("*.json")):
            return False
        shutil.rmtree(path)
        return True

    def import_legacy_file(self, path: Path | str) -> int:
        """Importe un ancien fichier « liste » (ex. divisions.json du projet
        de référence) : chaque entrée devient un fichier individuel."""
        with open(path, encoding="utf-8") as f:
            payload = json.load(f)
        entries = payload if isinstance(payload, list) else [payload]
        count = 0
        for entry in entries:
            if isinstance(entry, dict) and "Nom de Template" in entry:
                self.save(template_from_dict(entry))
                count += 1
        return count
