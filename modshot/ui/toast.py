"""A short message at the bottom of the window that fades away."""
from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QTimer
from PySide6.QtWidgets import QFrame, QGraphicsOpacityEffect, QHBoxLayout, QLabel, QPushButton


class Toast(QFrame):
    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("ExportCard")
        self.setStyleSheet("QFrame#ExportCard { border-radius: 12px; }")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 10, 10, 10)
        lay.setSpacing(12)
        self.text = QLabel()
        self.text.setWordWrap(True)
        lay.addWidget(self.text, 1)
        self.action = QPushButton()
        self._action_cb = None
        self.action.clicked.connect(lambda: self._action_cb() if self._action_cb else None)
        lay.addWidget(self.action)
        from . import icons
        close = QPushButton()
        icons.set_icon(close, "close", 14)
        close.setFixedWidth(30)
        close.setToolTip("Close")
        close.setAccessibleName("Close message")
        close.clicked.connect(self.hide)
        lay.addWidget(close)
        self._effect = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self._effect)
        self._fade = QPropertyAnimation(self._effect, b"opacity", self)
        self._fade.setDuration(900)
        self._fade.setEasingCurve(QEasingCurve.InQuad)
        self._fade.finished.connect(self._faded)
        self._timer = QTimer(self, singleShot=True, timeout=self._start_fade)
        self.hide()

    def show_message(self, text: str, action_text: str = "", action=None, seconds: float = 8.0):
        self.text.setText(text)
        self._action_cb = action
        self.action.setVisible(bool(action_text))
        self.action.setText(action_text)
        self._fade.stop()
        self._effect.setOpacity(1.0)
        self.place()
        self.show()
        self.raise_()
        self._timer.start(int(seconds * 1000))

    def place(self):
        p = self.parentWidget()
        if p is None:
            return
        w = min(640, p.width() - 40)
        self.setFixedWidth(w)
        self.adjustSize()
        self.move((p.width() - w) // 2, p.height() - self.height() - 130)

    def enterEvent(self, e):          # keep it while the mouse is on it
        self._timer.stop()
        self._fade.stop()
        self._effect.setOpacity(1.0)

    def leaveEvent(self, e):
        self._timer.start(3000)

    def _start_fade(self):
        self._fade.setStartValue(1.0)
        self._fade.setEndValue(0.0)
        self._fade.start()

    def _faded(self):
        if self._effect.opacity() <= 0.01:
            self.hide()
