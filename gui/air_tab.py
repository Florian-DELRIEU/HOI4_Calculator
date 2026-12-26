"""Onglet Aérien : combat dans une région aérienne."""
from __future__ import annotations

from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDoubleSpinBox, QFormLayout, QGroupBox, QHBoxLayout,
    QHeaderView, QLabel, QListWidget, QMessageBox, QPushButton, QSpinBox, QSplitter,
    QTableWidget, QVBoxLayout, QWidget,
)

from engine import aircombat as ac
from engine.designer import AVIONS
from engine.effects import AIR, DoctrineChoice
from engine.gamedata import REGION_WEATHER
from engine.settings import SETTINGS
from gui.designer_dialog import DesignerDialog, searchable
from gui.doctrine_dialog import DoctrineDialog, doctrine_label
from gui.plane_editor import PlaneEditor
from gui.scenario_bar import ScenarioBar
from persistence.designs import DesignStore, plane_choices, resolve_plane, saved_plane
from persistence.scenarios import ScenarioStore

DEFAULT_FIGHTER = "MR_Fighter3"          # multirôle de 1995, courant au départ de 2000
COLUMNS = (("Avion", 0), ("Nombre", 76), ("Mission", 160), ("Expérience", 104),
           ("Efficacité", 72), ("Pertes", 52))


def percent_spin(value: float, maximum: float = 100.0) -> QDoubleSpinBox:
    spin = QDoubleSpinBox()
    spin.setRange(0.0, maximum)
    spin.setDecimals(0)
    spin.setSuffix(" %")
    spin.setValue(value)
    return spin


def fill_models(combo: QComboBox, choices: list[tuple[str, dict]], reference: dict) -> None:
    """Remplit une liste de modèles en gardant la référence choisie."""
    combo.blockSignals(True)
    combo.clear()
    for label, ref in choices:
        combo.addItem(label, ref)
    index = next((i for i, (_, ref) in enumerate(choices) if ref == reference), -1)
    saved = saved_plane(reference)
    if index < 0 and saved:          # conception modifiée ou supprimée depuis
        combo.addItem(f"★ {saved['nom']} (scénario)", reference)
        index = combo.count() - 1
    combo.setCurrentIndex(max(index, 0))
    combo.blockSignals(False)


class RowTable(QTableWidget):
    """Tableau dont chaque ligne porte ses propres champs."""

    def __init__(self, columns: tuple[tuple[str, int], ...], parent=None):
        super().__init__(0, len(columns), parent)
        self.setHorizontalHeaderLabels([name for name, _ in columns])
        self.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        for index, (_, width) in enumerate(columns):
            if index:
                self.setColumnWidth(index, width)
        self.verticalHeader().setVisible(False)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)

    def remove_selected(self) -> None:
        for row in sorted({i.row() for i in self.selectedIndexes()} or
                          ({self.rowCount() - 1} if self.rowCount() else set()), reverse=True):
            self.removeRow(row)


class WingTable(RowTable):
    """Escadres d'un camp ; une ligne par escadre."""

    def __init__(self, store: DesignStore, missions=tuple(ac.MISSIONS), parent=None):
        super().__init__(COLUMNS, parent)
        self.store, self.missions = store, missions

    def add_wing(self, data: dict | None = None) -> None:
        data = data or {}
        row = self.rowCount()
        self.insertRow(row)
        model = searchable(QComboBox())
        fill_models(model, plane_choices(self.store),
                    data.get("modele") or {"avion": DEFAULT_FIGHTER})
        count = QSpinBox()
        count.setRange(0, 20000)
        count.setSingleStep(12)
        count.setValue(data.get("nombre", 48))
        mission = QComboBox()
        level = QComboBox()
        level.addItems(ac.EXPERIENCE_LEVELS)
        level.setCurrentIndex(data.get("experience", 1))
        widgets = (model, count, mission, level,
                   percent_spin(data.get("efficacite", 100)), QLabel("0"))
        for column, widget in enumerate(widgets):
            self.setCellWidget(row, column, widget)
        self._fill_missions(model, mission, data.get("mission"))
        model.currentIndexChanged.connect(lambda: self._fill_missions(model, mission))

    def _fill_missions(self, model: QComboBox, mission: QComboBox, wanted=None) -> None:
        wanted = wanted or mission.currentData()
        mission.clear()
        for key in resolve_plane(model.currentData()).missions():
            if key in self.missions:
                mission.addItem(ac.MISSIONS[key], key)
        mission.setCurrentIndex(max(mission.findData(wanted), 0))

    def refresh_models(self) -> None:
        for row in range(self.rowCount()):
            combo = self.cellWidget(row, 0)
            fill_models(combo, plane_choices(self.store), combo.currentData())

    def to_list(self) -> list[dict]:
        cell = self.cellWidget
        return [{"modele": cell(r, 0).currentData(), "nombre": cell(r, 1).value(),
                 "mission": cell(r, 2).currentData(), "experience": cell(r, 3).currentIndex(),
                 "efficacite": cell(r, 4).value()} for r in range(self.rowCount())]

    def set_list(self, wings: list[dict]) -> None:
        self.setRowCount(0)
        for data in wings:
            self.add_wing(data)

    def wings(self) -> list[ac.Wing]:
        """Une escadre par ligne, dans le même ordre."""
        return [ac.Wing(resolve_plane(d["modele"]), d["nombre"] if d["mission"] else 0,
                        d["mission"] or "", d["experience"], d["efficacite"] / 100)
                for d in self.to_list()]

    def show_losses(self, wings: list[ac.Wing]) -> None:
        for row, wing in enumerate(wings):
            self.cellWidget(row, 5).setText(str(wing.lost))


