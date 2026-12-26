"""Éditeur d'avions aux stats écrites à la main, sans concepteur."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFormLayout, QGroupBox,
                               QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QMessageBox, QPushButton, QVBoxLayout)

from engine.air import PLANES
from engine.aircombat import MISSIONS, ROLE_MISSIONS
from engine.designer import ROLE_NAMES
from gui.designer_dialog import STAT_LABELS
from gui.form_tools import number, searchable
from persistence.planes import PlaneStore

STATS = ("air_attack", "air_defence", "air_agility", "maximum_speed", "air_range",
         "air_superiority", "air_ground_attack", "air_bombing", "naval_strike_attack",
         "naval_strike_targetting", "surface_detection", "sub_detection", "reliability",
         "fuel_consumption", "build_cost_ic")
PERCENT = {"reliability"}


class PlaneEditor(QDialog):
    def __init__(self, store: PlaneStore, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Éditeur d'avions (stats manuelles)")
        self.resize(860, 680)
        self.store = store
        self._base: dict = {}
        root = QHBoxLayout(self)

        left = QVBoxLayout()
        left.addWidget(QLabel("Mes avions"))
        self.list_widget = QListWidget()
        self.list_widget.currentItemChanged.connect(self._on_select)
        left.addWidget(self.list_widget, stretch=1)
        for label, slot in (("Nouveau", self._on_new), ("Supprimer", self._on_delete)):
            button = QPushButton(label)
            button.clicked.connect(slot)
            left.addWidget(button)
        left.addWidget(QLabel("Avions du jeu"))
        self.game_combo = searchable(QComboBox())
        for plane_id, data in PLANES.items():
            self.game_combo.addItem(data["nom"], plane_id)
        left.addWidget(self.game_combo)
        copy_btn = QPushButton("Partir d'un avion du jeu")
        copy_btn.clicked.connect(self._on_copy)
        left.addWidget(copy_btn)
        root.addLayout(left, stretch=1)

        right = QVBoxLayout()
        form = QFormLayout()
        self.name_edit = QLineEdit()
        form.addRow("Nom", self.name_edit)
        self.role_combo = QComboBox()
        for role in ROLE_MISSIONS:
            self.role_combo.addItem(ROLE_NAMES[role], role)
        self.role_combo.setToolTip("Choisit les bonus de doctrine qui s'appliquent.")
        self.role_combo.activated.connect(self._on_role)
        form.addRow("Rôle", self.role_combo)
        self.carrier_check = QCheckBox("Embarqué sur porte-avions")
        form.addRow(self.carrier_check)
        self.spins = {}
        for key in STATS:
            self.spins[key] = number(0, 100000, 3, suffix=" %" if key in PERCENT else "")
            form.addRow(STAT_LABELS[key], self.spins[key])
        right.addLayout(form)
        box = QGroupBox("Missions autorisées")
        missions = QVBoxLayout(box)
        self.mission_checks = {}
        for key, label in MISSIONS.items():
            self.mission_checks[key] = QCheckBox(label)
            missions.addWidget(self.mission_checks[key])
        missions.addStretch(1)
        columns = QHBoxLayout()
        columns.addLayout(right, stretch=2)
        columns.addWidget(box, stretch=1)
        outer = QVBoxLayout()
        outer.addLayout(columns)
        outer.addStretch(1)
        save_btn = QPushButton("Enregistrer l'avion")
        save_btn.clicked.connect(self._on_save)
        outer.addWidget(save_btn)
        root.addLayout(outer, stretch=3)
        self._refresh_list()
        self._on_new()

    def _refresh_list(self, select: str | None = None) -> None:
        self.list_widget.clear()
        for plane in self.store.list_planes():
            item = QListWidgetItem(plane["nom"])
            item.setData(Qt.UserRole, plane)
            self.list_widget.addItem(item)
            if plane["nom"] == select:
                self.list_widget.setCurrentItem(item)

    def _show(self, plane: dict) -> None:
        self._base = plane
        self.name_edit.setText(plane["nom"])
        self.role_combo.setCurrentIndex(max(self.role_combo.findData(plane["role"]), 0))
        self.carrier_check.setChecked(bool(plane.get("carrier")))
        for key, spin in self.spins.items():
            spin.setValue(plane.get(key, 0) * (100 if key in PERCENT else 1))
        self._check_missions(plane.get("missions", ROLE_MISSIONS[plane["role"]]))

    def _check_missions(self, allowed) -> None:
        for key, check in self.mission_checks.items():
            check.setChecked(key in allowed)

    def _on_role(self) -> None:
        self._check_missions(ROLE_MISSIONS[self.role_combo.currentData()])

    def _on_select(self, item, _previous=None) -> None:
        if item is not None:
            self._show(item.data(Qt.UserRole))

    def _on_new(self) -> None:
        self.list_widget.setCurrentItem(None)
        self._show({"nom": "Nouvel avion", "role": "fighter", "reliability": 0.8})

    def _on_copy(self) -> None:
        plane = PLANES.get(self.game_combo.currentData())
        if plane:
            self.list_widget.setCurrentItem(None)
            self._show({**plane, "nom": f"{plane['nom']} (copie)"})

    def _on_delete(self) -> None:
        item = self.list_widget.currentItem()
        if item is not None and QMessageBox.question(
                self, "Supprimer", f"Supprimer « {item.text()} » ?") == QMessageBox.Yes:
            self.store.delete(item.text())
            self._refresh_list()
            self._on_new()

    def plane(self) -> dict:
        """Avion décrit par le formulaire."""
        stats = {key: round(spin.value() / (100 if key in PERCENT else 1), 6)
                 for key, spin in self.spins.items()}
        return {**{k: v for k, v in self._base.items() if k != "id"}, **stats,
                "nom": self.name_edit.text().strip(), "role": self.role_combo.currentData(),
                "carrier": self.carrier_check.isChecked(),
                "missions": [k for k, c in self.mission_checks.items() if c.isChecked()]}

    def _on_save(self) -> None:
        plane = self.plane()
        if not plane["nom"] or not plane["missions"]:
            QMessageBox.warning(self, "Avion incomplet",
                                "Donnez un nom et au moins une mission à l'avion.")
            return
        item = self.list_widget.currentItem()
        renamed = item.text() if item is not None and item.text() != plane["nom"] else None
        if (item is None or renamed) and plane["nom"] in {p["nom"] for p in self.store.list_planes()} \
                and QMessageBox.question(self, "Remplacer", f"« {plane['nom']} » existe déjà. "
                                         "Le remplacer ?") != QMessageBox.Yes:
            return
        if renamed:
            self.store.delete(renamed)
        self.store.save(plane)
        self._refresh_list(select=plane["nom"])
