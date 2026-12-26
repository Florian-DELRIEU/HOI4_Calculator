"""Choix d'une doctrine et des traits d'un commandant, avec leurs effets."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QPlainTextEdit, QSpinBox, QVBoxLayout, QWidget,
)

from engine import effects as fx
from gui.effect_text import describe


FOLDER_NAMES = {fx.LAND: "Terrestre", fx.EQUIPMENT: "Équipement", fx.AIR: "Aérienne",
                fx.NAVAL: "Navale", fx.SPECIAL: "Forces spéciales"}


def doctrine_label(choice: fx.DoctrineChoice) -> str:
    """Résumé d'une doctrine pour un bouton."""
    grand = fx.GRAND_DOCTRINES.get(choice.grand)
    return f"{grand['nom']} ({len(choice.tracks)} branche(s))" if grand else "Aucune…"


class DoctrineWidget(QWidget):
    """Grande doctrine, une sous-doctrine par branche et leur avancement."""

    def __init__(self, folder: str, choice: fx.DoctrineChoice | None = None, parent=None):
        super().__init__(parent)
        self.folder = folder
        root = QVBoxLayout(self)
        self.form = QFormLayout()
        self.grand = QComboBox()
        self.grand.addItem("— aucune —", "")
        for did, data in fx.grand_doctrines(folder).items():
            self.grand.addItem(data["nom"], did)
        self.form.addRow("Grande doctrine", self.grand)
        self.rows: dict[str, tuple[QComboBox, QSpinBox]] = {}
        root.addLayout(self.form)
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        root.addWidget(self.text, stretch=1)
        self.grand.currentIndexChanged.connect(self._on_grand)
        self.set_choice(choice or fx.DoctrineChoice())

    def _on_grand(self) -> None:
        """Affiche les branches de la grande doctrine : leur nombre et leur
        ordre dépendent de la doctrine, et une branche peut y être deux fois."""
        kept = {t: (c.currentData(), n.value()) for t, (c, n) in self.rows.items()}
        while self.form.rowCount() > 1:
            self.form.removeRow(1)
        self.rows = {}
        for slot, track in fx.slots(self.grand.currentData()):
            combo, level = QComboBox(), QSpinBox()
            combo.addItem("— aucune —", "")
            for did, data in fx.subdoctrines(track).items():
                combo.addItem(data["nom"], did)
            level.setPrefix("paliers : ")
            level.setToolTip("Nombre de récompenses obtenues dans cette branche. La branche "
                             "terminée donne aussi l'étape de la grande doctrine.")
            line = QHBoxLayout()
            line.addWidget(combo, stretch=1)
            line.addWidget(level)
            self.form.addRow(fx.TRACK_NAMES.get(track, track), line)
            self.rows[slot] = (combo, level)
            sub, done = kept.get(slot, ("", 0))
            combo.setCurrentIndex(max(combo.findData(sub), 0))
            level.setMaximum(len(fx.SUBDOCTRINES.get(sub, {}).get("recompenses", [])))
            level.setValue(done)
            combo.currentIndexChanged.connect(lambda _=0, t=slot: self._on_track(t))
            level.valueChanged.connect(self._refresh)
        self._refresh()

    def _on_track(self, track: str) -> None:
        combo, level = self.rows[track]
        data = fx.SUBDOCTRINES.get(combo.currentData())
        level.setMaximum(len(data["recompenses"]) if data else 0)
        for slot, (other, _) in self.rows.items():     # une sous-doctrine ne se prend qu'une fois
            if data and slot != track and other.currentData() == combo.currentData():
                other.setCurrentIndex(0)
        self._refresh()

    def choice(self) -> fx.DoctrineChoice:
        return fx.DoctrineChoice(self.grand.currentData(), {
            t: (c.currentData(), n.value()) for t, (c, n) in self.rows.items() if c.currentData()})

    def set_choice(self, choice: fx.DoctrineChoice) -> None:
        self.grand.setCurrentIndex(max(self.grand.findData(choice.grand), 0))
        self._on_grand()
        for track, (combo, level) in self.rows.items():
            sub, done = choice.tracks.get(track, ("", 0))
            combo.setCurrentIndex(max(combo.findData(sub), 0))
            self._on_track(track)
            level.setValue(done)
        self._refresh()

    def _refresh(self) -> None:
        for combo, level in self.rows.values():
            level.setEnabled(bool(combo.currentData()))
        self.text.setPlainText("\n".join(describe(self.choice().effects())) or "Aucun effet.")


class DoctrineDialog(QDialog):
    """Une ou plusieurs doctrines (par exemple marine et aviation)."""

    def __init__(self, title: str, choices: dict[str, fx.DoctrineChoice], parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(min(400 * len(choices) + 60, 1600), 720)
        root = QVBoxLayout(self)
        columns = QHBoxLayout()
        self.widgets = {folder: DoctrineWidget(folder, choice)
                        for folder, choice in choices.items()}
        for folder, widget in self.widgets.items():
            box = QGroupBox(FOLDER_NAMES.get(folder, folder))
            QVBoxLayout(box).addWidget(widget)
            columns.addWidget(box)
        root.addLayout(columns)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    def choices(self) -> dict[str, fx.DoctrineChoice]:
        return {folder: w.choice() for folder, w in self.widgets.items()}


class TraitList(QWidget):
    """Traits cochables d'un commandant ; l'infobulle donne leurs effets."""

    def __init__(self, command: str, selected=(), parent=None):
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Chercher un trait…")
        self.search.textChanged.connect(self._filter)
        root.addWidget(self.search)
        self.list = QListWidget()
        root.addWidget(self.list, stretch=1)
        self.details = QLabel()
        self.details.setWordWrap(True)
        root.addWidget(self.details)
        self.command = command
        self.fill(selected)
        self.list.currentItemChanged.connect(
            lambda item, _: self.details.setText(item.toolTip() if item else ""))

    def fill(self, selected=()) -> None:
        """(Re)remplit la liste ; un trait inconnu du jeu garde son nom."""
        command = self.command
        self.list.clear()
        names = {tid: data["nom"] for tid, data in fx.available_traits(command).items()}
        names.update({t: t for t in selected if t not in names})
        for tid, name in sorted(names.items(), key=lambda kv: (kv[0] not in selected, kv[1])):
            item = QListWidgetItem(name)
            item.setData(Qt.UserRole, tid)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if tid in selected else Qt.Unchecked)
            item.setToolTip("\n".join(self._effects(tid, command)))
            self.list.addItem(item)

    @staticmethod
    def _effects(tid: str, command: str) -> list[str]:
        if tid not in fx.TRAITS:
            return ["Trait personnalisé, sans effet calculé"]
        lines = [f"{fx.SKILL_NAMES[s]} : {v:+d}"
                 for s, v in fx.TRAITS[tid].get("competences", {}).items()]
        return lines + describe(fx.trait_effects([tid], command)) or ["Sans effet au combat"]

    def _filter(self, text: str) -> None:
        for row in range(self.list.count()):
            item = self.list.item(row)
            item.setHidden(text.lower() not in item.text().lower())

    def selected(self) -> list[str]:
        items = [self.list.item(r) for r in range(self.list.count())]
        return [i.data(Qt.UserRole) for i in items if i.checkState() == Qt.Checked]


class TraitDialog(QDialog):
    def __init__(self, command: str, selected=(), parent=None):
        super().__init__(parent)
        self.setWindowTitle("Traits du commandant")
        self.resize(420, 560)
        root = QVBoxLayout(self)
        self.traits = TraitList(command, selected)
        root.addWidget(self.traits)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    def selected(self) -> list[str]:
        return self.traits.selected()
