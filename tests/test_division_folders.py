"""Dossiers et favoris des divisions : stockage, concepteur, liste des camps."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from engine.division import DivisionTemplate
from persistence.divisions import DivisionStore, normalize_folder


@pytest.fixture
def store(tmp_path):
    s = DivisionStore(tmp_path / "divisions")
    s.save(DivisionTemplate(name="Alpha", folder="Infanterie/1990"))
    s.save(DivisionTemplate(name="Beta", folder="Blindée"))
    s.save(DivisionTemplate(name="Gamma"))
    return s


# ---------------------------------------------------------------- stockage

def test_normalize_folder():
    assert normalize_folder(r"A\B//C/") == "A/B/C"
    assert normalize_folder("../x/./y") == "x/y"
    assert normalize_folder("  ") == ""
    assert "?" not in normalize_folder("a?b")


def test_favorite_roundtrip_and_old_files(store):
    assert store.favorites() == []
    assert store.set_favorite("Beta") and store.get("Beta").favorite
    assert [t.name for t in store.favorites()] == ["Beta"]
    raw = (store.root / "Blindée" / "Beta.json").read_text(encoding="utf-8")
    assert '"Favori": true' in raw
    store.set_favorite("Beta", False)
    assert "Favori" not in (store.root / "Blindée" / "Beta.json").read_text(encoding="utf-8")
    assert not store.set_favorite("Inconnue")
    # un ancien fichier (sans la clé « Favori ») se lit comme non favori
    assert not store.get("Gamma").favorite


def test_duplicate_is_not_favorite_and_save_keeps_folder(store):
    store.set_favorite("Alpha")
    copy = store.duplicate("Alpha")
    assert copy.folder == "Infanterie/1990" and not copy.favorite
    assert not store.get(copy.name).favorite and store.get("Alpha").favorite


def test_move_division(store):
    assert store.move("Gamma", "Blindée/Lourds")
    assert store.get("Gamma").folder == "Blindée/Lourds"
    assert not (store.root / "Gamma.json").exists()
    assert store.move("Gamma", "")
    assert store.get("Gamma").folder == "" and (store.root / "Gamma.json").exists()
    assert not store.move("Inconnue", "X")


def test_folder_create_rename_delete(store):
    assert store.create_folder("Vide/Sous") == "Vide/Sous"
    assert "Vide/Sous" in store.folders()
    assert store.create_folder("  ") is None
    # renommer : le contenu suit
    assert store.rename_folder("Infanterie", "Fantassins")
    assert store.get("Alpha").folder == "Fantassins/1990"
    # refus : destination existante, dans soi-même, source absente
    assert not store.rename_folder("Fantassins", "Blindée")
    assert not store.rename_folder("Fantassins", "Fantassins/Sous")
    assert not store.rename_folder("Absent", "X")
    # supprimer : seulement si vide
    assert not store.delete_folder("Blindée")
    assert store.get("Beta") is not None
    assert store.delete_folder("Vide")
    assert "Vide" not in store.folders() and "Vide/Sous" not in store.folders()
    assert not store.delete_folder("")


# ------------------------------------------------------- liste des camps

def test_grouped_templates_favorites_first(store):
    from gui.division_folders import FAVORITES_LABEL, ROOT_LABEL, grouped_templates
    store.set_favorite("Alpha")
    sections = grouped_templates(store.list_templates())
    titles = [title for title, _ in sections]
    assert titles == [FAVORITES_LABEL, "Blindée", "Infanterie/1990", ROOT_LABEL]
    assert [t.name for t in sections[0][1]] == ["Alpha"]


def test_template_combo_sections_not_selectable(store):
    pytest.importorskip("PySide6")
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QComboBox
    from gui.division_folders import fill_template_combo
    QApplication.instance() or QApplication([])
    store.set_favorite("Gamma")
    combo = QComboBox()
    fill_template_combo(combo, store.list_templates())
    # un titre n'est pas sélectionnable ; la sélection initiale est une division
    assert combo.currentData() is not None
    header = combo.model().item(0)
    assert header.flags() == Qt.NoItemFlags and combo.itemText(0) == "★ Favoris"
    # la division choisie est conservée quand la liste est reconstruite
    index = combo.findText("    Beta")
    combo.setCurrentIndex(index)
    fill_template_combo(combo, store.list_templates())
    assert combo.currentData().name == "Beta"
