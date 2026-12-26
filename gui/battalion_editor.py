"""Éditeur de bataillons personnalisés.

Permet de créer/modifier/supprimer des bataillons (et compagnies de soutien)
personnalisés, persistés dans ``saves/battalions_custom.json`` et fusionnés
avec les bataillons officiels. Ils deviennent aussitôt disponibles dans
l'éditeur de division.

Deux modes : stats saisies à la main, ou calculées comme en jeu depuis les
équipements choisis (la quantité compte pour le coût et les pertes seulement)."""
from __future__ import annotations

import re
from dataclasses import replace

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFormLayout, QGroupBox, QHBoxLayout,
    QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton,
    QScrollArea, QVBoxLayout, QWidget,
)

from engine import composition
from engine.composition import BattalionDef
from gui.air_tab import RowTable
from gui.equipment_editor import EquipmentEditor
from gui.form_tools import number, searchable
from persistence.battalions import CustomBattalionStore

# Champs numériques éditables : (attribut, libellé, min, max, pas, décimales)
NUM_FIELDS = [
    ("width", "Largeur de combat", 0, 200, 1, 1),
    ("hp", "PV", 0, 1000, 0.1, 2),
    ("org", "Organisation", 0, 300, 1, 1),
    ("soft", "Attaque douce", 0, 1000, 0.1, 2),
    ("hard", "Attaque dure", 0, 1000, 0.1, 2),
    ("air", "Attaque aérienne", 0, 1000, 0.1, 2),
    ("defense", "Défense", 0, 1000, 0.1, 2),
    ("breakthrough", "Percée", 0, 1000, 0.1, 2),
    ("armor", "Blindage", 0, 1000, 1, 1),
    ("piercing", "Perce-blindage", 0, 1000, 0.1, 2),
    ("hardness", "Dureté (0 à 1)", 0, 1, 0.05, 3),
    ("speed", "Vitesse (km/h)", 0, 50, 0.1, 1),
    ("recon", "Reconnaissance", 0, 10, 0.1, 2),
    ("initiative", "Initiative", 0, 1, 0.01, 3),
    ("manpower", "Effectif (hommes)", 0, 100000, 10, 0),
    ("supply_use", "Ravitaillement par jour", 0, 100, 0.01, 3),
]
# Stats tirées de l'équipement en mode calculé, avec un bonus propre au bataillon
COMPUTED = ("soft", "hard", "air", "defense", "breakthrough", "armor", "piercing", "hardness",
            "speed")
MANUAL, FROM_EQUIPMENT = 0, 1

GROUPS = ["infantry", "special_forces", "marine_infantry", "mobile", "airborne_infantry",
          "light_bat", "armor", "militia", "airmobile", "combat_support", "soutien",
          "regimentaire"]


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    return f"custom_{slug}" if slug else "custom_bataillon"


