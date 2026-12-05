"""Concepteur de division (GUI) : grille 5×5, soutien, stats en direct."""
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


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def editor(app, tmp_path):
    store = DivisionStore(tmp_path / "divisions")
    store.save(DivisionTemplate(
        name="Infanterie 7-2", battalions=["infantry"] * 7 + ["artillery"] * 2,
        support_companies=["engineer", "recon", "signal"]))
    ed = DivisionEditor(store)
    ed._refresh_list(select="Infanterie 7-2")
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
    assert [s for s in editor.slots if s] == ["infantry"] * 7 + ["artillery"] * 2
    assert [s for s in editor.support_slots if s] == ["engineer", "recon", "signal"]
    # stats enregistrées du template (vides) conservées au chargement
    assert editor.stat_spins["hp"].value() == 0


def test_editing_the_grid_updates_stats_live(editor):
    _pick(editor, "infantry")
    editor._place_line(24)                       # dernière case
    expected, recon = composition.aggregate(*editor._collect_composition())
    assert editor.stat_spins["hp"].value() == pytest.approx(expected.hp)
    assert editor.recon_spin.value() == pytest.approx(recon)
    editor._clear_line(24)
    expected, _ = composition.aggregate(*editor._collect_composition())
    assert editor.stat_spins["hp"].value() == pytest.approx(expected.hp)
    assert expected.hp == pytest.approx(7 * 25 + 2 * 1.6 + 2 + 2 + 1)   # génie, reco, transmissions


def test_fill_column_and_clear_all(editor):
    _pick(editor, "medium_tank")
    editor._fill_column(4)
    assert editor.slots[20:25] == ["medium_tank"] * 5
    editor._clear_all()
    assert not any(editor.slots) and not any(editor.support_slots)


def test_support_rules_are_enforced(editor):
    _pick(editor, "armored_signal")
    editor._place_support(3)                     # « signal » déjà présent : même famille
    assert editor.support_slots[3] is None
    assert "incompatible" in editor.status_label.text()
    _pick(editor, "maintenance")
    editor._place_support(3)
    assert editor.support_slots[3] == "maintenance"
    _pick(editor, "infantry")                    # une unité de ligne ne va pas en soutien
    editor._place_support(4)
    assert editor.support_slots[4] is None


def test_save_persists_grid_layout(editor, monkeypatch):
    _pick(editor, "heavy_tank")
    editor._place_line(24)
    editor.name_edit.setText("Avec trou")
    monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: None))
    editor._on_save()
    saved = editor.store.get("Avec trou")
    assert saved.grid[24] == "heavy_tank" and saved.grid[9] is None
    assert saved.stats.hp == pytest.approx(editor.stat_spins["hp"].value())


def test_equipment_combo_recomputes_stats_and_is_saved(editor, monkeypatch):
    _pick(editor, "infantry")
    editor._place_line(24)                       # recalcule les stats (équipement de base)
    soft_basic = editor.stat_spins["soft_attack"].value()
    editor.equipment_combo.setCurrentIndex(editor.equipment_combo.findData("1939"))
    expected, _ = composition.aggregate(*editor._collect_composition(), "1939")
    assert editor.stat_spins["soft_attack"].value() == pytest.approx(expected.soft_attack)
    # à la main : fantassins + canons (+10 % grâce à la reco) + génie + reco,
    # le génie et la reco suivant eux aussi l'équipement d'infanterie
    def company(uid, gen):
        return composition.with_equipment(composition.BATTALIONS[uid], gen).soft
    assert soft_basic == pytest.approx(
        8 * 3 + 2 * 26 * 1.1 + company("engineer", "basic") + company("recon", "basic"))
    assert editor.stat_spins["soft_attack"].value() == pytest.approx(
        8 * 9 + 2 * 30 * 1.1 + company("engineer", "1939") + company("recon", "1939"))
    assert "Équipement de 1939" in editor.preview_label.text()

    editor.name_edit.setText("Équipée 1939")
    monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: None))
    editor._on_save()
    saved = editor.store.get("Équipée 1939")
    assert saved.equipment == "1939"
    assert saved.stats.soft_attack == pytest.approx(expected.soft_attack)
    # rechargement : le sélecteur reprend la génération sans toucher aux stats
    editor._on_new()
    assert editor.equipment_combo.currentData() == "basic"
    editor._load_form(saved)
    assert editor.equipment_combo.currentData() == "1939"
    assert editor.stat_spins["soft_attack"].value() == pytest.approx(saved.stats.soft_attack)


def test_a_column_holds_a_single_battalion_category(editor):
    # la colonne 1 contient de l'infanterie : un char y est refusé
    _pick(editor, "medium_tank")
    editor._place_line(4)
    assert editor.slots[4] == "infantry"          # case inchangée
    assert "une seule catégorie" in editor.status_label.text()
    _pick(editor, "mountain")                     # même catégorie : accepté
    editor._place_line(4)
    assert editor.slots[4] == "mountain"
    _pick(editor, "medium_tank")                  # colonne vide : accepté
    editor._place_line(20)
    assert editor.slots[20] == "medium_tank"


def test_regimental_support_slots(editor, monkeypatch):
    _pick(editor, "field_guns")
    editor._place_support(4)                      # pas dans les emplacements de division
    assert editor.support_slots[4] is None
    editor._place_regimental(4)                   # colonne 5 vide : refusé
    assert editor.regimental_slots[4] is None and "3 bataillons" in editor.status_label.text()
    editor._place_regimental(0)                   # colonne 1 : 5 fantassins
    assert editor.regimental_slots[0] == "field_guns"
    expected, _ = composition.aggregate(*editor._collect_composition(), "basic",
                                        ["field_guns"])
    assert editor.stat_spins["soft_attack"].value() == pytest.approx(expected.soft_attack)
    editor.name_edit.setText("Régimentaire")
    monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: None))
    editor._on_save()
    saved = editor.store.get("Régimentaire")
    assert saved.regimental == ["field_guns", None, None, None, None]
    editor._on_new()
    editor._load_form(saved)
    assert editor.regimental_slots[0] == "field_guns"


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
    editor.store.set_favorite("Infanterie 7-2")
    editor._refresh_list(select="Infanterie 7-2")
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
    editor._on_save()
    assert editor.store.get("Infanterie 7-2").favorite
