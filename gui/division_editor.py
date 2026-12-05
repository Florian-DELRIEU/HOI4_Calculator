"""Éditeur de division (CDC §10.2) : concepteur de division à la manière du
jeu (grille 5×5 de bataillons + 5 compagnies de soutien) OU édition manuelle
des statistiques finales (mode « debug »), les deux coexistant."""
from __future__ import annotations

from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDoubleSpinBox, QFormLayout, QFrame, QGridLayout, QGroupBox,
    QHBoxLayout, QInputDialog, QLabel, QLineEdit,
    QMenu, QMessageBox, QPushButton, QScrollArea, QTabWidget, QToolButton,
    QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from engine import composition
from engine.composition import GRID_COLS, GRID_ROWS, MAX_SUPPORT_COMPANIES
from engine.division import (EXPERIENCE_LABELS, DivisionStats, DivisionTemplate)
from persistence.divisions import DivisionStore, normalize_folder

STAT_FIELDS = [
    ("hp", "PV", 0, 10000),
    ("organisation", "Organisation", 0, 1000),
    ("soft_attack", "Attaque douce (soft attack)", 0, 10000),
    ("hard_attack", "Attaque dure (hard attack)", 0, 10000),
    ("air_attack", "Attaque aérienne", 0, 10000),
    ("defense", "Défense", 0, 10000),
    ("breakthrough", "Percée (breakthrough)", 0, 10000),
    ("armor", "Blindage (armor)", 0, 1000),
    ("piercing", "Perce-blindage (piercing)", 0, 1000),
    ("hardness", "Dureté (0 à 1)", 0, 1),
    ("width", "Largeur de combat", 0, 200),
    ("initiative", "Initiative", 0, 1),
    ("speed", "Vitesse max (km/h)", 0, 50),
]

GROUP_LABELS = {
    "infantry": "Infanterie", "special_forces": "Forces spéciales",
    "marine_infantry": "Infanterie de marine", "mobile": "Mobiles",
    "airborne_infantry": "Aéroportés", "light_bat": "Bataillons légers",
    "armor": "Blindés et mécanisés", "militia": "Milice", "airmobile": "Aéromobiles",
    "combat_support": "Appui de combat",
    "soutien": "Compagnies de soutien", "regimentaire": "Soutien régimentaire",
}
# Teinte des cases par groupe (translucide : lisible en thème clair et sombre).
GROUP_COLORS = {
    "infantry": "90, 150, 90", "special_forces": "60, 130, 110",
    "marine_infantry": "70, 140, 170", "mobile": "190, 150, 60",
    "airborne_infantry": "160, 170, 80", "light_bat": "170, 130, 90",
    "armor": "90, 120, 190", "militia": "130, 150, 110", "airmobile": "120, 160, 200",
    "combat_support": "190, 90, 80",
    "soutien": "150, 110, 180", "regimentaire": "110, 170, 170",
}
TERRAIN_LABELS = {
    "forest": "Forêt", "hills": "Collines", "mountain": "Montagne", "jungle": "Jungle",
    "marsh": "Marais", "plains": "Plaine", "desert": "Désert", "urban": "Urbain",
    "supercity": "Mégapole",
    "river": "Rivière", "amphibious": "Amphibie", "fort": "Fort",
}
CELL_W, CELL_H = 104, 54


def _unit_tooltip(b: composition.BattalionDef) -> str:
    lines = [f"<b>{b.nom}</b> — {GROUP_LABELS.get(b.group, b.group)}"]
    if b.line:
        lines.append(f"Largeur {b.width:g} · Vitesse {b.speed:g} km/h · "
                     f"Dureté {b.hardness:.0%}")
    lines.append(f"PV {b.hp:g} · Org {b.org:g}")
    lines.append(f"Att. douce {b.soft:g} · Att. dure {b.hard:g}"
                 + (f" · Att. air {b.air:g}" if b.air else ""))
    lines.append(f"Défense {b.defense:g} · Percée {b.breakthrough:g} · "
                 f"Blindage {b.armor:g} · Perce-blindage {b.piercing:g}")
    if b.manpower or b.ic_cost:
        lines.append(f"Effectif {b.manpower:g} · Coût {b.ic_cost:g} IC · "
                     f"Ravitaillement {b.supply_use:g}")
    if b.special:
        lines.append(f"<i>{b.special}</i>")
    if b.line:
        lines.append(f"Colonne : {composition.COLUMN_LABELS.get(b.categorie_colonne, b.categorie_colonne)}")
    if b.regimental:
        columns = ", ".join(composition.COLUMN_LABELS.get(c, c) for c in b.allowed_columns)
        seuils = ", ".join(str(n) for n in composition.REGIMENTAL_REQUIRED)
        lines.append(f"Sous une colonne ({columns}) ; rangées à partir de {seuils} bataillons")
    if b.exclusion:
        lines.append(f"Famille exclusive : {b.exclusion}")
    if b.note:
        lines.append(f"⚠ {b.note}")
    return "<br>".join(lines)


