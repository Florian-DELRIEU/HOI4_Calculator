"""Affichage des divisions rangées par dossiers, avec les favoris en tête :
liste déroulante des camps de la fenêtre de bataille."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox

from engine.division import DivisionTemplate

FAVORITES_LABEL = "★ Favoris"
ROOT_LABEL = "(sans dossier)"


def grouped_templates(templates: list[DivisionTemplate]) -> list[tuple[str, list[DivisionTemplate]]]:
    """Sections ``(titre, divisions)`` : favoris d'abord, puis un dossier par
    section (ordre alphabétique, divisions sans dossier en dernier)."""
    def by_name(items):
        return sorted(items, key=lambda t: t.name.lower())

    sections: list[tuple[str, list[DivisionTemplate]]] = []
    favorites = by_name(t for t in templates if t.favorite)
    if favorites:
        sections.append((FAVORITES_LABEL, favorites))
    folders = sorted({t.folder for t in templates if t.folder}, key=str.lower)
    for folder in folders:
        sections.append((folder, by_name(t for t in templates if t.folder == folder)))
    root = by_name(t for t in templates if not t.folder)
    if root:
        sections.append((ROOT_LABEL, root))
    return sections


def fill_template_combo(combo: QComboBox, templates: list[DivisionTemplate]) -> None:
    """Remplit la liste : titres de section grisés (non sélectionnables), puis
    leurs divisions. La division choisie avant le remplissage est conservée."""
    previous = combo.currentData()
    previous_name = previous.name if isinstance(previous, DivisionTemplate) else None
    combo.clear()
    first = None
    restored = None
    for title, items in grouped_templates(templates):
        combo.addItem(title)
        combo.model().item(combo.count() - 1).setFlags(Qt.NoItemFlags)
        for template in items:
            star = "★ " if template.favorite and title != FAVORITES_LABEL else ""
            combo.addItem(f"    {star}{template.name}", template)
            if first is None:
                first = combo.count() - 1
            if restored is None and template.name == previous_name \
                    and title != FAVORITES_LABEL:
                restored = combo.count() - 1
    if restored is not None:
        combo.setCurrentIndex(restored)
    elif first is not None:
        combo.setCurrentIndex(first)