class BattalionEditor(QDialog):
    def __init__(self, store: CustomBattalionStore | None = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Éditeur de bataillons personnalisés")
        self.resize(1080, 760)
        self.store = store or CustomBattalionStore()
        self.current_id: str | None = None
        # Unité chargée dans le formulaire : ses données du jeu (catégories,
        # effets des compagnies, terrain…) sont conservées à l'enregistrement.
        self._base: BattalionDef | None = None

        root = QHBoxLayout(self)

        # ------------------------------------------------------ liste gauche
        left = QVBoxLayout()
        left.addWidget(QLabel("Bataillons personnalisés :"))
        self.list_widget = QListWidget()
        self.list_widget.currentItemChanged.connect(self._on_select)
        left.addWidget(self.list_widget, stretch=1)
        new_btn = QPushButton("Nouveau")
        new_btn.clicked.connect(self._on_new)
        del_btn = QPushButton("Supprimer")
        del_btn.clicked.connect(self._on_delete)
        left.addWidget(new_btn)
        left.addWidget(del_btn)
        left.addWidget(QLabel("Bataillons officiels (modèle) :"))
        self.official_combo = QComboBox()
        for bid, b in sorted(composition._OFFICIAL.items(),
                             key=lambda kv: (kv[1].group, kv[1].nom)):
            self.official_combo.addItem(f"[{b.group}] {b.nom}", bid)
        copy_btn = QPushButton("Pré-remplir depuis cet officiel")
        copy_btn.clicked.connect(self._on_copy_official)
        left.addWidget(self.official_combo)
        left.addWidget(copy_btn)
        root.addLayout(left, stretch=1)

        # -------------------------------------------------- formulaire droit
        page = QWidget()
        form = QFormLayout(page)
        self.name_edit = QLineEdit()
        form.addRow("Nom", self.name_edit)
        self.group_combo = QComboBox()
        self.group_combo.addItems(GROUPS)
        form.addRow("Groupe", self.group_combo)
        self.line_check = QCheckBox("Bataillon de ligne (décoché = compagnie de soutien)")
        self.line_check.setChecked(True)
        form.addRow(self.line_check)
        self.artillery_check = QCheckBox("Compte comme artillerie (déclencheurs de tactiques)")
        form.addRow(self.artillery_check)

        self.mode_combo = QComboBox()
        self.mode_combo.addItems(["Stats manuelles", "Calculé depuis l'équipement"])
        self.mode_combo.currentIndexChanged.connect(self._on_mode)
        form.addRow("Mode", self.mode_combo)
        self.equipment_box = self._build_equipment_box()
        form.addRow(self.equipment_box)

        self.spins: dict[str, QDoubleSpinBox] = {}
        self.bonus_spins: dict[str, QDoubleSpinBox] = {}
        for attr, label, lo, hi, step, dec in NUM_FIELDS:
            spin = QDoubleSpinBox()
            spin.setRange(lo, hi)
            spin.setSingleStep(step)
            spin.setDecimals(dec)
            self.spins[attr] = spin
            if attr not in COMPUTED:
                form.addRow(label, spin)
                continue
            bonus = number(-100, 1000, 2, 5, " %")
            bonus.setPrefix("bonus du bataillon : ")
            bonus.valueChanged.connect(self._show_result)
            self.bonus_spins[attr] = bonus
            row = QHBoxLayout()
            row.addWidget(spin, stretch=1)
            row.addWidget(bonus, stretch=1)
            form.addRow(label, row)

        self.special_edit = QLineEdit()
        self.special_edit.setPlaceholderText("Effet spécial (texte, immersion)")
        form.addRow("Effet spécial", self.special_edit)

        right = QVBoxLayout()
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setWidget(page)
        right.addWidget(area, stretch=1)
        save_btn = QPushButton("Enregistrer le bataillon personnalisé")
        save_btn.clicked.connect(self._on_save)
        right.addWidget(save_btn)
        root.addLayout(right, stretch=2)

        self._refresh_list()
        self._on_mode()

    def _build_equipment_box(self) -> QGroupBox:
        box = QGroupBox("Équipement du bataillon")
        layout = QVBoxLayout(box)
        self.need_table = RowTable((("Équipement", 0), ("Quantité", 110)))
        self.need_table.setMinimumHeight(150)
        layout.addWidget(self.need_table)
        buttons = QHBoxLayout()
        for label, slot in (("Ajouter", lambda: self._add_need()),
                            ("Retirer", self._remove_need),
                            ("Mes équipements…", self._open_equipment)):
            button = QPushButton(label)
            button.clicked.connect(slot)
            buttons.addWidget(button)
        layout.addLayout(buttons)
        form = QFormLayout()
        self.transport_combo = QComboBox()
        self.transport_combo.setToolTip("Le transport donne sa vitesse au bataillon.")
        self.transport_combo.currentIndexChanged.connect(self._show_result)
        form.addRow("Transport", self.transport_combo)
        self.fuel_spin = number(-100, 1000, 2, 5, " %")
        self.fuel_spin.valueChanged.connect(self._show_result)
        form.addRow("Bonus de consommation de carburant", self.fuel_spin)
        self.preview_combo = QComboBox()
        for gid, generation in composition.EQUIPMENT_GENERATIONS.items():
            self.preview_combo.addItem(generation["nom"], gid)
        self.preview_combo.setToolTip(
            "Les équipements « modèle de l'année » suivent l'équipement choisi pour la division.")
        self.preview_combo.currentIndexChanged.connect(self._show_result)
        form.addRow("Aperçu avec", self.preview_combo)
        layout.addLayout(form)
        self.result_label = QLabel()
        self.result_label.setWordWrap(True)
        layout.addWidget(self.result_label)
        return box

    # --------------------------------------------------- mode « calculé »

    def _computed(self) -> bool:
        return self.mode_combo.currentIndex() == FROM_EQUIPMENT

    def _on_mode(self) -> None:
        computed = self._computed()
        self.equipment_box.setVisible(computed)
        for attr, bonus in self.bonus_spins.items():
            bonus.setVisible(computed)
            self.spins[attr].setReadOnly(computed)
            self.spins[attr].setButtonSymbols(
                QDoubleSpinBox.NoButtons if computed else QDoubleSpinBox.UpDownArrows)
        self._show_result()

    def _add_need(self, equipment: str | None = None, quantity: float = 1) -> None:
        row = self.need_table.rowCount()
        self.need_table.insertRow(row)
        combo = searchable(QComboBox())
        for label, equipment_id in composition.equipment_choices():
            combo.addItem(label, equipment_id)
        combo.setCurrentIndex(max(combo.findData(equipment), 0))
        combo.currentIndexChanged.connect(self._needs_changed)
        spin = number(0, 100000, 0)
        spin.setValue(quantity)
        spin.valueChanged.connect(self._show_result)
        self.need_table.setCellWidget(row, 0, combo)
        self.need_table.setCellWidget(row, 1, spin)
        self._needs_changed()

    def _remove_need(self) -> None:
        self.need_table.remove_selected()
        self._needs_changed()

    def _need(self) -> dict[str, float]:
        """Équipements choisis ; deux lignes identiques s'additionnent."""
        need: dict[str, float] = {}
        for row in range(self.need_table.rowCount()):
            equipment = self.need_table.cellWidget(row, 0).currentData()
            need[equipment] = need.get(equipment, 0) + self.need_table.cellWidget(row, 1).value()
        return need

    def _set_needs(self, need: dict[str, float], transport: str) -> None:
        self.need_table.setRowCount(0)
        for equipment, quantity in need.items():
            if equipment in composition.EQUIPMENT_TABLE:
                self._add_need(equipment, quantity)
        self._needs_changed()
        self.transport_combo.setCurrentIndex(max(self.transport_combo.findData(transport), 0))

    def _needs_changed(self) -> None:
        current = self.transport_combo.currentData()
        self.transport_combo.blockSignals(True)
        self.transport_combo.clear()
        self.transport_combo.addItem("Aucun : vitesse de l'équipement le plus lent", "")
        for equipment in self._need():
            self.transport_combo.addItem(composition.equipment_name(equipment), equipment)
        self.transport_combo.setCurrentIndex(max(self.transport_combo.findData(current), 0))
        self.transport_combo.blockSignals(False)
        self._show_result()

    def _modifiers(self) -> dict[str, float]:
        modifiers = {a: round(s.value() / 100, 6) for a, s in self.bonus_spins.items()
                     if s.value()}
        if self.fuel_spin.value():
            modifiers["fuel_mult"] = round(1 + self.fuel_spin.value() / 100, 6)
        return modifiers

    def _show_result(self) -> None:
        """Stats du bataillon calculées depuis le formulaire, à chaque changement."""
        if not self._computed():
            return
        unit = composition.with_equipment(
            composition.computed_unit(self._battalion("apercu", "")),
            self.preview_combo.currentData())
        for attr in COMPUTED:
            self.spins[attr].setValue(getattr(unit, attr))
        self.result_label.setText(
            f"Coût : {unit.ic_cost:g} IC — carburant : {unit.fuel_use:g} par heure. "
            "La quantité compte pour le coût et les pertes, pas pour l'attaque (règle du jeu).")

    def _open_equipment(self) -> None:
        need, transport = self._need(), self.transport_combo.currentData()
        EquipmentEditor(self).exec()
        self._set_needs(need, transport)

    # ------------------------------------------------------------- helpers

    def _refresh_list(self, select: str | None = None) -> None:
        self.list_widget.clear()
        for b in self.store.list_custom():
            item = QListWidgetItem(f"[{b.group}] {b.nom}")
            item.setData(Qt.UserRole, b)
            self.list_widget.addItem(item)
            if select and b.id == select:
                self.list_widget.setCurrentItem(item)

    def _load_form(self, b: BattalionDef) -> None:
        self.current_id = b.id if b.custom else None
        self._base = b
        self.name_edit.setText(b.nom)
        idx = self.group_combo.findText(b.group)
        self.group_combo.setCurrentIndex(max(idx, 0))
        self.line_check.setChecked(b.line)
        self.artillery_check.setChecked(b.artillery)
        for attr, spin in self.spins.items():
            spin.setValue(getattr(b, attr))
        self.special_edit.setText(b.special)
        for attr, spin in self.bonus_spins.items():
            spin.setValue(b.modifiers.get(attr, 0.0) * 100)
        self.fuel_spin.setValue((b.modifiers.get("fuel_mult", 1.0) - 1) * 100)
        self._set_needs(b.need, b.transport)
        if b.custom:
            self.mode_combo.setCurrentIndex(FROM_EQUIPMENT if b.computed else MANUAL)

    # ------------------------------------------------------------- slots

    def _on_select(self, item, _prev=None) -> None:
        if item is not None:
            self._load_form(item.data(Qt.UserRole))

    def _on_new(self) -> None:
        self.current_id = None
        self._base = None
        self.name_edit.setText("Nouveau bataillon")
        self.group_combo.setCurrentIndex(0)
        self.line_check.setChecked(True)
        self.artillery_check.setChecked(False)
        for spin in (*self.spins.values(), *self.bonus_spins.values(), self.fuel_spin):
            spin.setValue(0)
        self._set_needs({}, "")
        self.special_edit.clear()

    def _on_copy_official(self) -> None:
        bid = self.official_combo.currentData()
        b = composition._OFFICIAL.get(bid)
        if b is not None:
            self._load_form(b)
            self.current_id = None   # on crée un nouveau, pas d'édition
            self.name_edit.setText(f"{b.nom} (copie)")

    def _on_delete(self) -> None:
        item = self.list_widget.currentItem()
        if item is None:
            return
        b = item.data(Qt.UserRole)
        if QMessageBox.question(self, "Supprimer",
                                f"Supprimer le bataillon « {b.nom} » ?") == QMessageBox.Yes:
            self.store.delete(b.id)
            self._on_new()
            self._refresh_list()

    def _on_save(self) -> None:
        name = self.name_edit.text().strip()
        if not name:
            QMessageBox.warning(self, "Nom manquant", "Donnez un nom au bataillon.")
            return
        battalion_id = self.current_id or _slugify(name)
        # Évite d'écraser un bataillon officiel par mégarde
        if self.current_id is None and battalion_id in composition._OFFICIAL:
            battalion_id += "_perso"
        if self._computed() and not self._need():
            QMessageBox.warning(self, "Équipement manquant",
                                "Ajoutez au moins un équipement au bataillon.")
            return
        self.store.upsert(self._battalion(battalion_id, name))
        self.current_id = battalion_id
        self._refresh_list(select=battalion_id)
        QMessageBox.information(self, "Enregistré",
                               f"Bataillon « {name} » enregistré et disponible "
                               f"dans l'éditeur de division.")

    def _battalion(self, battalion_id: str, name: str) -> BattalionDef:
        """Bataillon décrit par le formulaire."""
        values = {attr: spin.value() for attr, spin in self.spins.items()}
        group = self.group_combo.currentText()
        fields = dict(
            id=battalion_id,
            nom=name,
            group=group,
            line=self.line_check.isChecked(),
            artillery=self.artillery_check.isChecked(),
            special=self.special_edit.text().strip(),
            custom=True,
            computed=self._computed(),
            **values,
        )
        if self._computed():
            fields.update(need=self._need(), transport=self.transport_combo.currentData(),
                          modifiers=self._modifiers())
        base = self._base
        if base is not None:
            if not self._computed():
                # stats saisies à la main : l'équipement d'origine ne s'applique plus
                fields.update(need={}, transport="", modifiers={}, jeu="")
            if group != base.group or fields["line"] != base.line:
                fields["categorie_colonne"] = composition._DEFAULT_COLUMN.get(group, "")
            return replace(base, **fields)
        fields["categorie_colonne"] = composition._DEFAULT_COLUMN.get(group, "")
        return BattalionDef(**fields)
