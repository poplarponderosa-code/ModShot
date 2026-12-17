"""One-time tips: shown the first time they're useful, gone for good after "Got it"."""
from __future__ import annotations

from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton

from .context import AppContext

MOVE_LAYER = "move-layer"


class Tip(QFrame):
    """A small card at the bottom of a widget. It never blocks what's behind it and
    stays until it's answered; `show_once` does nothing after that."""

    def __init__(self, ctx: AppContext, key: str, text: str, parent):
        super().__init__(parent)
        self.ctx, self.key = ctx, key
        self.setObjectName("ExportCard")
        self.setAccessibleName(text)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 10, 10, 10)
        lay.setSpacing(14)
        lay.addWidget(QLabel(text))
        self.ok = QPushButton("Got it")
        self.ok.clicked.connect(self._got_it)
        lay.addWidget(self.ok)
        parent.installEventFilter(self)
        self.hide()

    def show_once(self):
        if self.key in self.ctx.settings.tips_seen or self.isVisible():
            return
        self.show()
        self.raise_()
        self._place()

    def _got_it(self):
        if self.key not in self.ctx.settings.tips_seen:
            self.ctx.settings.tips_seen.append(self.key)
            self.ctx.save()
        self.hide()

    def _place(self):
        self.adjustSize()
        p = self.parentWidget()
        self.move(max(0, (p.width() - self.width()) // 2), max(0, p.height() - self.height() - 16))

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Resize and self.isVisible():
            self._place()
        return False
