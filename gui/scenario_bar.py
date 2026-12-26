"""Barre Enregistrer / Charger / Supprimer d'un scénario aérien ou naval."""
from __future__ import annotations

from typing import Callable

from PySide6.QtWidgets import QComboBox, QHBoxLayout, QInputDialog, QPushButton, QWidget

from persistence.scenarios import ScenarioStore


class ScenarioBar(QWidget):
    def __init__(self, store: ScenarioStore, get_data: Callable[[], dict],
                 set_data: Callable[[dict], None], parent=None):
        super().__init__(parent)
        self.store, self.get_data, self.set_data = store, get_data, set_data
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.combo = QComboBox()
        self.combo.setMinimumWidth(180)
        layout.addWidget(self.combo)
        for label, action in (("Charger", self.load), ("Enregistrer…", self.save),
                              ("Supprimer", self.delete)):
            button = QPushButton(label)
            button.clicked.connect(action)
            layout.addWidget(button)
        self.refresh()

    def refresh(self, current: str = "") -> None:
        self.combo.clear()
        self.combo.addItems(self.store.names())
        self.combo.setCurrentIndex(max(self.combo.findText(current), 0))

    def load(self) -> None:
        data = self.store.load(self.combo.currentText()) if self.combo.count() else None
        if data is not None:
            self.set_data(data)

    def save(self) -> None:
        name, ok = QInputDialog.getText(self, "Enregistrer le scénario", "Nom :",
                                        text=self.combo.currentText())
        if ok and name.strip():
            self.store.save(name.strip(), self.get_data())
            self.refresh(name.strip())

    def delete(self) -> None:
        if self.combo.count():
            self.store.delete(self.combo.currentText())
            self.refresh()
