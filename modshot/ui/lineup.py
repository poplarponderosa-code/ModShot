"""Lining up the next picture of a split thumbnail in the game: writes the reference
image, then offers the new shot when you come back to ModShot."""
from __future__ import annotations

import time
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QObject, QSize, Qt, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QApplication, QButtonGroup, QDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton,
                               QToolButton, QVBoxLayout)

from ..core import projects, reference
from ..core import split as splits
from ..core.files import ago
from ..core.render import render_picture
from .export_sheet import _loader
from .widgets import label, pil_to_pixmap
from .workers import run_job

LINE_UP = "line_up"             # in settings.tips_seen once the steps in the game were shown
MOST = 5                        # how many new shots to choose from
TILE_H = 170
STEPS = ("1. In the game's photo mode, open Photo Mode Overlay and choose YouTube 16:9.\n"
         "2. Under Overlays, switch on Reference image.\n"
         "3. Line the view up through the gap and capture.\n"
         "4. Come back here. ModShot asks before it uses the shot.")
NEEDS_PMO = "Needs Photo Mode Overlay 2.1.0 or later. Older versions have no Reference image row."


def _tiles(paths, crop, w, h):
    out = []
    for p in paths:
        with Image.open(p) as im:
            im.draft("RGB", (w * 4, h * 4))
            out.append(render_picture(im.convert("RGB"), crop, w, h))
    return out


class NewShotDialog(QDialog):
    """"Use this shot for picture 2?" `path` is the chosen shot, `stop` says not to ask again."""

    def __init__(self, yt, index: int, shots, parent=None):
        super().__init__(parent)
        self.stop = False
        self.shots = shots[:MOST]
        self.setWindowTitle("New shot from the game")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 18)
        lay.setSpacing(12)
        n, one = index + 1, len(self.shots) == 1
        self.head = QLabel(f"Use this shot for picture {n}?" if one else f"Which shot goes in picture {n}?")
        self.head.setObjectName("StepTitle")
        self.head.setStyleSheet("font-size: 14pt;")
        lay.addWidget(self.head)
        lay.addWidget(label(f"For {yt.name}. It goes exactly where you lined it up, and you can still move it.",
                            muted=True, wrap=True))
        aspect = splits.aspect(splits.areas(yt.split)[index])
        w = max(80, round(TILE_H * aspect))
        row = QHBoxLayout()
        row.setSpacing(10)
        self.group = QButtonGroup(self)
        for i, e in enumerate(self.shots):
            b = QToolButton()
            b.setObjectName("ShotTile")
            b.setCheckable(not one)
            b.setIconSize(QSize(w, TILE_H))
            b.setFixedSize(w + 12, TILE_H + 12)
            b.setToolTip(e.name)
            b.setAccessibleName(e.name)
            self.group.addButton(b, i)
            tile = QVBoxLayout()
            tile.setSpacing(4)
            tile.addWidget(b)
            when = label(ago(e.created), muted=True)
            when.setAlignment(Qt.AlignCenter)
            tile.addWidget(when)
            row.addLayout(tile)
        row.addStretch(1)
        if not one:
            self.group.button(0).setChecked(True)
        lay.addLayout(row)
        buttons = QHBoxLayout()
        self.stop_button = QPushButton("Stop asking")
        self.stop_button.setObjectName("LinkButton")
        self.stop_button.setToolTip("Stop waiting for a shot for this picture")
        self.stop_button.clicked.connect(self._stop)
        buttons.addWidget(self.stop_button)
        buttons.addStretch(1)
        self.later = QPushButton("Keep waiting")
        self.later.setToolTip("Don't use these. Ask again after the next shot")
        self.later.clicked.connect(self.reject)
        buttons.addWidget(self.later)
        self.use = QPushButton("Use this shot")
        self.use.setObjectName("Primary")
        self.use.setDefault(True)
        self.use.clicked.connect(self.accept)
        buttons.addWidget(self.use)
        lay.addLayout(buttons)
        run_job(_tiles, [e.path for e in self.shots], reference.slot_crop(yt, index), w * 2, TILE_H * 2,
                done=self._show)

    def _show(self, images):
        try:
            for b, img in zip(self.group.buttons(), images):
                b.setIcon(QIcon(pil_to_pixmap(img)))
        except RuntimeError:            # closed before they were ready
            pass

    def _stop(self):
        self.stop = True
        self.reject()

    @property
    def path(self) -> str:
        return str(self.shots[max(0, self.group.checkedId())].path)


