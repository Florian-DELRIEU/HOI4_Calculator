"""Barre de victoire de la bataille, dans le style de celle du jeu : attaquant
(rouge) à gauche, défenseur (bleu) à droite, et une limite qui se rapproche du
camp qui perd."""
from __future__ import annotations

from PySide6.QtCore import Property, QEasingCurve, QPointF, QPropertyAnimation, QRectF, Qt
from PySide6.QtGui import (QBrush, QColor, QFont, QLinearGradient, QPainter,
                           QPainterPath, QPen, QPolygonF)
from PySide6.QtWidgets import QSizePolicy, QWidget

ATTACKER_COLOR = "#c0392b"   # rouge : attaquant
DEFENDER_COLOR = "#2e6fbd"   # bleu : défenseur


def _shade(color: str, factor: int) -> QColor:
    """Éclaircit (factor > 100) ou assombrit (factor < 100) une couleur."""
    return QColor(color).lighter(factor) if factor > 100 else QColor(color).darker(200 - factor)


class BalanceBar(QWidget):
    """Barre d'équilibre 0..100 (part de l'attaquant), avec pourcentages,
    repère central et déplacement progressif de la limite."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._target = 50.0
        self._shown = 50.0
        self.setMinimumHeight(30)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._anim = QPropertyAnimation(self, b"shown", self)
        self._anim.setDuration(250)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)

    # ------------------------------------------------------------- valeur
    def value(self) -> int:
        return round(self._target)

    def setValue(self, value: float) -> None:
        value = max(0.0, min(100.0, float(value)))
        if value == self._target:
            return
        self._target = value
        self._anim.stop()
        self._anim.setStartValue(self._shown)
        self._anim.setEndValue(value)
        self._anim.start()

    def _get_shown(self) -> float:
        return self._shown

    def _set_shown(self, value: float) -> None:
        self._shown = value
        self.update()

    shown = Property(float, _get_shown, _set_shown)

    # ------------------------------------------------------------ dessin
    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        full = QRectF(self.rect()).adjusted(1, 4, -1, -4)
        radius = full.height() / 2
        clip = QPainterPath()
        clip.addRoundedRect(full, radius, radius)

        split = full.left() + full.width() * self._shown / 100.0
        painter.save()
        painter.setClipPath(clip)
        left = QRectF(full.left(), full.top(), split - full.left(), full.height())
        right = QRectF(split, full.top(), full.right() - split, full.height())
        for rect, color in ((left, ATTACKER_COLOR), (right, DEFENDER_COLOR)):
            gradient = QLinearGradient(rect.topLeft(), rect.bottomLeft())
            gradient.setColorAt(0.0, _shade(color, 135))
            gradient.setColorAt(0.5, QColor(color))
            gradient.setColorAt(1.0, _shade(color, 70))
            painter.fillRect(rect, QBrush(gradient))
        # reflet sur la moitié haute
        shine = QLinearGradient(full.topLeft(), full.bottomLeft())
        shine.setColorAt(0.0, QColor(255, 255, 255, 60))
        shine.setColorAt(0.5, QColor(255, 255, 255, 0))
        painter.fillRect(full, QBrush(shine))
        # repère du milieu (50 %)
        mid = full.center().x()
        painter.setPen(QPen(QColor(255, 255, 255, 70), 1, Qt.DashLine))
        painter.drawLine(int(mid), int(full.top()), int(mid), int(full.bottom()))
        # pourcentages
        font = QFont(self.font())
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor(255, 255, 255, 235))
        attacker_pct, defender_pct = round(self._shown), 100 - round(self._shown)
        pad = radius * 0.8
        if left.width() > 52:
            painter.drawText(left.adjusted(pad, 0, -pad, 0),
                             Qt.AlignVCenter | Qt.AlignLeft, f"{attacker_pct} %")
        if right.width() > 52:
            painter.drawText(right.adjusted(pad, 0, -pad, 0),
                             Qt.AlignVCenter | Qt.AlignRight, f"{defender_pct} %")
        painter.restore()

        # limite mobile : trait clair et petites flèches haut/bas
        painter.setPen(QPen(QColor(255, 255, 255, 240), 2))
        painter.drawLine(int(split), int(full.top()) - 2, int(split), int(full.bottom()) + 2)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(255, 255, 255, 240))
        top, bottom = full.top(), full.bottom()
        for base, tip in ((top - 4, top + 1), (bottom + 4, bottom - 1)):
            painter.drawPolygon(QPolygonF([QPointF(split - 4, base),
                                           QPointF(split + 4, base),
                                           QPointF(split, tip)]))
        # contour
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(QColor(0, 0, 0, 150), 1))
        painter.drawPath(clip)