class _Cell(QToolButton):
    """Case de la grille : clic gauche = poser, clic droit = vider."""

    _unit_id: str | None = None
    _refreshing = False

    def __init__(self, index: int, on_place, on_clear, width: int = CELL_W):
        super().__init__()
        self.index = index
        self._on_place = on_place
        self._on_clear = on_clear
        self._max_chars = 17 if width <= CELL_W else 26
        self.setFixedSize(width, CELL_H)
        self.setToolButtonStyle(Qt.ToolButtonTextOnly)
        self.clicked.connect(lambda: self._on_place(self.index))
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(lambda _pos: self._on_clear(self.index))
        self._unit_id: str | None = None

    def changeEvent(self, event) -> None:
        # Les feuilles de style figent la palette : on les réapplique quand
        # le thème clair/sombre bascule.
        # setStyleSheet() relance lui-même un PaletteChange : on ignore ceux
        # qui surviennent pendant show_unit, sinon récursion infinie.
        if event.type() == QEvent.PaletteChange and not self._refreshing:
            self.show_unit(self._unit_id)
        super().changeEvent(event)

    def show_unit(self, unit_id: str | None) -> None:
        self._refreshing = True
        try:
            self._show_unit(unit_id)
        finally:
            self._refreshing = False

    def _show_unit(self, unit_id: str | None) -> None:
        self._unit_id = unit_id
        b = composition.BATTALIONS.get(unit_id) if unit_id else None
        if unit_id and b is None:        # id inconnu (ex. bataillon supprimé)
            self.setText(f"? {unit_id}"[:16])
            self.setToolTip(f"Unité inconnue : {unit_id}")
            self.setStyleSheet("QToolButton { border: 1px dashed #c33; }")
            return
        if b is None:
            self.setText("")
            self.setToolTip("Case vide — choisissez une unité dans la palette, "
                            "puis cliquez ici. Clic droit pour vider.")
            self.setStyleSheet("QToolButton { border: 1px dashed palette(mid); }")
            return
        name = b.nom if len(b.nom) <= self._max_chars else b.nom[:self._max_chars - 1] + "…"
        size = f"L{b.width:g}" if b.line else ("régiment" if b.regimental else "soutien")
        self.setText(f"{name}\n{size}")
        self.setToolTip(_unit_tooltip(b))
        color = GROUP_COLORS.get(b.group, "128, 128, 128")
        self.setStyleSheet(
            f"QToolButton {{ background-color: rgba({color}, 90); "
            f"border: 1px solid rgba({color}, 220); border-radius: 3px; "
            f"color: palette(button-text); font-size: 11px; }}")


