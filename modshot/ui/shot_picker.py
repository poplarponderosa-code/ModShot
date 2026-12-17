"""Pick shots for a mod: the Screenshots folder in Library's views. Exports are
hidden, and so are Photo Mode Overlay's rough previews (…_preview.jpg) and cropped
copies (…_crop.png): they belong with their clean shot, which is the one shown.

With `multi`, several shots can be picked: they're added in the order they
were clicked, and each selected shot shows its number (1, 2, 3…)."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QDialog, QFileDialog, QHBoxLayout, QPushButton, QVBoxLayout

from ..core import library
from .context import AppContext
from .shot_browser import Entry, ShotBrowser, view_buttons
from .widgets import label


def count_text(picked: int, limit: int) -> str:
    """What the top of the window says about how many more images can be picked (0 = no limit)."""
    if not limit:
        return f"{picked} selected" if picked else "Select the images to add"
    left = max(0, limit - picked)
    more = f"{left} more image{'s' if left != 1 else ''}"
    if not picked:
        return f"You can select up to {limit} image{'s' if limit != 1 else ''}"
    if not left:
        return f"{picked} selected · that's the most you can add"
    return f"{picked} selected · you can select {more}"


class ShotPicker(QDialog):
    def __init__(self, ctx: AppContext, title: str = "Pick a screenshot", parent=None, multi: bool = False,
                 limit: int = 0):
        super().__init__(parent)
        self.ctx = ctx
        self.multi = multi
        self.limit = limit if multi else 1          # 0 = no limit
        self.chosen = ""
        self.chosen_list: list[str] = []
        self.setWindowTitle(title)
        self.resize(1000, 720)
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        self.count = label("", field=True)
        top.addWidget(self.count, 1)
        self.view_buttons = view_buttons()
        self.view_buttons.changed.connect(self.set_view)
        top.addWidget(self.view_buttons)
        lay.addLayout(top)
        self.browser = ShotBrowser(ctx, "ordered" if multi else "single", self.limit)
        self.browser.picked.connect(self._show_count)
        self.browser.activated.connect(self._choose)
        lay.addWidget(self.browser, 1)

        buttons = QHBoxLayout()
        browse = QPushButton("Browse for another image…")
        browse.clicked.connect(self._browse)
        buttons.addWidget(browse)
        buttons.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        self.ok = QPushButton("Add images" if multi else "Use this shot")
        self.ok.setObjectName("Primary")
        self.ok.setDefault(True)            # Enter adds what's picked
        self.ok.clicked.connect(self._ok)
        buttons.addWidget(cancel)
        buttons.addWidget(self.ok)
        lay.addLayout(buttons)
        used = library.UsedShots()
        shots = library.scan(ctx.screenshots_dir) if ctx.screenshots_dir else []
        self.browser.set_entries(
            [Entry(s.path, s.name, s.created, s.size, s.name in used) for s in shots
             if s.kind != library.EXPORT and not s.leftover],
            "No screenshots found yet." if ctx.screenshots_dir else
            "No screenshots folder set. Choose one in Settings.")
        self.set_view(ctx.settings.picker_view)
        self._show_count()

    def set_view(self, name: str):
        name = self.browser.set_view(name)
        self.ctx.settings.picker_view = name
        self.view_buttons.set_value(name)
        self.browser.views.currentWidget().setFocus()

    def _show_count(self):
        n = len(self.browser.order)
        self.ok.setEnabled(n > 0)
        if self.multi:
            self.count.setText(count_text(n, self.limit))
            self.ok.setText(f"Add {n} image{'s' if n != 1 else ''}" if n else "Add images")
        else:
            self.count.setText("Select one image")

    def _ok(self):
        if self.browser.order:
            self.chosen_list = list(self.browser.order)
            self._choose(self.chosen_list[0])

    def _browse(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose an image", self.ctx.screenshots_dir or str(Path.home()),
                                              "Images (*.png *.jpg *.jpeg)")
        if path:
            self.chosen_list = [path]
            self._choose(path)

    def _choose(self, path):
        if path:
            self.chosen = path
            self.accept()

    def done(self, result):
        self.browser.close_down()
        self.ctx.save()                     # remembers the view, also after Cancel
        super().done(result)


def pick_shot(ctx: AppContext, parent=None, title: str = "Pick a screenshot") -> str:
    dlg = ShotPicker(ctx, title, parent)
    chosen = dlg.chosen if dlg.exec() else ""
    dlg.deleteLater()
    return chosen


def pick_shots(ctx: AppContext, parent=None, title: str = "Add images", limit: int = 0) -> list[str]:
    """Several shots, in the order they were clicked."""
    dlg = ShotPicker(ctx, title, parent, multi=True, limit=limit)
    chosen = list(dlg.chosen_list) if dlg.exec() else []
    dlg.deleteLater()
    return chosen