class LineUp(QObject):
    """What's waiting for a shot is in settings.lineup, so it survives a restart:
    {"project", "slot", "since", "skip"}. It only asks while ModShot is the window in
    use, so nothing ever pops up over the game."""

    def __init__(self, win):
        super().__init__(win)
        self.ctx = win.ctx
        self.busy = False
        self.timer = QTimer(self, interval=1000, timeout=self.check)
        win.youtube_editor.lineUpRequested.connect(self.start)
        self._sync()

    @property
    def win(self):
        """The main window. Not kept as an attribute: the two holding each other crashed
        Python when it cleaned up on exit."""
        return self.parent()

    @property
    def waiting(self) -> dict:
        return self.ctx.settings.lineup

    def _set(self, waiting: dict):
        self.ctx.settings.lineup = waiting
        self.ctx.save()
        self._sync()

    def _sync(self):
        if self.waiting:
            self.timer.start()
        else:
            self.timer.stop()
        self.win.youtube_editor.show_waiting(self.waiting)

    def ignore(self, name: str):
        """A shot ModShot made itself (Send to YouTube) isn't the one it's waiting for."""
        if self.waiting:
            self._set({**self.waiting, "skip": [*self.waiting.get("skip", []), name]})

    # -- to the game --------------------------------------------------------
    def start(self, index: int):
        ed = self.win.youtube_editor
        yt = ed.mod
        if self.busy or yt is None or not reference.can_line_up(yt, index):
            return
        if ed.sample:
            self.win._say("This is the tour's sample. Make a thumbnail of your own to line up shots in the game.")
            return
        if not self.ctx.data_dir:
            self.win._say("Choose the shared folder in Settings first.")
            return
        ed.flush()
        ed.save_now()                       # it has to be on disk to be found again
        self.busy = True
        self.win._say("Making the reference image…")
        run_job(reference.write, yt.clone(), index, self.ctx.data_dir, self.ctx.screenshots_dir,
                self.ctx.render_ctx(yt.name, self.ctx.fonts.copy()), _loader(),
                done=lambda _path, pid=yt.id: self._written(pid, index), failed=self._failed)

    def _failed(self, msg):
        self.busy = False
        QMessageBox.warning(self.win, "ModShot", f"Couldn't make the reference image:\n{msg}")

    def _written(self, project: str, index: int):
        self._set({"project": project, "slot": index, "since": time.time(), "skip": []})
        self.win.toast.hide()
        tips = self.ctx.settings.tips_seen
        if LINE_UP in tips:
            self.win._say(f"The reference image for picture {index + 1} is ready. Switch to the game to line it up "
                      f"(Photo Mode Overlay 2.1.0 or later).")
        else:
            self.win._seen(LINE_UP)
            box = QMessageBox(QMessageBox.Information, "ModShot", f"Picture {index + 1} is ready to line up",
                              QMessageBox.Ok, self.win)
            box.setInformativeText(STEPS + "\n\n" + NEEDS_PMO)
            box.exec()
        self.busy = False

    # -- back from the game ----------------------------------------------------
    def _free(self) -> bool:
        """ModShot is in use and nothing else is going on."""
        return (QApplication.applicationState() == Qt.ApplicationActive and not self.busy
                and self.win.tour is None and QApplication.activeModalWidget() is None
                and QApplication.activePopupWidget() is None and QApplication.mouseButtons() == Qt.NoButton
                and self.win.youtube_editor._typing is None)

    def check(self):
        """Is there a new shot for the waiting picture? Ask."""
        w = self.waiting
        if not w or not self._free():
            return
        ed = self.win.youtube_editor
        is_open = ed.mod is not None and ed.mod.id == w.get("project")
        if not is_open and (ed.mod is not None or self.win.editor.mod is not None):
            return                          # busy with something else: ask when that's closed
        if is_open and int(w.get("slot", 0)) not in reference.empty_slots(ed.mod):
            self._set({})                   # filled by hand
            return
        shots = reference.new_shots(self.ctx.screenshots_dir, float(w.get("since", 0)), w.get("skip", []))
        if not shots:
            return
        yt, index = ed.mod, int(w.get("slot", 0))
        if not is_open:
            try:
                yt = projects.load(projects.projects_dir(kind=projects.YOUTUBE_DIR) / f"{w.get('project')}.json")
            except (OSError, projects.ProjectError):
                self._set({})               # the thumbnail is gone
                return
        if index not in reference.empty_slots(yt) or yt.slot_count < 2:
            self._set({})                   # it has a picture by now
            return
        self.busy = True
        dlg = NewShotDialog(yt, index, shots, self.win)
        used = bool(dlg.exec())
        path, stop = dlg.path, dlg.stop
        dlg.deleteLater()
        self.busy = False
        if not used:
            self._set({} if stop else {**w, "since": max(e.created for e in shots)})
            return
        self._set({})
        if not is_open:
            self.win.open_project(yt)
        ed.fill_slot(index, path)
        rest = reference.empty_slots(ed.mod)
        if rest:
            self.win.toast.show_message(f"Picture {index + 1} is in place.", f"Line up picture {rest[0] + 1}…",
                                        lambda: self.start(rest[0]), seconds=20.0)
        else:
            self.win._say(f"Picture {index + 1} is in place.")