class AirSidePanel(QGroupBox):
    def __init__(self, title: str, store: DesignStore, parent=None):
        super().__init__(title, parent)
        layout = QVBoxLayout(self)
        self.table = WingTable(store)
        layout.addWidget(self.table, stretch=1)
        buttons = QHBoxLayout()
        add_btn = QPushButton("Ajouter une escadre")
        add_btn.clicked.connect(lambda: self.table.add_wing())
        buttons.addWidget(add_btn)
        remove_btn = QPushButton("Retirer")
        remove_btn.clicked.connect(self.table.remove_selected)
        buttons.addWidget(remove_btn)
        layout.addLayout(buttons)
        form = QFormLayout()
        self.radar = percent_spin(0)
        form.addRow("Couverture radar", self.radar)
        self.occupation = percent_spin(100)
        form.addRow("Région contrôlée", self.occupation)
        self.state_aa = QDoubleSpinBox()
        self.state_aa.setRange(0, 5)
        self.state_aa.setToolTip("Niveau moyen de DCA des États : touche les bombardiers "
                                 "stratégiques, les frappes sur port et logistiques.")
        form.addRow("DCA des États (niveau)", self.state_aa)
        self.doctrine = DoctrineChoice()
        self.doctrine_btn = QPushButton()
        self.doctrine_btn.clicked.connect(self._edit_doctrine)
        form.addRow("Doctrine aérienne", self.doctrine_btn)
        self._show_doctrine()
        layout.addLayout(form)

    def _edit_doctrine(self) -> None:
        dialog = DoctrineDialog("Doctrine aérienne", {AIR: self.doctrine}, self)
        if dialog.exec():
            self.doctrine = dialog.choices()[AIR]
            self._show_doctrine()

    def _show_doctrine(self) -> None:
        self.doctrine_btn.setText(doctrine_label(self.doctrine))

    def side(self) -> ac.AirSide:
        return ac.AirSide(self.table.wings(), self.radar.value() / 100,
                          self.occupation.value() / 100, self.state_aa.value(),
                          self.doctrine.effects())

    def to_dict(self) -> dict:
        return {"escadres": self.table.to_list(), "radar": self.radar.value(),
                "occupation": self.occupation.value(), "dca": self.state_aa.value(),
                "doctrine": self.doctrine.to_dict()}

    def from_dict(self, data: dict) -> None:
        self.table.set_list(data.get("escadres", []))
        self.radar.setValue(data.get("radar", 0))
        self.occupation.setValue(data.get("occupation", 100))
        self.state_aa.setValue(data.get("dca", 0))
        self.doctrine = DoctrineChoice.from_dict(data.get("doctrine"))
        self._show_doctrine()


