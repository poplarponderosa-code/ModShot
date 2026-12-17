"""Editing text right on the canvas: a small box next to the text that was double-clicked."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QRectF, Qt, Signal
from PySide6.QtWidgets import QFrame, QPlainTextEdit, QVBoxLayout

from .widgets import label

GAP = 14


class CanvasTextBox(QFrame):
    """The canvas shows every change as you type, in the text's own font. Esc, Ctrl+Enter or a
    click anywhere else closes it; what was typed stays (Ctrl+Z undoes it)."""
    typed = Signal(str)
    closed = Signal(str)                # the final text

    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("ExportCard")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 8)
        lay.setSpacing(4)
        self.edit = QPlainTextEdit()
        self.edit.setAccessibleName("Edit text")
        self.edit.setTabChangesFocus(True)
        self.edit.textChanged.connect(lambda: self.isVisible() and self.typed.emit(self.edit.toPlainText()))
        self.edit.installEventFilter(self)
        lay.addWidget(self.edit)
        self.hint = label("", muted=True)
        lay.addWidget(self.hint)
        self._one_line = False
        self.hide()

    def open(self, text: str, around: QRectF, one_line: bool, hint: str):
        """`around`: where the text is on the canvas. The box goes below it, or above."""
        self._one_line = one_line
        self.edit.setPlainText(text)
        self.hint.setText(hint)
        self.edit.setFixedHeight(40 if one_line else 78)
        self.setFixedWidth(min(380, max(240, self.parentWidget().width() - 24)))
        self.adjustSize()
        self.show()
        self.raise_()
        self.place(around)
        self.edit.selectAll()
        self.edit.setFocus()

    def place(self, around: QRectF):
        p = self.parentWidget()
        x = min(max(8, around.center().x() - self.width() / 2), p.width() - self.width() - 8)
        y = around.bottom() + GAP
        if y + self.height() > p.height() - 8:
            y = around.top() - GAP - self.height()
        self.move(int(x), int(min(max(8, y), p.height() - self.height() - 8)))

    def finish(self):
        if self.isVisible():
            had_focus = self.edit.hasFocus()
            self.hide()
            self.closed.emit(self.edit.toPlainText())
            if had_focus:
                self.parentWidget().setFocus()

    def eventFilter(self, obj, event):
        if event.type() == QEvent.KeyPress:
            enter = event.key() in (Qt.Key_Return, Qt.Key_Enter)
            if event.key() == Qt.Key_Escape or enter and (self._one_line or event.modifiers() & Qt.ControlModifier):
                self.finish()
                return True
        elif event.type() == QEvent.FocusOut and event.reason() != Qt.PopupFocusReason:     # not for its own menu
            self.finish()
        return False

    def mousePressEvent(self, e):
        e.accept()                      # clicks beside the text don't reach the canvas