class DivisionEditor(QDialog):
    def __init__(self, store: DivisionStore | None = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Éditeur de divisions")
        self.resize(1240, 760)
        self.store = store or DivisionStore()
        self.current: DivisionTemplate | None = None
        # Composition en cours d'édition
        self.slots: list[str | None] = [None] * composition.MAX_LINE_BATTALIONS
        self.support_slots: list[str | None] = [None] * MAX_SUPPORT_COMPANIES
        self.regimental_slots: list[str | None] = [None] * composition.MAX_REGIMENTAL_SUPPORTS
        self.brush: str | None = None
        self._loading = False

        root = QHBoxLayout(self)

        # ------------------------------------------------------ liste gauche
        left = QVBoxLayout()
        # Arbre : « ★ Favoris » en tête, puis les dossiers et leurs divisions.
        self._expanded: set[str] = set()
        self._favorites_expanded = True
        self.template_tree = QTreeWidget()
        self.template_tree.setHeaderHidden(True)
        self.template_tree.currentItemChanged.connect(self._on_select)
        left.addWidget(self.template_tree, stretch=1)
        row1 = QHBoxLayout()
        for label, slot in (("Nouveau", self._on_new), ("Dupliquer", self._on_duplicate)):
            btn = QPushButton(label)
            btn.clicked.connect(slot)
            row1.addWidget(btn)
        left.addLayout(row1)
        row2 = QHBoxLayout()
        for label, slot in (("Renommer", self._on_rename), ("Supprimer", self._on_delete)):
            btn = QPushButton(label)
            btn.clicked.connect(slot)
            row2.addWidget(btn)
        left.addLayout(row2)
        row3 = QHBoxLayout()
        self.favorite_btn = QPushButton("★ Favori")
        self.favorite_btn.setToolTip("Ajoute ou retire la division sélectionnée des favoris")
        self.favorite_btn.clicked.connect(self._on_toggle_favorite)
        row3.addWidget(self.favorite_btn)
        move_btn = QPushButton("Déplacer…")
        move_btn.setToolTip("Range la division sélectionnée dans un autre dossier")
        move_btn.clicked.connect(self._on_move)
        row3.addWidget(move_btn)
        left.addLayout(row3)
        folder_btn = QPushButton("Dossiers ▾")
        folder_menu = QMenu(folder_btn)
        folder_menu.addAction("Nouveau dossier…", self._on_new_folder)
        folder_menu.addAction("Renommer / déplacer le dossier…", self._on_rename_folder)
        folder_menu.addAction("Supprimer le dossier (vide)", self._on_delete_folder)
        folder_btn.setMenu(folder_menu)
        left.addWidget(folder_btn)
        root.addLayout(left, stretch=1)

        # -------------------------------------------------- formulaire droit
        right = QVBoxLayout()
        header = QFormLayout()
        self.name_edit = QLineEdit()
        header.addRow("Nom du template", self.name_edit)
        self.folder_edit = QLineEdit()
        self.folder_edit.setPlaceholderText("Sous-dossier de rangement (optionnel), ex. Infanterie/1936")
        header.addRow("Dossier", self.folder_edit)
        self.experience_combo = QComboBox()
        for exp_id, label in EXPERIENCE_LABELS.items():
            self.experience_combo.addItem(label, exp_id)
        header.addRow("Expérience", self.experience_combo)
        self.equipment_combo = QComboBox()
        for gen_id, gen in composition.EQUIPMENT_GENERATIONS.items():
            self.equipment_combo.addItem(gen["nom"], gen_id)
        self.equipment_combo.setToolTip(
            "Génération d'équipement pour le calcul des stats depuis la "
            "composition : chaque unité reçoit, pour chacun de ses équipements, "
            "le modèle générique le plus récent disponible l'année choisie "
            "(infanterie, artillerie, antichar, DCA, camions, chars, canons "
            "automoteurs…), y compris les compagnies de soutien. Le coût IC suit. "
            "« Équipement de base » = première génération de chaque équipement.")
        header.addRow("Génération d'équipement", self.equipment_combo)
        self.equipment_combo.currentIndexChanged.connect(self._on_equipment_changed)
        self.country_combo = QComboBox()
        self.country_combo.addItem("Générique", "")
        for tag, name in sorted(composition.COUNTRIES.items(), key=lambda kv: kv[1]):
            self.country_combo.addItem(f"{name} ({tag})", tag)
        self.country_combo.setToolTip(
            "Pays dont on affiche les noms de matériel (ex. « AMX-56 Leclerc » pour le "
            "char de 1995 en France). Sans effet sur les statistiques.")
        header.addRow("Noms de matériel", self.country_combo)
        self.country_combo.currentIndexChanged.connect(self._on_equipment_changed)
        self.recon_spin = QDoubleSpinBox()
        self.recon_spin.setRange(0, 100)
        header.addRow("Reconnaissance", self.recon_spin)
        right.addLayout(header)

        self.tabs = QTabWidget()
        right.addWidget(self.tabs, stretch=1)
        self.tabs.addTab(self._build_designer_tab(), "Concepteur (fidèle au jeu)")

        # --- Onglet stats manuelles
        stats_tab = QWidget()
        stats_form = QFormLayout(stats_tab)
        self.stat_spins: dict[str, QDoubleSpinBox] = {}
        for attr, label, lo, hi in STAT_FIELDS:
            spin = QDoubleSpinBox()
            spin.setRange(lo, hi)
            spin.setDecimals(3 if hi <= 1 else 2)
            spin.setSingleStep(0.05 if hi <= 1 else 1.0)
            stats_form.addRow(label, spin)
            self.stat_spins[attr] = spin
        self.tabs.addTab(stats_tab, "Statistiques (manuel / debug)")

        # --- Onglet modificateurs de terrain (calculés depuis la composition)
        self.terrain_label = QLabel("—")
        self.terrain_label.setTextFormat(Qt.RichText)
        self.terrain_label.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.terrain_label.setWordWrap(True)
        terrain_scroll = QScrollArea()
        terrain_scroll.setWidgetResizable(True)
        terrain_scroll.setWidget(self.terrain_label)
        self.tabs.addTab(terrain_scroll, "Terrains")

        save_btn = QPushButton("Enregistrer le template")
        save_btn.clicked.connect(self._on_save)
        right.addWidget(save_btn)
        root.addLayout(right, stretch=4)

        self._refresh_list()
        self._refresh_composition(apply_stats=False)

    # ------------------------------------------------------- onglet concepteur

    def _build_designer_tab(self) -> QWidget:
        tab = QWidget()
        outer = QVBoxLayout(tab)
        body = QHBoxLayout()
        outer.addLayout(body, stretch=1)

        # Palette d'unités
        palette_box = QGroupBox("Unités (cliquer pour choisir, puis poser)")
        palette_layout = QVBoxLayout(palette_box)
        self.palette = QTreeWidget()
        self.palette.setHeaderHidden(True)
        self.palette.currentItemChanged.connect(self._on_palette_select)
        palette_layout.addWidget(self.palette)
        self.brush_label = QLabel("Aucune unité sélectionnée.")
        self.brush_label.setWordWrap(True)
        palette_layout.addWidget(self.brush_label)
        self._fill_palette()
        body.addWidget(palette_box, stretch=2)

        # Grille 5×5 + soutien
        design_box = QGroupBox(
            f"Division — {GRID_COLS} colonnes × {GRID_ROWS} rangées "
            f"(max {composition.MAX_LINE_BATTALIONS} bataillons)")
        design_layout = QVBoxLayout(design_box)
        grid = QGridLayout()
        grid.setHorizontalSpacing(4)
        grid.setVerticalSpacing(4)
        self.cells: list[_Cell] = []
        for col in range(GRID_COLS):
            fill = QPushButton("▼ Colonne")
            fill.setToolTip("Remplir toute la colonne avec l'unité choisie")
            fill.clicked.connect(lambda _=False, c=col: self._fill_column(c))
            grid.addWidget(fill, 0, col)
        for col in range(GRID_COLS):
            for row in range(GRID_ROWS):
                cell = _Cell(col * GRID_ROWS + row, self._place_line, self._clear_line)
                grid.addWidget(cell, row + 1, col)
                self.cells.append(cell)
        required = ", ".join(str(n) for n in composition.REGIMENTAL_REQUIRED)
        regimental_title = QLabel("Soutien régimentaire (sous chaque colonne)")
        regimental_title.setToolTip(
            f"{composition.REGIMENTAL_ROWS} rangées sous chaque colonne ; la rangée n "
            f"s'ouvre à partir de {required} bataillons dans la colonne. "
            "Sans effet sur la vitesse ni sur la largeur de combat.")
        grid.addWidget(regimental_title, GRID_ROWS + 1, 0, 1, GRID_COLS)
        self.regimental_cells: list[_Cell] = []
        for col in range(GRID_COLS):
            for row in range(composition.REGIMENTAL_ROWS):
                cell = _Cell(col * composition.REGIMENTAL_ROWS + row,
                             self._place_regimental, self._clear_regimental)
                grid.addWidget(cell, GRID_ROWS + 2 + row, col)
                self.regimental_cells.append(cell)
        design_layout.addLayout(grid)
        clear_btn = QPushButton("Tout vider")
        clear_btn.clicked.connect(self._clear_all)
        design_layout.addWidget(clear_btn)
        design_layout.addStretch(1)
        body.addWidget(design_box, stretch=0)

        support_box = QGroupBox(f"Soutien (max {MAX_SUPPORT_COMPANIES})")
        support_layout = QVBoxLayout(support_box)
        self.support_cells: list[_Cell] = []
        for i in range(MAX_SUPPORT_COMPANIES):
            cell = _Cell(i, self._place_support, self._clear_support,
                         width=int(CELL_W * 1.5))
            support_layout.addWidget(cell)
            self.support_cells.append(cell)
        support_layout.addStretch(1)
        body.addWidget(support_box, stretch=0)

        # Stats en direct
        self.preview_label = QLabel("—")
        self.preview_label.setTextFormat(Qt.RichText)
        self.preview_label.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        stats_box = QGroupBox("Statistiques de la division")
        stats_box.setMinimumWidth(270)
        stats_layout = QVBoxLayout(stats_box)
        # Défilement : si le panneau est plus étroit ou plus bas que le tableau,
        # rien n'est coupé (le tableau reste entier, avec des barres de défilement).
        preview_scroll = QScrollArea()
        preview_scroll.setWidgetResizable(True)
        preview_scroll.setFrameShape(QFrame.NoFrame)
        preview_scroll.setWidget(self.preview_label)
        stats_layout.addWidget(preview_scroll, stretch=1)
        self.status_label = QLabel("")
        self.status_label.setTextFormat(Qt.RichText)
        self.status_label.setWordWrap(True)
        stats_layout.addWidget(self.status_label)
        body.addWidget(stats_box, stretch=1)

        apply_btn = QPushButton("Recalculer les statistiques depuis la composition")
        apply_btn.setToolTip("Réécrit l'onglet « Statistiques » à partir de la grille "
                             "(utile après une édition manuelle).")
        apply_btn.clicked.connect(self._on_apply_composition)
        outer.addWidget(apply_btn)
        return tab

    def _fill_palette(self) -> None:
        self.palette.clear()
        by_group: dict[str, list[tuple[str, composition.BattalionDef]]] = {}
        for uid, b in composition.BATTALIONS.items():
            by_group.setdefault(b.group, []).append((uid, b))
        order = [g for g in GROUP_LABELS if g in by_group] + \
                [g for g in by_group if g not in GROUP_LABELS]
        for group in order:
            top = QTreeWidgetItem([GROUP_LABELS.get(group, group)])
            top.setFlags(Qt.ItemIsEnabled)
            self.palette.addTopLevelItem(top)
            for uid, b in sorted(by_group[group], key=lambda kv: kv[1].nom):
                item = QTreeWidgetItem([b.nom])
                item.setData(0, Qt.UserRole, uid)
                item.setToolTip(0, _unit_tooltip(b))
                top.addChild(item)
            top.setExpanded(True)

    def _on_palette_select(self, item, _prev=None) -> None:
        uid = item.data(0, Qt.UserRole) if item is not None else None
        self.brush = uid
        b = composition.BATTALIONS.get(uid) if uid else None
        if b is None:
            self.brush_label.setText("Aucune unité sélectionnée.")
        elif b.line:
            self.brush_label.setText(f"Pinceau : <b>{b.nom}</b> → cases de la grille.")
        elif b.regimental:
            seuils = ", ".join(str(n) for n in composition.REGIMENTAL_REQUIRED)
            self.brush_label.setText(f"Pinceau : <b>{b.nom}</b> → soutien régimentaire, "
                                     f"sous une colonne (rangées à partir de {seuils} "
                                     f"bataillons).")
        else:
            self.brush_label.setText(f"Pinceau : <b>{b.nom}</b> → emplacements de soutien.")

    # ---------------------------------------------------------- composition

    def _line_brush(self) -> str | None:
        b = composition.BATTALIONS.get(self.brush) if self.brush else None
        return self.brush if b is not None and b.line else None

    def _place_line(self, index: int) -> None:
        uid = self._line_brush()
        if uid is None:
            self._say("Choisissez d'abord un bataillon de ligne dans la palette.")
            return
        # une seule catégorie de bataillons par colonne (règle du jeu)
        col = index // GRID_ROWS
        others = [b for i, b in enumerate(self.slots[col * GRID_ROWS:(col + 1) * GRID_ROWS])
                  if b and col * GRID_ROWS + i != index]
        clash = {composition.column_category(b) for b in others} \
            - {composition.column_category(uid)}
        if clash:
            self._say(f"Colonne {col + 1} : une seule catégorie de bataillons "
                      f"(déjà : {composition._category_names(clash)}). "
                      f"Videz la colonne ou choisissez-en une autre.")
            return
        self.slots[index] = uid
        self._refresh_composition()

    def _clear_line(self, index: int) -> None:
        self.slots[index] = None
        self._refresh_composition()

    def _fill_column(self, col: int) -> None:
        uid = self._line_brush()
        if uid is None:
            self._say("Choisissez d'abord un bataillon de ligne dans la palette.")
            return
        for row in range(GRID_ROWS):
            self.slots[col * GRID_ROWS + row] = uid
        self._refresh_composition()

    def _clear_all(self) -> None:
        self.slots = [None] * composition.MAX_LINE_BATTALIONS
        self.support_slots = [None] * MAX_SUPPORT_COMPANIES
        self.regimental_slots = [None] * composition.MAX_REGIMENTAL_SUPPORTS
        self._refresh_composition()

    def _place_regimental(self, index: int) -> None:
        b = composition.BATTALIONS.get(self.brush) if self.brush else None
        if b is None or not b.regimental:
            self._say("Choisissez d'abord un soutien régimentaire dans la palette.")
            return
        problem = composition.regimental_problem(self.slots, index, self.brush)
        if problem:
            self._say(problem)
            return
        self.regimental_slots[index] = self.brush
        self._refresh_composition()

    def _clear_regimental(self, index: int) -> None:
        self.regimental_slots[index] = None
        self._refresh_composition()

    def _place_support(self, index: int) -> None:
        b = composition.BATTALIONS.get(self.brush) if self.brush else None
        if b is None or b.line or b.regimental:
            self._say("Choisissez d'abord une compagnie de soutien dans la palette.")
            return
        others = [s for i, s in enumerate(self.support_slots) if s and i != index]
        if self.brush in others:
            self._say(f"« {b.nom} » est déjà dans la division.")
            return
        blocker = composition.blocked_by(self.brush, others)
        if blocker is not None:
            self._say(f"« {b.nom} » est incompatible avec "
                      f"« {composition.BATTALIONS[blocker].nom} » (même famille).")
            return
        self.support_slots[index] = self.brush
        self._refresh_composition()

    def _clear_support(self, index: int) -> None:
        self.support_slots[index] = None
        self._refresh_composition()

    def _say(self, message: str) -> None:
        self.status_label.setText(f"<span style='color:#d9822b'>{message}</span>")

    def _collect_composition(self) -> tuple[list[str], list[str]]:
        return (composition.list_from_slots(self.slots),
                [s for s in self.support_slots if s])

    def _collect_regimental(self) -> list[str]:
        return [r for r in self.regimental_slots if r]

    def _equipment(self) -> str:
        return composition.normalize_equipment(self.equipment_combo.currentData())

    def _country(self) -> str:
        return composition.normalize_country(self.country_combo.currentData())

    def _on_equipment_changed(self, _index: int = 0) -> None:
        if not self._loading:
            self._refresh_composition()

    def _refresh_composition(self, apply_stats: bool = True) -> None:
        """Redessine la grille et recalcule l'aperçu. Avec ``apply_stats``,
        les statistiques de l'onglet manuel suivent la composition."""
        for cell, uid in zip(self.cells, self.slots):
            cell.show_unit(uid)
        for cell, uid in zip(self.support_cells, self.support_slots):
            cell.show_unit(uid)
        for cell, uid in zip(self.regimental_cells, self.regimental_slots):
            cell.show_unit(uid)
        self.status_label.setText("")
        self.preview_label.setWordWrap(False)
        battalions, supports = self._collect_composition()
        regimental = self._collect_regimental()
        self.terrain_label.setText(self._format_terrain(battalions, supports, regimental))
        if not battalions and not supports and not regimental:
            self.preview_label.setText("Composition vide — mode manuel pur.")
            return
        problems = composition.validate(battalions, supports, regimental)
        if problems:
            self.preview_label.setText(
                "<span style='color:#d9534f'>⚠ " + "<br>⚠ ".join(problems) + "</span>")
            self.preview_label.setWordWrap(True)
            return
        stats, recon = composition.aggregate(battalions, supports, self._equipment(),
                                             regimental)
        info = composition.design_info(battalions, supports, self._equipment(), regimental)
        # Colonnes mélangées (ancien template) : signalées, sans bloquer le calcul.
        layout_problems = composition.grid_problems(self.slots, self.regimental_slots)
        self.status_label.setText(
            "<span style='color:#d9822b'>⚠ " + "<br>⚠ ".join(layout_problems) + "</span>"
            if layout_problems else "")
        names = composition.equipment_names(battalions, supports, self._equipment(),
                                            self._country(), regimental)
        self.preview_label.setText(self._format_preview(
            stats, recon, info, len(battalions), len(supports),
            self._equipment_year_text(), names))
        if apply_stats and not self._loading:
            self._apply_stats(stats, recon)

    def _equipment_year_text(self) -> str:
        """Année de la génération d'équipement (texte court pour l'aperçu)."""
        gen = composition.EQUIPMENT_GENERATIONS.get(self._equipment())
        return str(gen["year"]) if gen else composition.equipment_label(self._equipment())

    @staticmethod
    def _format_terrain(battalions: list[str], supports: list[str],
                        regimental: list[str]) -> str:
        modifiers = composition.terrain_modifiers(battalions, supports, regimental)
        if not modifiers:
            return "Aucun modificateur de terrain."
        names = {"attack": "Attaque", "defence": "Défense", "movement": "Mouvement"}
        rows = []
        for terrain, label in TERRAIN_LABELS.items():
            values = modifiers.get(terrain)
            if values:
                cells = "".join(f"<td align='right'>{values[k]:+.1%}</td>" if k in values
                                else "<td align='right'>—</td>" for k in names)
                rows.append(f"<tr><td>{label}&nbsp;&nbsp;</td>{cells}</tr>")
        head = "".join(f"<th align='right'>{n}</th>" for n in names.values())
        return (f"<p>Moyenne des bataillons de ligne + somme des compagnies "
                f"(informatif : non appliqué au combat).</p>"
                f"<table cellspacing='4'><tr><th></th>{head}</tr>{''.join(rows)}</table>")

    @staticmethod
    def _format_preview(stats: DivisionStats, recon: float,
                        info: composition.DesignInfo, n_line: int, n_supp: int,
                        equipment: str = "", names: list[str] = ()) -> str:
        rows = [
            ("Bataillons / soutiens", f"{n_line} / {n_supp}"),
            ("Équipement de", equipment),
            ("PV", f"{stats.hp:g}"),
            ("Organisation", f"{stats.organisation:g}"),
            ("Attaque douce", f"{stats.soft_attack:g}"),
            ("Attaque dure", f"{stats.hard_attack:g}"),
            ("Attaque aérienne", f"{stats.air_attack:g}"),
            ("Défense", f"{stats.defense:g}"),
            ("Percée", f"{stats.breakthrough:g}"),
            ("Blindage", f"{stats.armor:g}"),
            ("Perce-blindage", f"{stats.piercing:g}"),
            ("Dureté", f"{stats.hardness:.0%}"),
            ("Largeur de combat", f"{stats.width:g}"),
            ("Vitesse", f"{stats.speed:g} km/h"),
            ("Initiative", f"{stats.initiative:g}"),
            ("Reconnaissance", f"{recon:g}"),
            ("Effectif", f"{info.manpower:,.0f}".replace(",", " ")),
            ("Entraînement", f"{info.training_days:g} j"),
            ("Coût de production", f"{info.ic_cost:g} IC"),
            ("Ravitaillement", f"{info.supply_use:g}"),
            ("Carburant (cap. / conso)", f"{info.fuel_capacity:g} / {info.fuel_use:g}"),
        ]
        body = "".join(f"<tr><td>{k}&nbsp;&nbsp;</td><td align='right'><b>{v}</b></td></tr>"
                       for k, v in rows)
        materiel = ("<p><b>Matériel</b><br>" + "<br>".join(names) + "</p>") if names else ""
        return f"<table cellspacing='2'>{body}</table>{materiel}"

    def _apply_stats(self, stats: DivisionStats, recon: float) -> None:
        for attr, spin in self.stat_spins.items():
            spin.setValue(getattr(stats, attr))
        self.recon_spin.setValue(recon)

    def _on_apply_composition(self) -> None:
        battalions, supports = self._collect_composition()
        regimental = self._collect_regimental()
        problems = composition.validate(battalions, supports, regimental)
        if problems:
            QMessageBox.warning(self, "Composition invalide", "\n".join(problems))
            return
        stats, recon = composition.aggregate(battalions, supports, self._equipment(),
                                             regimental)
        self._apply_stats(stats, recon)
        self._say("Statistiques recalculées depuis la composition.")

    # ------------------------------------------------------------- helpers

    ROLE_FOLDER = Qt.UserRole + 1     # chemin d'un dossier (nœud de dossier)

    def _refresh_list(self, select: str | None = None) -> None:
        """Reconstruit l'arbre. ``select`` : nom d'une division à sélectionner
        (son dossier est déplié)."""
        tree = self.template_tree
        # mémoriser les dossiers dépliés avant de tout reconstruire
        for item in self._folder_items():
            path = item.data(0, self.ROLE_FOLDER)
            (self._expanded.add if item.isExpanded() else self._expanded.discard)(path)
        if tree.topLevelItemCount() and tree.topLevelItem(0).data(0, self.ROLE_FOLDER) == "\0fav":
            self._favorites_expanded = tree.topLevelItem(0).isExpanded()
        tree.blockSignals(True)
        tree.clear()
        templates = sorted(self.store.list_templates(),
                           key=lambda t: (t.folder.lower(), t.name.lower()))

        favorites = [t for t in templates if t.favorite]
        if favorites:
            top = QTreeWidgetItem(["★ Favoris"])
            top.setData(0, self.ROLE_FOLDER, "\0fav")
            for template in sorted(favorites, key=lambda t: t.name.lower()):
                child = self._template_item(template)
                child.setText(0, f"★ {template.name}"
                              + (f"   ({template.folder})" if template.folder else ""))
                top.addChild(child)
            tree.addTopLevelItem(top)
            top.setExpanded(self._favorites_expanded)

        nodes: dict[str, QTreeWidgetItem] = {}
        for folder in sorted(set(self.store.folders()), key=lambda f: (f.count("/"), f.lower())):
            node = QTreeWidgetItem([folder.rsplit("/", 1)[-1]])
            node.setData(0, self.ROLE_FOLDER, folder)
            parent = nodes.get(folder.rpartition("/")[0]) if "/" in folder else None
            (parent.addChild if parent else tree.addTopLevelItem)(node)
            nodes[folder] = node
        # tri des nœuds frères par nom
        for template in templates:
            item = self._template_item(template)
            if template.favorite:
                item.setText(0, f"★ {template.name}")
            node = nodes.get(template.folder)
            (node.addChild if node else tree.addTopLevelItem)(item)

        chosen = None
        if select:
            chosen = self._find_template_item(select)
            if chosen is not None:
                parent = chosen.parent()
                while parent is not None:
                    self._expanded.add(parent.data(0, self.ROLE_FOLDER))
                    parent = parent.parent()
        for path, node in nodes.items():
            node.setExpanded(path in self._expanded)
        tree.blockSignals(False)
        if chosen is not None:
            tree.setCurrentItem(chosen)

    def _template_item(self, template: DivisionTemplate) -> QTreeWidgetItem:
        item = QTreeWidgetItem([template.name])
        item.setData(0, Qt.UserRole, template)
        return item

    def _folder_items(self) -> list[QTreeWidgetItem]:
        """Nœuds de dossier réels (hors « Favoris »)."""
        found = []

        def walk(item):
            path = item.data(0, self.ROLE_FOLDER)
            if path and path != "\0fav":
                found.append(item)
            for i in range(item.childCount()):
                walk(item.child(i))

        for i in range(self.template_tree.topLevelItemCount()):
            walk(self.template_tree.topLevelItem(i))
        return found

    def _find_template_item(self, name: str) -> QTreeWidgetItem | None:
        """Division ``name`` dans son dossier (pas dans « Favoris »)."""
        stack = [self.template_tree.topLevelItem(i)
                 for i in range(self.template_tree.topLevelItemCount())]
        while stack:
            item = stack.pop(0)
            if item.data(0, self.ROLE_FOLDER) == "\0fav":
                continue
            template = item.data(0, Qt.UserRole)
            if template is not None and template.name == name:
                return item
            stack.extend(item.child(i) for i in range(item.childCount()))
        return None

    def _current_template(self) -> DivisionTemplate | None:
        item = self.template_tree.currentItem()
        return item.data(0, Qt.UserRole) if item is not None else None

    def _current_folder(self) -> str:
        """Dossier de la sélection : le dossier choisi, ou celui de la division
        choisie ; racine si rien (ou « Favoris »)."""
        item = self.template_tree.currentItem()
        if item is None:
            return ""
        path = item.data(0, self.ROLE_FOLDER)
        if path and path != "\0fav":
            return path
        template = item.data(0, Qt.UserRole)
        return template.folder if template is not None else ""

    def _load_form(self, template: DivisionTemplate) -> None:
        self.current = template
        self.name_edit.setText(template.name)
        self.folder_edit.setText(template.folder)
        idx = self.experience_combo.findData(template.experience)
        self.experience_combo.setCurrentIndex(max(idx, 0))
        self.equipment_combo.blockSignals(True)
        self.equipment_combo.setCurrentIndex(
            max(self.equipment_combo.findData(template.equipment), 0))
        self.equipment_combo.blockSignals(False)
        self.country_combo.blockSignals(True)
        self.country_combo.setCurrentIndex(max(self.country_combo.findData(template.country), 0))
        self.country_combo.blockSignals(False)
        self.recon_spin.setValue(template.recon)
        for attr, spin in self.stat_spins.items():
            spin.setValue(getattr(template.stats, attr))
        # La composition est chargée sans toucher aux stats enregistrées
        # (un template peut avoir des stats manuelles).
        self._loading = True
        self.slots = list(template.grid) if len(template.grid) == composition.MAX_LINE_BATTALIONS \
            else composition.slots_from_list(template.battalions)
        self.support_slots = (list(template.support_companies) + [None] * MAX_SUPPORT_COMPANIES
                              )[:MAX_SUPPORT_COMPANIES]
        size = composition.MAX_REGIMENTAL_SUPPORTS
        self.regimental_slots = (list(template.regimental) + [None] * size)[:size]
        self._refresh_composition(apply_stats=False)
        self._loading = False

    # ------------------------------------------------------------- slots

    def _on_select(self, item, _prev=None) -> None:
        template = item.data(0, Qt.UserRole) if item is not None else None
        if template is not None:
            self._load_form(template)
        self._update_favorite_button()

    def _update_favorite_button(self) -> None:
        template = self._current_template()
        self.favorite_btn.setText("☆ Retirer des favoris" if template and template.favorite
                                  else "★ Favori")

    def _on_new(self) -> None:
        self._load_form(DivisionTemplate(name="Nouvelle division",
                                         folder=self._current_folder()))

    def _on_duplicate(self) -> None:
        template = self._current_template()
        if template is None:
            return
        copy = self.store.duplicate(template.name)
        if copy:
            self._refresh_list(select=copy.name)

    def _on_rename(self) -> None:
        template = self._current_template()
        if template is None:
            return
        new_name, ok = QInputDialog.getText(self, "Renommer", "Nouveau nom :",
                                            text=template.name)
        if ok and new_name.strip() and new_name != template.name:
            self.store.rename(template.name, new_name.strip())
            self._refresh_list(select=new_name.strip())

    def _on_delete(self) -> None:
        template = self._current_template()
        if template is None:
            return
        if QMessageBox.question(self, "Supprimer",
                                f"Supprimer « {template.name} » ?") == QMessageBox.Yes:
            self.store.delete(template.name)
            self._refresh_list()

    def _on_toggle_favorite(self) -> None:
        template = self._current_template()
        if template is None:
            return
        self.store.set_favorite(template.name, not template.favorite)
        self._refresh_list(select=template.name)

    def _on_move(self) -> None:
        template = self._current_template()
        if template is None:
            return
        choices = ["(racine)"] + self.store.folders()
        current = choices.index(template.folder) if template.folder in choices else 0
        folder, ok = QInputDialog.getItem(
            self, "Déplacer la division", f"Dossier de « {template.name} » :",
            choices, current, True)
        if not ok:
            return
        self.store.move(template.name, "" if folder == "(racine)" else folder)
        self._refresh_list(select=template.name)

    def _on_new_folder(self) -> None:
        parent = self._current_folder()
        where = f" dans « {parent} »" if parent else ""
        name, ok = QInputDialog.getText(self, "Nouveau dossier",
                                        f"Nom du dossier{where} :")
        if ok and name.strip():
            created = self.store.create_folder(f"{parent}/{name}" if parent else name)
            if created:
                self._expanded.add(created)
                self._expanded.update(created.rsplit("/", i)[0]
                                      for i in range(1, created.count("/") + 1))
                self._refresh_list()

    def _selected_folder(self) -> str:
        """Dossier réellement sélectionné dans l'arbre (pas une division)."""
        item = self.template_tree.currentItem()
        path = item.data(0, self.ROLE_FOLDER) if item is not None else None
        return path if path and path != "\0fav" else ""

    def _on_rename_folder(self) -> None:
        folder = self._selected_folder()
        if not folder:
            QMessageBox.information(self, "Dossier", "Sélectionnez d'abord un dossier.")
            return
        new, ok = QInputDialog.getText(self, "Renommer le dossier",
                                       "Nouveau chemin du dossier :", text=folder)
        if not ok or not new.strip() or new.strip() == folder:
            return
        if not self.store.rename_folder(folder, new.strip()):
            QMessageBox.warning(self, "Dossier", "Impossible : ce dossier existe déjà ou le "
                                "chemin est invalide.")
            return
        self._expanded = {new.strip() + p[len(folder):] if p == folder or p.startswith(folder + "/")
                          else p for p in self._expanded}
        self._refresh_list()

    def _on_delete_folder(self) -> None:
        folder = self._selected_folder()
        if not folder:
            QMessageBox.information(self, "Dossier", "Sélectionnez d'abord un dossier.")
            return
        if QMessageBox.question(self, "Supprimer le dossier",
                                f"Supprimer le dossier vide « {folder} » ?") != QMessageBox.Yes:
            return
        if not self.store.delete_folder(folder):
            QMessageBox.warning(self, "Dossier non vide",
                                "Ce dossier contient encore des divisions : déplacez-les "
                                "ou supprimez-les d'abord.")
            return
        self._refresh_list()

    def _on_save(self) -> None:
        name = self.name_edit.text().strip()
        if not name:
            QMessageBox.warning(self, "Nom manquant", "Donnez un nom au template.")
            return
        battalions, supports = self._collect_composition()
        regimental = self._collect_regimental()
        if battalions or supports or regimental:
            problems = composition.validate_grid(self.slots, supports, self.regimental_slots)
            if problems:
                QMessageBox.warning(self, "Composition invalide", "\n".join(problems))
                return
        stats = DivisionStats(**{attr: spin.value() for attr, spin in self.stat_spins.items()})
        template = DivisionTemplate(
            name=name,
            stats=stats,
            experience=self.experience_combo.currentData(),
            recon=self.recon_spin.value(),
            battalions=battalions,
            support_companies=supports,
            grid=list(self.slots) if battalions else [],
            equipment=self._equipment(),
            country=self._country(),
            regimental=list(self.regimental_slots) if regimental else [],
            folder=normalize_folder(self.folder_edit.text()),
            favorite=bool(self.store.get(name) and self.store.get(name).favorite),
        )
        self.store.save(template)
        self.current = template
        self._refresh_list(select=name)
        QMessageBox.information(self, "Enregistré", f"Template « {name} » enregistré.")