class AirTab(QWidget):
    LABELS = ("Camp A", "Camp B")

    def __init__(self, design_store: DesignStore, scenarios: ScenarioStore | None = None,
                 parent=None):
        super().__init__(parent)
        self.design_store = design_store
        root = QVBoxLayout(self)
        top = QHBoxLayout()
        designer_btn = QPushButton("Concepteur d'avions…")
        designer_btn.clicked.connect(self._open_designer)
        top.addWidget(designer_btn)
        planes_btn = QPushButton("Avions aux stats manuelles…")
        planes_btn.clicked.connect(self._open_planes)
        top.addWidget(planes_btn)
        top.addWidget(ScenarioBar(scenarios or ScenarioStore("aerien"),
                                  self.to_dict, self.from_dict))
        top.addStretch(1)
        root.addLayout(top)

        splitter = QSplitter()
        self.panels = [AirSidePanel(label, design_store) for label in self.LABELS]
        for panel in self.panels:
            splitter.addWidget(panel)
        root.addWidget(splitter, stretch=2)

        controls = QHBoxLayout()
        controls.addWidget(QLabel("Météo"))
        self.weather = QComboBox()
        for wid, data in REGION_WEATHER.items():
            if wid != "night":
                self.weather.addItem(data["nom"], wid)
        controls.addWidget(self.weather)
        controls.addWidget(QLabel("Durée"))
        self.days = QSpinBox()
        self.days.setRange(1, 365)
        self.days.setSuffix(" jour(s)")
        self.days.setValue(7)
        controls.addWidget(self.days)
        run_btn = QPushButton("Simuler")
        run_btn.clicked.connect(self.run)
        controls.addWidget(run_btn)
        controls.addStretch(1)
        root.addLayout(controls)
        self.log = QListWidget()
        root.addWidget(self.log, stretch=1)

        self.panels[0].table.add_wing()
        self.panels[1].table.add_wing()

    def refresh_models(self) -> None:
        for panel in self.panels:
            panel.table.refresh_models()

    def _open_designer(self) -> None:
        DesignerDialog(AVIONS, self.design_store, parent=self).exec()
        self.refresh_models()

    def _open_planes(self) -> None:
        PlaneEditor(self.design_store.planes, self).exec()
        self.refresh_models()

    def to_dict(self) -> dict:
        return {"camps": [p.to_dict() for p in self.panels],
                "meteo": self.weather.currentData(), "jours": self.days.value()}

    def from_dict(self, data: dict) -> None:
        for panel, side in zip(self.panels, data.get("camps", [])):
            panel.from_dict(side)
        self.weather.setCurrentIndex(max(self.weather.findData(data.get("meteo")), 0))
        self.days.setValue(data.get("jours", 7))

    def run(self) -> None:
        sides = [panel.side() for panel in self.panels]
        if not all(side.total() for side in sides):
            QMessageBox.information(self, "Camps incomplets",
                                    "Chaque camp doit avoir au moins un avion en mission.")
            return
        starts = [side.total() for side in sides]
        points = [side.superiority() for side in sides]
        seed = SETTINGS.fixed_seed if SETTINGS.use_fixed_seed else None
        results = ac.simulate(*sides, self.days.value(), self.weather.currentData(), seed)
        for panel, side in zip(self.panels, sides):
            panel.table.show_losses(side.wings)
        self.log.clear()
        self.log.addItem(f"=== {len(results)} combats (un toutes les 8 h) ===")
        total = sum(points)
        for i, (label, side) in enumerate(zip(self.LABELS, sides)):
            lost = sum(w.lost for w in side.wings)
            flak = sum(r.state_aa_losses[i] for r in results)
            cost = sum(w.lost * w.get("build_cost_ic") for w in side.wings)
            share = f"{points[i] / total * 100:.0f} %" if total else "—"
            self.log.addItem(
                f"{label} : {lost} avions perdus sur {starts[i]} ({lost / starts[i] * 100:.1f} %), "
                f"dont {flak} par la DCA ; coût {cost:.0f} IC ; "
                f"supériorité aérienne au départ : {share}")
            for mission in {m for r in results for m in r.effective[i]}:
                mean = sum(r.effective[i].get(mission, 0) for r in results) / len(results)
                self.log.addItem(f"  • {ac.MISSIONS[mission]} : {mean:.0f} avions efficaces par "
                                 "combat (après pertes, désorganisation, météo et nuit)")
        for r in results:
            when = f"Jour {(r.hour - 1) // 24 + 1}, {r.hour % 24 or 24} h" + (" (nuit)" if r.night else "")
            self.log.addItem(
                f"{when} — détection A {r.detection[0] * 100:.0f} % / B {r.detection[1] * 100:.0f} % — "
                f"pertes A {r.losses[0] + r.state_aa_losses[0]}, B {r.losses[1] + r.state_aa_losses[1]}")
