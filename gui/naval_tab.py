"""Onglet Naval : bataille en mer ou frappe sur un port."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFormLayout, QGroupBox, QHBoxLayout, QLabel,
    QListWidget, QMessageBox, QPushButton, QSpinBox, QSplitter, QVBoxLayout, QWidget,
)

from engine import aircombat as ac
from engine import naval as nv
from engine.designer import NAVIRES
from engine.effects import AIR, NAVAL, NAVY, TRAITS, DoctrineChoice
from engine.settings import SETTINGS
from gui.air_tab import RowTable, fill_models, percent_spin
from gui.designer_dialog import DesignerDialog, searchable
from gui.doctrine_dialog import DoctrineDialog, TraitDialog, doctrine_label
from gui.plane_editor import PlaneEditor
from gui.scenario_bar import ScenarioBar
from persistence.designs import (
    DesignStore, plane_choices, resolve_plane, resolve_ship, ship_choices,
)
from persistence.scenarios import ScenarioStore

DEFAULT_ESCORT = {"modele": "La Fayette Class [FRA]"}
SHIP_COLUMNS = (("Navire", 0), ("Nombre", 64), ("Expérience", 104), ("Arrivée", 72),
                ("Coulés", 56))
PLANE_COLUMNS = (("Avion", 0), ("Nombre", 72), ("Base", 120), ("Expérience", 104),
                 ("Tâche", 150), ("Perdus", 56))
DUTIES = {nv.STRIKE: "Frappe navale", nv.FIGHT: "Chasse / défense",
          nv.KAMIKAZE: "Kamikaze"}
WEAPONS = {"heavy": "canons lourds", "light": "canons légers", "torpedo": "torpilles",
           "depth": "grenades sous-marines", "avions": "avions"}


def _spin(value: int, low: int, high: int, suffix: str = "") -> QSpinBox:
    spin = QSpinBox()
    spin.setRange(low, high)
    spin.setSuffix(suffix)
    spin.setValue(value)
    return spin


class ShipTable(RowTable):
    def __init__(self, store: DesignStore, parent=None):
        super().__init__(SHIP_COLUMNS, parent)
        self.store = store

    def add_row(self, data: dict | None = None) -> None:
        data = data or {}
        row = self.rowCount()
        self.insertRow(row)
        model, level = searchable(QComboBox()), QComboBox()
        fill_models(model, ship_choices(self.store),
                    data.get("modele") or DEFAULT_ESCORT)
        level.addItems(nv.SHIP_EXPERIENCE)
        level.setCurrentIndex(data.get("experience", 1))
        arrival = _spin(data.get("arrivee", 0), 0, 720, " h")
        arrival.setToolTip("Heure d'entrée dans la bataille (0 = dès le début).")
        for column, widget in enumerate((model, _spin(data.get("nombre", 1), 0, 500), level,
                                         arrival, QLabel("0"))):
            self.setCellWidget(row, column, widget)

    def refresh_models(self) -> None:
        for row in range(self.rowCount()):
            combo = self.cellWidget(row, 0)
            fill_models(combo, ship_choices(self.store), combo.currentData())

    def to_list(self) -> list[dict]:
        cell = self.cellWidget
        return [{"modele": cell(r, 0).currentData(), "nombre": cell(r, 1).value(),
                 "experience": cell(r, 2).currentIndex(), "arrivee": cell(r, 3).value()}
                for r in range(self.rowCount())]

    def set_list(self, rows: list[dict]) -> None:
        self.setRowCount(0)
        for data in rows:
            self.add_row(data)

    def groups(self) -> list[nv.ShipGroup]:
        return [nv.ShipGroup(resolve_ship(d["modele"]), d["nombre"], d["experience"],
                             d["arrivee"]) for d in self.to_list()]


class PlaneTable(RowTable):
    """Avions embarqués (répartis selon la taille des ponts) ou basés à terre."""

    def __init__(self, store: DesignStore, parent=None):
        super().__init__(PLANE_COLUMNS, parent)
        self.store = store

    def add_row(self, data: dict | None = None) -> None:
        data = data or {}
        row = self.rowCount()
        self.insertRow(row)
        model, base, level, duty = (QComboBox() for _ in range(4))
        searchable(model)
        fill_models(model, plane_choices(self.store),
                    data.get("modele") or {"avion": "CV_MR_Fighter3"})
        base.addItem("Porte-avions", True)
        base.addItem("Terre", False)
        base.setCurrentIndex(0 if data.get("embarque", True) else 1)
        level.addItems(ac.EXPERIENCE_LEVELS)
        level.setCurrentIndex(data.get("experience", 1))
        duty.setToolTip("Un avion multirôle frappe les navires ou protège la flotte ; les "
                        "autres n'ont que la tâche de leur équipement.")
        for column, widget in enumerate((model, _spin(data.get("nombre", 24), 0, 20000), base,
                                         level, duty, QLabel("0"))):
            self.setCellWidget(row, column, widget)
        self._fill_duties(model, duty, data.get("tache"))
        model.currentIndexChanged.connect(lambda: self._fill_duties(model, duty))

    @staticmethod
    def _fill_duties(model: QComboBox, duty: QComboBox, wanted: str | None = None) -> None:
        wanted = wanted or duty.currentData()
        duty.clear()
        for key in nv.duties(resolve_plane(model.currentData())):
            duty.addItem(DUTIES[key], key)
        duty.setCurrentIndex(max(duty.findData(wanted), 0))
        duty.setEnabled(duty.count() > 1)

    def refresh_models(self) -> None:
        for row in range(self.rowCount()):
            combo = self.cellWidget(row, 0)
            fill_models(combo, plane_choices(self.store), combo.currentData())

    def to_list(self) -> list[dict]:
        cell = self.cellWidget
        return [{"modele": cell(r, 0).currentData(), "nombre": cell(r, 1).value(),
                 "embarque": cell(r, 2).currentData(), "experience": cell(r, 3).currentIndex(),
                 "tache": cell(r, 4).currentData()} for r in range(self.rowCount())]

    def set_list(self, rows: list[dict]) -> None:
        self.setRowCount(0)
        for data in rows:
            self.add_row(data)

    def wings(self, embarked: bool) -> list[nv.DeckWing]:
        return [nv.DeckWing(resolve_plane(d["modele"]), d["nombre"], d["experience"],
                            d["tache"] == nv.KAMIKAZE, duty=d["tache"] or nv.FIGHT) for d in self.to_list()
                if d["embarque"] == embarked and d["nombre"]]


def load_decks(groups: list[nv.ShipGroup], wings: list[nv.DeckWing]) -> list[nv.ShipGroup]:
    """Répartit les avions entre les porte-avions selon leur capacité.

    Chaque porte-avions devient un groupe d'un navire, avec ses propres avions.
    """
    result, decks = [], []
    for group in groups:
        size = (group.model.base.get("carrier_size", 0) * nv.PLANES_PER_SIZE
                + group.model.base.get("submarine_carrier_size", 0) * nv.PLANES_PER_SUB_SIZE)
        if size <= 0:
            result.append(group)
            continue
        for _ in range(group.count):
            deck = nv.ShipGroup(group.model, 1, group.experience, group.arrival)
            decks.append((deck, size))
            result.append(deck)
    left = sum(size for _, size in decks)
    remaining = [wing.count for wing in wings]
    for deck, size in decks:
        for index, wing in enumerate(wings):
            share = round(remaining[index] * size / left)
            remaining[index] -= share
            if share:
                deck.wings.append(nv.DeckWing(wing.model, share, wing.experience, wing.kamikaze,
                                              duty=wing.duty))
        left -= size
    return result


class FleetPanel(QGroupBox):
    def __init__(self, title: str, store: DesignStore, parent=None):
        super().__init__(title, parent)
        layout = QVBoxLayout(self)
        self.ships, self.planes = ShipTable(store), PlaneTable(store)
        for table, label, stretch in ((self.ships, "un navire", 3), (self.planes, "des avions", 2)):
            layout.addWidget(table, stretch=stretch)
            row = QHBoxLayout()
            add_btn = QPushButton(f"Ajouter {label}")
            add_btn.clicked.connect(lambda _=False, t=table: t.add_row())
            remove_btn = QPushButton("Retirer")
            remove_btn.clicked.connect(table.remove_selected)
            row.addWidget(add_btn)
            row.addWidget(remove_btn)
            layout.addLayout(row)

        columns = QHBoxLayout()
        left, right = QFormLayout(), QFormLayout()
        columns.addLayout(left)
        columns.addLayout(right)
        layout.addLayout(columns)
        self.attack, self.defence = _spin(1, 0, 15), _spin(1, 0, 15)
        skills = QHBoxLayout()
        self.maneuver, self.coordination = _spin(1, 0, 15), _spin(1, 0, 15)
        for label, widget in (("Att.", self.attack), ("Déf.", self.defence),
                              ("Man.", self.maneuver), ("Coord.", self.coordination)):
            skills.addWidget(QLabel(label))
            skills.addWidget(widget)
        left.addRow("Amiral", skills)
        self.traits: list[str] = []
        self.traits_btn = QPushButton()
        self.traits_btn.clicked.connect(self._edit_traits)
        left.addRow("Traits", self.traits_btn)
        self.doctrines = {NAVAL: DoctrineChoice(), AIR: DoctrineChoice()}
        self.doctrine_btn = QPushButton()
        self.doctrine_btn.clicked.connect(self._edit_doctrines)
        left.addRow("Doctrines", self.doctrine_btn)
        self.retreat = QComboBox()
        for label, value in nv.RETREAT_LEVELS.items():
            self.retreat.addItem(label, value)
        self.retreat.setCurrentIndex(2)
        self.retreat.setToolTip("Part de points de vie sous laquelle un navire se replie "
                                "(moitié moins pour les navires capitaux).")
        left.addRow("Retraite", self.retreat)
        self.withdraw = _spin(0, 0, 720, " h")
        self.withdraw.setSpecialValueText("jamais")
        left.addRow("Repli général à", self.withdraw)
        self.risk = QComboBox()
        for label, value in (("Faible : convois seuls", nv.LOW_RISK),
                             ("Moyen : + capitaux", nv.MEDIUM_RISK),
                             ("Élevé : tous navires", nv.HIGH_RISK)):
            self.risk.addItem(label, value)
        self.risk.setCurrentIndex(2)
        right.addRow("Risque des sous-marins", self.risk)
        self.sorties = percent_spin(50)
        self.sorties.setToolTip("Part des chasseurs embarqués qui escortent les bombardiers ; "
                                "les autres défendent la flotte.")
        right.addRow("Chasseurs en escorte", self.sorties)
        self.radar = percent_spin(0)
        right.addRow("Couverture radar", self.radar)
        self.no_fuel = QCheckBox("À court de carburant")
        right.addRow(self.no_fuel)
        self.pride = QCheckBox("Le 1er navire est l'orgueil de la flotte")
        right.addRow(self.pride)
        self._show_choices()

    def _edit_traits(self) -> None:
        dialog = TraitDialog(NAVY, self.traits, self)
        if dialog.exec():
            self.traits = dialog.selected()
            self._show_choices()

    def _edit_doctrines(self) -> None:
        dialog = DoctrineDialog("Doctrines navale et aérienne", self.doctrines, self)
        if dialog.exec():
            self.doctrines = dialog.choices()
            self._show_choices()

    def _show_choices(self) -> None:
        names = [TRAITS[t]["nom"] for t in self.traits if t in TRAITS]
        self.traits_btn.setText(f"{len(names)} trait(s)…" if names else "Aucun…")
        self.traits_btn.setToolTip("\n".join(names))
        self.doctrine_btn.setText(doctrine_label(self.doctrines[NAVAL]))

    def fleet(self) -> nv.Fleet:
        return nv.Fleet(
            load_decks(self.ships.groups(), self.planes.wings(True)),
            self.attack.value(), self.defence.value(), self.maneuver.value(),
            self.coordination.value(), list(self.traits),
            self.doctrines[NAVAL], self.doctrines[AIR], retreat=self.retreat.currentData(),
            withdraw_at=self.withdraw.value(), sub_risk=self.risk.currentData(),
            offensive_sorties=self.sorties.value() / 100, external=self.planes.wings(False),
            radar=self.radar.value() / 100, out_of_fuel=self.no_fuel.isChecked(),
            pride=self.pride.isChecked())

    def refresh_models(self) -> None:
        self.ships.refresh_models()
        self.planes.refresh_models()

    def show_losses(self, side) -> None:
        sunk: dict[str, int] = {}
        for ship in side.ships:
            sunk[ship.model.name] = sunk.get(ship.model.name, 0) + ship.sunk
        planes: dict[tuple, int] = {}
        for embarked, wings in ((True, [w for s in side.ships for w in s.wings]),
                                (False, side.external)):
            for wing in wings:
                key = (embarked, wing.model.name)
                planes[key] = planes.get(key, 0) + wing.lost
        for row, data in enumerate(self.ships.to_list()):
            name = resolve_ship(data["modele"]).name
            self.ships.cellWidget(row, 4).setText(str(sunk.get(name, 0)))
        for row, data in enumerate(self.planes.to_list()):
            key = (data["embarque"], resolve_plane(data["modele"]).name)
            self.planes.cellWidget(row, 5).setText(str(planes.get(key, 0)))

    def to_dict(self) -> dict:
        return {"navires": self.ships.to_list(), "avions": self.planes.to_list(),
                "attaque": self.attack.value(), "defense": self.defence.value(),
                "manoeuvre": self.maneuver.value(), "coordination": self.coordination.value(),
                "traits": list(self.traits),
                "doctrines": {k: d.to_dict() for k, d in self.doctrines.items()},
                "retraite": self.retreat.currentData(), "repli": self.withdraw.value(),
                "risque": self.risk.currentData(), "escorte": self.sorties.value(),
                "radar": self.radar.value(), "sans_carburant": self.no_fuel.isChecked(),
                "orgueil": self.pride.isChecked()}

    def from_dict(self, data: dict) -> None:
        self.ships.set_list(data.get("navires", []))
        self.planes.set_list(data.get("avions", []))
        self.attack.setValue(data.get("attaque", 1))
        self.defence.setValue(data.get("defense", 1))
        self.maneuver.setValue(data.get("manoeuvre", 0))
        self.coordination.setValue(data.get("coordination", 0))
        self.traits = [t for t in data.get("traits", []) if t in TRAITS]
        saved = data.get("doctrines", {})
        self.doctrines = {k: DoctrineChoice.from_dict(saved.get(k)) for k in (NAVAL, AIR)}
        self.retreat.setCurrentIndex(max(self.retreat.findData(data.get("retraite")), 0))
        self.withdraw.setValue(data.get("repli", 0))
        self.risk.setCurrentIndex(max(self.risk.findData(data.get("risque", nv.HIGH_RISK)), 0))
        self.sorties.setValue(data.get("escorte", 50))
        self.radar.setValue(data.get("radar", 0))
        self.no_fuel.setChecked(data.get("sans_carburant", False))
        self.pride.setChecked(data.get("orgueil", False))
        self._show_choices()


class NavalTab(QWidget):
    LABELS = ("Camp A (attaquant)", "Camp B (repéré)")

    def __init__(self, design_store: DesignStore, scenarios: ScenarioStore | None = None,
                 parent=None):
        super().__init__(parent)
        self.design_store = design_store
        root = QVBoxLayout(self)
        top = QHBoxLayout()
        designer_btn = QPushButton("Concepteur de navires…")
        designer_btn.clicked.connect(self._open_designer)
        top.addWidget(designer_btn)
        planes_btn = QPushButton("Avions aux stats manuelles…")
        planes_btn.clicked.connect(self._open_planes)
        top.addWidget(planes_btn)
        top.addWidget(ScenarioBar(scenarios or ScenarioStore("naval"),
                                  self.to_dict, self.from_dict))
        top.addStretch(1)
        root.addLayout(top)

        vertical = QSplitter(Qt.Vertical)
        splitter = QSplitter()
        self.panels = [FleetPanel(label, design_store) for label in self.LABELS]
        for panel in self.panels:
            splitter.addWidget(panel)
        vertical.addWidget(splitter)

        bottom = QWidget()
        lower = QVBoxLayout(bottom)
        lower.setContentsMargins(0, 0, 0, 0)
        controls = QHBoxLayout()
        self.mode = QComboBox()
        self.mode.addItem("Bataille en mer", "bataille")
        self.mode.addItem("Frappe sur port (B au port)", "port")
        self.terrain, self.weather = QComboBox(), QComboBox()
        for tid, data in nv.TERRAINS.items():
            self.terrain.addItem(data["nom"], tid)
        for wid, data in nv.WEATHER.items():
            if wid != "night":
                self.weather.addItem(data["nom"], wid)
        self.start = _spin(8, 0, 23, " h")
        self.days = _spin(10, 1, 30, " jour(s)")
        self.battles = _spin(20, 2, 500)
        for label, widget in (("", self.mode), ("Zone", self.terrain), ("Météo", self.weather),
                              ("Début à", self.start), ("Durée max.", self.days)):
            if label:
                controls.addWidget(QLabel(label))
            controls.addWidget(widget)
        run_btn = QPushButton("Simuler")
        run_btn.clicked.connect(self.run)
        controls.addWidget(run_btn)
        odds_btn = QPushButton("Moyenne sur")
        odds_btn.clicked.connect(self.run_odds)
        controls.addWidget(odds_btn)
        controls.addWidget(self.battles)
        controls.addWidget(QLabel("combats"))
        controls.addStretch(1)
        lower.addLayout(controls)
        self.log = QListWidget()
        lower.addWidget(self.log)
        vertical.addWidget(bottom)
        vertical.setStretchFactor(0, 3)
        vertical.setStretchFactor(1, 2)
        root.addWidget(vertical)

        for panel, capital in zip(self.panels, ("Charles de Gaulle Class [FRA]", "Slava Class [SOV]")):
            panel.ships.add_row({"modele": {"modele": capital}, "nombre": 1})
            panel.ships.add_row({"modele": DEFAULT_ESCORT, "nombre": 4})

    def refresh_models(self) -> None:
        for panel in self.panels:
            panel.refresh_models()

    def _open_designer(self) -> None:
        DesignerDialog(NAVIRES, self.design_store, parent=self).exec()
        self.refresh_models()

    def _open_planes(self) -> None:
        PlaneEditor(self.design_store.planes, self).exec()
        self.refresh_models()

    def to_dict(self) -> dict:
        return {"camps": [p.to_dict() for p in self.panels], "mode": self.mode.currentData(),
                "zone": self.terrain.currentData(), "meteo": self.weather.currentData(),
                "debut": self.start.value(), "jours": self.days.value()}

    def from_dict(self, data: dict) -> None:
        for panel, side in zip(self.panels, data.get("camps", [])):
            panel.from_dict(side)
        for combo, key in ((self.mode, "mode"), (self.terrain, "zone"), (self.weather, "meteo")):
            combo.setCurrentIndex(max(combo.findData(data.get(key)), 0))
        self.start.setValue(data.get("debut", 8))
        self.days.setValue(data.get("jours", 10))

    # --- simulation -----------------------------------------------------
    def _ready(self) -> bool:
        fleets = [p.fleet() for p in self.panels]
        port = self.mode.currentData() == "port"
        if port:
            ok = any(not w.fighter for w in fleets[0].external) and any(
                g.count for g in fleets[1].groups)
            text = "Le camp A doit avoir des bombardiers basés à terre, le camp B des navires."
        else:
            ok = all(any(g.count for g in f.groups) for f in fleets)
            text = "Chaque camp doit avoir au moins un navire."
        if not ok:
            QMessageBox.information(self, "Camps incomplets", text)
        return ok

    def _fight(self, seed: int | None) -> nv.NavalResult:
        fleets = [p.fleet() for p in self.panels]
        if self.mode.currentData() == "port":
            return nv.port_strike(*fleets, self.days.value(), weather=self.weather.currentData(),
                                  seed=seed)
        conditions = nv.Conditions(self.terrain.currentData(), self.weather.currentData(),
                                   self.start.value(), self.days.value())
        return nv.NavalBattle(*fleets, conditions, seed).run()

    @staticmethod
    def _seed() -> int | None:
        return SETTINGS.fixed_seed if SETTINGS.use_fixed_seed else None

    def run(self) -> None:
        if not self._ready():
            return
        result = self._fight(self._seed())
        self.log.clear()
        outcome = ("indécise (les deux camps ont encore des navires)" if result.winner is None
                   else f"{self.LABELS[result.winner]} reste maître des lieux")
        if self.mode.currentData() == "port":
            self.log.addItem(f"=== {len(result.reports)} frappes sur le port ===")
        else:
            self.log.addItem(f"=== Bataille de {result.hours} h : {outcome} ===")
        for index, (panel, label) in enumerate(zip(self.panels, self.LABELS)):
            side = result.sides[index]
            panel.show_losses(side)
            fled = sum(1 for s in side.ships if s.out_at is not None and not s.sunk)
            self.log.addItem(
                f"{label} : {len(result.sunk(index))} navire(s) coulé(s) sur {len(side.ships)}, "
                f"{fled} échappé(s), {result.planes_lost(index)} avion(s) perdu(s), "
                f"{result.cost_lost(index):.0f} IC de navires perdus")
            if side.damage:
                total = sum(side.damage.values())
                self.log.addItem("  • Dégâts infligés : " + ", ".join(
                    f"{WEAPONS[k]} {v / total * 100:.0f} %"
                    for k, v in sorted(side.damage.items(), key=lambda kv: -kv[1])))
        for report in result.reports:
            if report.hour % 12 == 0 or report.events:
                self.log.addItem(self._line(report))

    @staticmethod
    def _line(r: nv.HourReport) -> str:
        def pair(values) -> str:
            return " / ".join(f"{v * 100:.0f} %" for v in values)
        text = (f"H+{r.hour}{' (nuit)' if r.night else ''} — navires {r.ships[0]} / {r.ships[1]}, "
                f"PV {pair(r.strength)}, positionnement {pair(r.positioning)}, "
                f"escorte {pair(r.screening)}")
        return text + (" — " + " ".join(r.events) if r.events else "")

    def run_odds(self) -> None:
        if not self._ready():
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            odds = nv.odds(self._fight, self.battles.value(), self._seed())
        finally:
            QApplication.restoreOverrideCursor()
        self.log.clear()
        self.log.addItem(f"=== Moyenne sur {odds.battles} combats, {odds.hours:.0f} h en moyenne ===")
        for index, label in enumerate(self.LABELS):
            self.log.addItem(
                f"{label} : maître des lieux {odds.wins[index] * 100:.0f} %, "
                f"{odds.sunk[index]:.1f} navire(s) coulé(s), {odds.cost[index]:.0f} IC perdus, "
                f"{odds.planes[index]:.0f} avion(s) perdu(s)")
