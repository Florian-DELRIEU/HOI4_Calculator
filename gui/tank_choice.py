"""Choix des chars conçus par le joueur pour les bataillons d'une division."""
from __future__ import annotations

from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel,
                               QPushButton, QVBoxLayout)

from engine.composition import equipment_name
from engine.designer import CHARS
from gui.designer_dialog import DesignerDialog
from persistence.designs import DesignStore


class TankChoiceDialog(QDialog):
    def __init__(self, needs: list[str], designs: dict[str, dict], store: DesignStore,
                 parent=None):
        super().__init__(parent)
        self.setWindowTitle("Chars de la division")
        self.store = store
        self._current = dict(designs)
        root = QVBoxLayout(self)
        form = QFormLayout()
        root.addLayout(form)
        self.combos: dict[str, QComboBox] = {}
        for archetype in needs:
            self.combos[archetype] = QComboBox()
            form.addRow(equipment_name(archetype), self.combos[archetype])
        if not needs:
            root.addWidget(QLabel("Cette division n'a aucun bataillon de chars."))
        self._fill()
        design_btn = QPushButton("Concevoir un char…")
        design_btn.clicked.connect(self._open_designer)
        root.addWidget(design_btn)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    def _fill(self) -> None:
        saved = self.store.list_designs(CHARS)
        for archetype, combo in self.combos.items():
            current = self._current.get(archetype)
            choices = [d.to_dict() for d in saved if d.equipment_archetype() == archetype]
            if current and current not in choices:
                choices.insert(0, current)     # conception modifiée ou supprimée depuis
            combo.clear()
            combo.addItem("Modèle générique", None)
            for data in choices:
                combo.addItem(f"★ {data['nom']}", data)
            combo.setCurrentIndex(choices.index(current) + 1 if current else 0)

    def _open_designer(self) -> None:
        self._current = self.designs()
        DesignerDialog(CHARS, self.store, self).exec()
        self._fill()

    def designs(self) -> dict[str, dict]:
        return {a: c.currentData() for a, c in self.combos.items() if c.currentData()}
