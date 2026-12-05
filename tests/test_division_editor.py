"""Concepteur de division (GUI) Millennium Dawn : grille, soutien, stats en direct."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMessageBox

from engine import composition
from engine.division import DivisionTemplate
from gui.division_editor import DivisionEditor
from persistence.divisions import DivisionStore

ROWS = composition.REGIMENTAL_ROWS


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def editor(app, tmp_path):
    store = DivisionStore(tmp_path / "divisions")
    store.save(DivisionTemplate(
        name="Infanterie légère 7-2", battalions=["L_Inf_Bat"] * 7 + ["Arty_Bat"] * 2,
        support_companies=["L_Engi_Comp", "communications_company"]))
    ed = DivisionEditor(store)
    ed._refresh_list(select="Infanterie légère 7-2")
    return ed


def _pick(ed, uid):
    for g in range(ed.palette.topLevelItemCount()):
        top = ed.palette.topLevelItem(g)
        for c in range(top.childCount()):
            if top.child(c).data(0, Qt.UserRole) == uid:
                ed.palette.setCurrentItem(top.child(c))
                return
    raise KeyError(uid)


def test_loading_a_template_fills_the_grid_without_touching_stats(editor):
    assert [s for s in editor.slots if s] == ["L_Inf_Bat"] * 7 + ["Arty_Bat"] * 2
    assert editor.slots[10] == "Arty_Bat"         # une catégorie par colonne
    assert [s for s in editor.support_slots if s] == ["L_Engi_Comp", "communications_company"]
    assert editor.stat_spins["hp"].value() == 0   # stats enregistrées conservées


def test_editing_the_grid_updates_stats_live(editor):
    _pick(editor, "L_Inf_Bat")
    editor._place_line(24)
    expected, recon = composition.aggregate(*editor._collect_composition())
    assert editor.stat_spins["hp"].value() == pytest.approx(expected.hp)
    editor._clear_line(24)
    expected, _ = composition.aggregate(*editor._collect_composition())
    assert editor.stat_spins["hp"].value() == pytest.approx(expected.hp)


def test_fill_column_and_clear_all(editor):
    _pick(editor, "armor_Bat")
    editor._fill_column(4)
    assert editor.slots[20:25] == ["armor_Bat"] * 5
    editor._clear_all()
    assert not any(editor.slots) and not any(editor.support_slots)
    assert not any(editor.regimental_slots)


def test_support_rules_are_enforced(editor):
    _pick(editor, "H_Engi_Comp")
    editor._place_support(3)                     # génie déjà présent : même famille
    assert editor.support_slots[3] is None
    assert "incompatible" in editor.status_label.text()
    _pick(editor, "combat_maintenance_company")
    editor._place_support(3)
    assert editor.support_slots[3] == "combat_maintenance_company"
    _pick(editor, "L_Inf_Bat")                   # une unité de ligne ne va pas en soutien
    editor._place_support(4)
    assert editor.support_slots[4] is None


def test_a_column_holds_a_single_battalion_category(editor):
    _pick(editor, "armor_Bat")
    editor._place_line(4)                        # colonne 1 : infanterie
    assert editor.slots[4] == "L_Inf_Bat"
    assert "une seule catégorie" in editor.status_label.text()
    _pick(editor, "armor_Bat")
    editor._place_line(20)                       # colonne vide : accepté
    assert editor.slots[20] == "armor_Bat"


def test_regimental_support_rows(editor, monkeypatch):
    _pick(editor, "AT_company")
    editor._place_support(4)                     # pas dans les emplacements de division
    assert editor.support_slots[4] is None
    editor._place_regimental(4 * ROWS)           # colonne 5 vide : refusé
    assert editor.regimental_slots[4 * ROWS] is None
    editor._place_regimental(0 * ROWS + 2)       # colonne 1 (5 fantassins), rangée 3
    assert editor.regimental_slots[2] == "AT_company"
    editor._place_regimental(1 * ROWS + 2)       # colonne 2 (2 fantassins), rangée 3 : refusé
    assert editor.regimental_slots[ROWS + 2] is None
    assert "5 bataillons" in editor.status_label.text()
    expected, _ = composition.aggregate(*editor._collect_composition(), "basic", ["AT_company"])
    assert editor.stat_spins["hp"].value() == pytest.approx(expected.hp)
    editor.name_edit.setText("Régimentaire")
    monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: None))
    editor._on_save()
    saved = editor.store.get("Régimentaire")
    assert saved.regimental[2] == "AT_company" and len(saved.regimental) == 5 * ROWS
    editor._on_new()
    editor._load_form(saved)
    assert editor.regimental_slots[2] == "AT_company"


def test_equipment_year_and_country_names(editor, monkeypatch):
    _pick(editor, "armor_Bat")
    editor._fill_column(4)
    editor.equipment_combo.setCurrentIndex(editor.equipment_combo.findData("1995"))
    editor.country_combo.setCurrentIndex(editor.country_combo.findData("FRA"))
    expected, _ = composition.aggregate(*editor._collect_composition(), "1995")
    assert editor.stat_spins["soft_attack"].value() == pytest.approx(expected.soft_attack)
    assert "AMX-56 Leclerc" in editor.preview_label.text()
    assert "<td>Équipement de&nbsp;&nbsp;</td><td align='right'><b>1995</b>" in editor.preview_label.text()
    editor.name_edit.setText("Leclerc")
    monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: None))
    editor._on_save()
    saved = editor.store.get("Leclerc")
    assert (saved.equipment, saved.country) == ("1995", "FRA")
    editor._on_new()
    editor._load_form(saved)
    assert editor.country_combo.currentData() == "FRA"


def test_terrain_tab_follows_the_composition(editor):
    assert "Forêt" in editor.terrain_label.text()
    editor._clear_all()
    assert "Aucun modificateur" in editor.terrain_label.text()


# ------------------------------------------------- dossiers et favoris (arbre)

def _tree_texts(ed):
    out = []

    def walk(item, depth):
        out.append("  " * depth + item.text(0))
        for i in range(item.childCount()):
            walk(item.child(i), depth + 1)

    for i in range(ed.template_tree.topLevelItemCount()):
        walk(ed.template_tree.topLevelItem(i), 0)
    return out


def test_tree_favorites_and_folders(editor):
    store = editor.store
    store.save(DivisionTemplate(name="Rangée", folder="Blindée/Lourds"))
    editor._refresh_list()
    texts = _tree_texts(editor)
    assert "★ Favoris" not in texts                      # aucun favori pour l'instant
    assert "Blindée" in texts and "  Lourds" in texts
    editor._refresh_list(select="Rangée")
    assert editor._current_template().name == "Rangée"
    assert editor._current_folder() == "Blindée/Lourds"
    # favori : étoile, entrée « Favoris » en tête, bouton qui change de texte
    editor._on_toggle_favorite()
    texts = _tree_texts(editor)
    assert texts[0] == "★ Favoris" and "★ Rangée" in "".join(texts)
    assert editor.favorite_btn.text().startswith("☆")
    editor._on_toggle_favorite()
    assert "★ Favoris" not in _tree_texts(editor)


def test_tree_new_division_goes_in_selected_folder(editor):
    editor.store.create_folder("Blindée")
    editor._refresh_list()
    for item in editor._folder_items():
        if item.data(0, editor.ROLE_FOLDER) == "Blindée":
            editor.template_tree.setCurrentItem(item)
    editor._on_new()
    assert editor.folder_edit.text() == "Blindée"


def test_saving_keeps_the_favorite_star(editor, monkeypatch):
    editor.store.set_favorite("Infanterie légère 7-2")
    editor._refresh_list(select="Infanterie légère 7-2")
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
    editor._on_save()
    assert editor.store.get("Infanterie légère 7-2").favorite
