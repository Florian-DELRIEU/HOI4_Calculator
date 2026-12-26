"""Éditeur d'équipements terrestres aux stats écrites à la main."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMessageBox, QPushButton,
                               QVBoxLayout)

from engine import composition
from engine.custom_equipment import KINDS
from gui.form_tools import number, searchable
from persistence.equipment import EquipmentStore

# statistique -> (libellé, maximum, décimales, facteur d'affichage, suffixe)
FIELDS = {
    "soft": ("Attaque douce (contre l'infanterie)", 10000, 3, 1, ""),
    "hard": ("Attaque dure (contre les blindés)", 10000, 3, 1, ""),
    "air": ("Attaque aérienne", 10000, 3, 1, ""),
    "defense": ("Défense", 10000, 3, 1, ""),
    "breakthrough": ("Percée (défense quand on attaque)", 10000, 3, 1, ""),
    "armor": ("Blindage", 10000, 3, 1, ""),
    "piercing": ("Perforation", 10000, 3, 1, ""),
    "hardness": ("Dureté (part blindée)", 100, 2, 100, " %"),
    "speed": ("Vitesse", 1000, 2, 1, " km/h"),
    "reliability": ("Fiabilité", 100, 2, 100, " %"),
    "fuel": ("Carburant par heure", 1000, 3, 1, ""),
    "ic": ("Coût unitaire (IC)", 100000, 3, 1, ""),
}


class EquipmentEditor(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Éditeur d'équipements terrestres")
        self.resize(820, 560)
        self.store = EquipmentStore()
        self.current_id: str | None = None
        root = QHBoxLayout(self)

        left = QVBoxLayout()
        left.addWidget(QLabel("Mes équipements"))
        self.list_widget = QListWidget()
        self.list_widget.currentItemChanged.connect(self._on_select)
        left.addWidget(self.list_widget, stretch=1)
        for label, slot in (("Nouveau", self._on_new), ("Supprimer", self._on_delete)):
            button = QPushButton(label)
            button.clicked.connect(slot)
            left.addWidget(button)
        left.addWidget(QLabel("Équipements du jeu"))
        self.game_combo = searchable(QComboBox())
        for label, variant in composition.game_models():
            self.game_combo.addItem(label, variant)
        left.addWidget(self.game_combo)
        copy_btn = QPushButton("Partir d'un équipement du jeu")
        copy_btn.clicked.connect(self._on_copy)
        left.addWidget(copy_btn)
        root.addLayout(left, stretch=1)

        right = QVBoxLayout()
        form = QFormLayout()
        self.name_edit = QLineEdit()
        form.addRow("Nom", self.name_edit)
        self.kind_combo = QComboBox()
        self.kind_combo.addItems(KINDS)
        self.kind_combo.setToolTip("Sert à s'y retrouver ; n'entre dans aucun calcul.")
        form.addRow("Type", self.kind_combo)
        self.family_combo = QComboBox()
        self.family_combo.addItem("Aucune", "")
        for name, family in composition.families():
            self.family_combo.addItem(name, family)
        self.family_combo.setToolTip("Donne à l'équipement les bonus de doctrine de cette famille.")
        form.addRow("Famille Millennium Dawn", self.family_combo)
        self.spins = {}
        for key, (label, high, decimals, _, suffix) in FIELDS.items():
            self.spins[key] = number(0, high, decimals, suffix=suffix)
            form.addRow(label, self.spins[key])
        self.spins["speed"].setToolTip("0 : cet équipement ne limite pas la vitesse du bataillon.")
        right.addLayout(form)
        self.used_label = QLabel()
        self.used_label.setWordWrap(True)
        right.addWidget(self.used_label)
        right.addStretch(1)
        save_btn = QPushButton("Enregistrer l'équipement")
        save_btn.clicked.connect(self._on_save)
        right.addWidget(save_btn)
        root.addLayout(right, stretch=2)
        self._refresh_list()
        self._on_new()

    def _refresh_list(self, select: str | None = None) -> None:
        self.list_widget.clear()
        for equipment in self.store.list_equipment():
            item = QListWidgetItem(equipment["nom"])
            item.setToolTip(equipment["type"])
            item.setData(Qt.UserRole, equipment)
            self.list_widget.addItem(item)
            if equipment["id"] == select:
                self.list_widget.setCurrentItem(item)

    def _show(self, name: str, kind: str, stats: dict, family: str = "") -> None:
        self.name_edit.setText(name)
        self.kind_combo.setCurrentIndex(max(self.kind_combo.findText(kind), 0))
        self.family_combo.setCurrentIndex(max(self.family_combo.findData(family), 0))
        for key, spin in self.spins.items():
            spin.setValue(stats.get(key, 0.0) * FIELDS[key][3])
        users = self.store.users(self.current_id) if self.current_id else []
        self.used_label.setText("Utilisé par : " + ", ".join(users) if users else "")

    def _on_select(self, item, _previous=None) -> None:
        if item is not None:
            data = item.data(Qt.UserRole)
            self.current_id = data["id"]
            self._show(data["nom"], data["type"], data["stats"], data["famille"])

    def _on_new(self) -> None:
        self.current_id = None
        self.list_widget.setCurrentItem(None)
        self._show("Nouvel équipement", KINDS[0], {"reliability": 0.8})

    def _on_copy(self) -> None:
        variant = self.game_combo.currentData()
        if variant:
            self._on_new()
            self._show(f"{self.game_combo.currentText()} (copie)", self.kind_combo.currentText(),
                       variant["stats"], composition.equipment_family(variant["id"]))

    def _on_delete(self) -> None:
        item = self.list_widget.currentItem()
        if item is None:
            return
        data = item.data(Qt.UserRole)
        users = self.store.users(data["id"])
        if users:
            QMessageBox.warning(self, "Équipement utilisé",
                                f"« {data['nom']} » est utilisé par : {', '.join(users)}. "
                                "Retirez-le d'abord de ces bataillons.")
            return
        if QMessageBox.question(self, "Supprimer", f"Supprimer « {data['nom']} » ?") \
                == QMessageBox.Yes:
            self.store.delete(data["id"])
            self._refresh_list()
            self._on_new()

    def _on_save(self) -> None:
        name = self.name_edit.text().strip()
        if not name:
            QMessageBox.warning(self, "Nom manquant", "Donnez un nom à l'équipement.")
            return
        equipment_id = self.current_id or self.store.new_id(name)
        self.store.save({"id": equipment_id, "nom": name, "type": self.kind_combo.currentText(),
                         "famille": self.family_combo.currentData(),
                         "stats": {k: round(s.value() / FIELDS[k][3], 6)
                                   for k, s in self.spins.items()}})
        self._refresh_list(select=equipment_id)
