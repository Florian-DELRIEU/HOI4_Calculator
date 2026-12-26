"""Concepteur d'avions, de navires ou de chars : une seule fenêtre générique."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFormLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton, QScrollArea,
    QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from engine.aircombat import MISSIONS
from engine.designer import (AVIONS, CHARS, DOMAINS, NAVIRES, ROLE_NAMES, SHIP_CLASS_NAMES,
                             Design, default_design, slot_name)
from persistence.designs import DesignStore

TITLES = {AVIONS: "Concepteur d'avions", NAVIRES: "Concepteur de navires",
          CHARS: "Concepteur de chars"}
FRAME_LABELS = {AVIONS: "Cellule", NAVIRES: "Coque", CHARS: "Châssis"}

STAT_LABELS = {
    "air_attack": "Attaque aérienne", "air_defence": "Défense aérienne",
    "air_agility": "Agilité", "maximum_speed": "Vitesse (km/h)", "air_range": "Portée (km)",
    "air_superiority": "Supériorité aérienne", "air_ground_attack": "Attaque au sol",
    "air_bombing": "Bombardement stratégique", "naval_strike_attack": "Attaque navale",
    "naval_strike_targetting": "Ciblage naval", "surface_detection": "Détection de surface",
    "sub_detection": "Détection sous-marine", "night_penalty": "Malus de nuit",
    "weight": "Poids", "thrust": "Poussée", "reliability": "Fiabilité",
    "fuel_consumption": "Consommation de carburant", "build_cost_ic": "Coût (IC)",
    "lg_attack": "Canons légers : attaque", "lg_armor_piercing": "Canons légers : perforation",
    "hg_attack": "Canons lourds : attaque", "hg_armor_piercing": "Canons lourds : perforation",
    "torpedo_attack": "Torpilles", "sub_attack": "Charges de profondeur",
    "anti_air_attack": "DCA", "armor_value": "Blindage", "max_strength": "Points de vie",
    "naval_speed": "Vitesse (nœuds)", "naval_range": "Portée (km)",
    "surface_visibility": "Visibilité en surface", "sub_visibility": "Visibilité en plongée",
    "carrier_size": "Avions embarqués (×10)", "submarine_carrier_size": "Avions embarqués (×3)",
    "naval_light_gun_hit_chance_factor": "Toucher canons légers",
    "naval_heavy_gun_hit_chance_factor": "Toucher canons lourds",
    "naval_torpedo_hit_chance_factor": "Toucher torpilles",
    "naval_torpedo_damage_reduction_factor": "Réduction des dégâts de torpille",
    "naval_torpedo_enemy_critical_chance_factor": "Coups critiques de torpille subis",
    "naval_weather_penalty_factor": "Malus météo", "manpower": "Équipage",
    "soft_attack": "Attaque douce", "hard_attack": "Attaque dure", "ap_attack": "Perce-blindage",
    "defense": "Défense", "breakthrough": "Percée", "hardness": "Dureté",
    "entrenchment": "Retranchement", "fuel_capacity": "Réservoir", "recon": "Reconnaissance",
}
PERCENT_STATS = {"reliability", "hardness", "night_penalty"} | {
    k for k in STAT_LABELS if k.endswith("_factor")}


def format_stat(key: str, value: float) -> str:
    return f"{value * 100:.1f} %" if key in PERCENT_STATS else f"{value:.2f}".rstrip("0").rstrip(".")


class DesignerDialog(QDialog):
    def __init__(self, domain: str, store: DesignStore, parent=None):
        super().__init__(parent)
        self.domain, self.store = domain, store
        self.setWindowTitle(TITLES[domain])
        self.resize(1080, 700)
        self.slot_combos: dict[str, QComboBox] = {}
        self.upgrade_spins: dict[str, QSpinBox] = {}

        root = QHBoxLayout(self)
        left = QVBoxLayout()
        left.addWidget(QLabel("Conceptions enregistrées"))
        self.saved = QListWidget()
        self.saved.itemClicked.connect(self._on_saved_clicked)
        left.addWidget(self.saved, stretch=1)
        delete_btn = QPushButton("Supprimer")
        delete_btn.clicked.connect(self._on_delete)
        left.addWidget(delete_btn)
        root.addLayout(left, stretch=1)

        middle = QVBoxLayout()
        head = QFormLayout()
        self.name_edit = QLineEdit()
        head.addRow("Nom", self.name_edit)
        self.frame_combo = QComboBox()
        for frame, data in DOMAINS[domain]["cellules"].items():
            suffix = "" if data.get("generique") else f" ({data['annee']})"
            self.frame_combo.addItem(data["nom"] + suffix, frame)
        self.frame_combo.currentIndexChanged.connect(self._on_frame_changed)
        head.addRow(FRAME_LABELS[domain], self.frame_combo)
        self.role_combo = QComboBox()
        self.role_combo.currentIndexChanged.connect(self._on_role_changed)
        if domain == CHARS:
            head.addRow("Rôle", self.role_combo)
        middle.addLayout(head)
        self.slots_area = QScrollArea()
        self.slots_area.setWidgetResizable(True)
        middle.addWidget(self.slots_area, stretch=1)
        save_btn = QPushButton("Enregistrer")
        save_btn.clicked.connect(self._on_save)
        middle.addWidget(save_btn)
        root.addLayout(middle, stretch=2)

        right = QVBoxLayout()
        self.kind_label = QLabel()
        right.addWidget(self.kind_label)
        self.mission_combo = QComboBox()
        self.mission_combo.currentIndexChanged.connect(self._refresh_stats)
        if domain == AVIONS:
            right.addWidget(QLabel("Statistiques en mission"))
            right.addWidget(self.mission_combo)
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["Statistique", "Valeur"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        right.addWidget(self.table, stretch=1)
        self.problems = QLabel()
        self.problems.setWordWrap(True)
        self.problems.setStyleSheet("color: #d9822b;")
        right.addWidget(self.problems)
        root.addLayout(right, stretch=2)

        self.refresh_saved()
        self.set_design(default_design(domain, self.frame_combo.itemData(0)))

    # ------------------------------------------------------------ données

    def refresh_saved(self) -> None:
        self.saved.clear()
        for design in self.store.list_designs(self.domain):
            item = QListWidgetItem(design.name)
            item.setData(Qt.UserRole, design)
            self.saved.addItem(item)

    def set_design(self, design: Design) -> None:
        self.design = design
        self.name_edit.setText(design.name)
        self.frame_combo.blockSignals(True)
        self.frame_combo.setCurrentIndex(self.frame_combo.findData(design.frame))
        self.frame_combo.blockSignals(False)
        self.role_combo.blockSignals(True)
        self.role_combo.clear()
        for role in design.roles():
            self.role_combo.addItem(ROLE_NAMES[role], role)
        self.role_combo.setCurrentIndex(max(self.role_combo.findData(design.kind), 0))
        self.role_combo.blockSignals(False)
        self._build_slots()
        self._refresh()

    def _build_slots(self) -> None:
        self.slot_combos, self.upgrade_spins = {}, {}
        page = QWidget()
        layout = QVBoxLayout(page)
        box = QGroupBox("Modules")
        form = QFormLayout(box)
        for slot, info in self.design.frame_data["slots"].items():
            combo = QComboBox()
            combo.currentIndexChanged.connect(lambda _, s=slot: self._on_module_changed(s))
            self.slot_combos[slot] = combo
            form.addRow(slot_name(slot) + (" *" if info["requis"] else ""), combo)
        layout.addWidget(box)
        upgrades = self.design.frame_data["ameliorations"]
        # les coques du concepteur ne s'améliorent que par leurs modules
        if self.domain == NAVIRES and not self.design.frame_data.get("generique"):
            upgrades = []
        if upgrades:
            box = QGroupBox("Améliorations (niveau)")
            form = QFormLayout(box)
            for uid in upgrades:
                data = self.design.data["ameliorations"][uid]
                spin = QSpinBox()
                spin.setRange(0, int(data["max"]))
                spin.setValue(self.design.upgrades.get(uid, 0))
                spin.valueChanged.connect(lambda v, u=uid: self._on_upgrade_changed(u, v))
                self.upgrade_spins[uid] = spin
                form.addRow(data["nom"], spin)
            layout.addWidget(box)
        layout.addStretch(1)
        self.slots_area.setWidget(page)
        self._refresh_slots()

    def _refresh_slots(self) -> None:
        """Remplit chaque liste avec les modules permis (certains en ouvrent d'autres)."""
        for slot, combo in self.slot_combos.items():
            combo.blockSignals(True)
            combo.clear()
            combo.addItem("— Vide —", "")
            allowed = self.design.allowed_modules(slot)
            for mid in allowed:
                combo.addItem(self.design.data["modules"][mid]["nom"], mid)
            current = self.design.modules.get(slot, "")
            if current and current not in allowed:
                name = self.design.data["modules"].get(current, {}).get("nom", current)
                combo.addItem(f"⚠ {name}", current)
            combo.setCurrentIndex(max(combo.findData(current), 0))
            combo.blockSignals(False)

    # -------------------------------------------------------- événements

    def _on_frame_changed(self) -> None:
        self.set_design(default_design(self.domain, self.frame_combo.currentData()))

    def _on_role_changed(self) -> None:
        self.design.role = self.role_combo.currentData() or ""
        self._refresh()

    def _on_module_changed(self, slot: str) -> None:
        self.design.modules[slot] = self.slot_combos[slot].currentData() or ""
        self._refresh_slots()
        self._refresh()

    def _on_upgrade_changed(self, upgrade: str, level: int) -> None:
        self.design.upgrades[upgrade] = level
        self._refresh()

    def _refresh(self) -> None:
        kind = self.design.kind
        self.kind_label.setText("<b>" + ROLE_NAMES.get(kind, SHIP_CLASS_NAMES.get(kind, kind))
                                + "</b>")
        current = self.mission_combo.currentData()
        self.mission_combo.blockSignals(True)
        self.mission_combo.clear()
        self.mission_combo.addItem("Au repos", None)
        for mission in self.design.missions() if self.domain == AVIONS else ():
            if mission in MISSIONS:
                self.mission_combo.addItem(MISSIONS[mission], mission)
        self.mission_combo.setCurrentIndex(max(self.mission_combo.findData(current), 0))
        self.mission_combo.blockSignals(False)
        found = [] if self.design.frame_data.get("generique") else self.design.problems()
        self.problems.setText("\n".join(f"⚠ {p}" for p in found))
        self._refresh_stats()

    def _refresh_stats(self) -> None:
        stats = self.design.stats(self.mission_combo.currentData())
        rows = [(label, format_stat(key, stats[key])) for key, label in STAT_LABELS.items()
                if stats.get(key)]
        self.table.setRowCount(len(rows))
        for i, row in enumerate(rows):
            for j, text in enumerate(row):
                self.table.setItem(i, j, QTableWidgetItem(text))

    def _on_saved_clicked(self, item: QListWidgetItem) -> None:
        self.set_design(Design.from_dict(item.data(Qt.UserRole).to_dict()))

    def _on_save(self) -> None:
        name = self.name_edit.text().strip()
        if not name:
            QMessageBox.information(self, "Nom manquant", "Donnez un nom à la conception.")
            return
        self.design.name = name
        self.store.save(self.design)
        self.refresh_saved()

    def _on_delete(self) -> None:
        item = self.saved.currentItem()
        if item is not None:
            self.store.delete(self.domain, item.data(Qt.UserRole).name)
            self.refresh_saved()
