"""Point d'entrée du simulateur de bataille HOI4."""
import sys

from PySide6.QtWidgets import QApplication

from gui.battle_window import BattleWindow
from gui.theme import ThemeManager

VERSION = "0.1"


def ensure_default_templates() -> None:
    """Au premier lancement (exécutable vierge), crée les divisions d'exemple
    de Millennium Dawn (modèles de divisions de l'IA)."""
    from persistence.divisions import DivisionStore
    from persistence.examples import install
    store = DivisionStore()
    if not store.list_templates():
        install(store)


def main() -> int:
    from engine import settings
    settings.load()   # charge les paramètres utilisateur avant la fenêtre
    app = QApplication(sys.argv)
    app.setApplicationName("Simulateur de bataille HOI4 — Millennium Dawn")
    ensure_default_templates()
    theme = ThemeManager(app)
    window = BattleWindow(theme_manager=theme)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
