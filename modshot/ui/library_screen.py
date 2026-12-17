"""Library: the game's Screenshots folder. Find shots, open them in a mod or as a
YouTube thumbnail, make new shots from other pictures, import pictures, and back up or recycle files from the side panel.

The folder is read again when it changes (e.g. a new capture while ModShot is
open). Files are only ever removed through the Recycle Bin, after a question.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

from PySide6.QtCore import QFileSystemWatcher, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QPainter, QShortcut
from PySide6.QtWidgets import (QFileDialog, QFrame, QHBoxLayout, QLabel, QMenu, QMessageBox, QPushButton,
                               QVBoxLayout, QWidget)

from ..core import files, library, manage, projects, recycle
from ..core.model import PREVIEW, THUMB
from .context import AppContext
from .dialogs import open_folder
from .shot_browser import Entry, ShotBrowser, view_buttons
from .widgets import ChoiceButton, Segmented, SwitchRow, hline, label
from .workers import run_job

KINDS = [("", "All"), (THUMB, "Thumb"), (PREVIEW, "Preview"), (library.YOUTUBE, "YouTube"),
         (library.OTHER, "Other"), (library.IMPORTS, "Imports"), (library.EXPORT, "Exports"),
         (library.USED, "Used")]


def _scan(folder: str, backup_dir: str):
    ok = bool(folder) and Path(folder).is_dir()
    return ok, library.scan(folder, backup_dir) if ok else [], projects.shots_in_mods()


def _import(paths: list[str], folder: str):
    done, problems = [], []
    for p in paths:
        try:
            done.append(str(library.import_image(p, folder)))
        except (library.ImportProblem, OSError) as exc:
            problems.append(str(exc))
    return done, problems


class _Picture(QWidget):
    """The selected shot, whole, in the side panel."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(148)
        self.pix = None

    def set_pixmap(self, pix):
        self.pix = pix
        self.update()

    def paintEvent(self, _):
        if self.pix is None or self.pix.isNull():
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        size = self.pix.size().scaled(self.size(), Qt.KeepAspectRatio)
        p.drawPixmap(QRect((self.width() - size.width()) // 2, (self.height() - size.height()) // 2,
                           size.width(), size.height()), self.pix)


class LibraryScreen(QWidget):
    openShot = Signal(str)              # in the mode it was taken for
    useInMod = Signal(str)
    newShot = Signal(str, str)          # path, format
    message = Signal(str)

    def __init__(self, ctx: AppContext, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.shots: dict[str, library.Shot] = {}
        self.in_mods: dict[str, list[str]] = {}
        self.used = library.UsedShots()
        self.imported = library.ImportedImages()
        self._state = "reading"             # then "ok" or "missing"
        self._scan_no = 0
        self._select_next: list[str] = []
        self._busy = False
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        main = QVBoxLayout()
        main.setContentsMargins(16, 12, 16, 14)
        main.setSpacing(10)
        outer.addLayout(main, 1)

        row = QHBoxLayout()
        self.kind = Segmented(KINDS, "")
        self.kind.set_tooltips({
            THUMB: "Shots taken for a PDX Mods thumbnail", PREVIEW: "Shots taken for PDX Mods images",
            library.YOUTUBE: "Shots taken for YouTube thumbnails",
            library.OTHER: "Screenshots that weren't taken with Photo Mode Overlay (and files left behind by "
                           "deleted shots)",
            library.IMPORTS: "Images you brought in with Import",
            library.EXPORT: "Finished thumbnails and images made by ModShot",
            library.USED: "Shots already exported, or marked as used"})
        self.kind.changed.connect(lambda _: self.apply_filters())
        row.addWidget(self.kind)
        row.addStretch(1)
        self.view_buttons = view_buttons()
        self.view_buttons.changed.connect(self.set_view)
        row.addWidget(self.view_buttons)
        main.addLayout(row)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.only_old = self._chip("Older than 30 days", "Only files made more than 30 days ago")
        row.addWidget(self.only_old)
        row.addSpacing(8)
        self.exports = SwitchRow("Hide exports", ctx.settings.hide_exports)
        self.exports.setToolTip("Leave finished thumbnails and images out of All")
        self.exports.switch.toggled.connect(self._hide_exports)
        row.addWidget(self.exports)
        row.addStretch(1)
        self.count = label("", muted=True)
        row.addWidget(self.count)
        self.import_button = QPushButton("Import…")
        self.import_button.setToolTip("Copy other images (PNG, JPG or WebP) into the Screenshots folder")
        self.import_button.clicked.connect(self._import)
        row.addWidget(self.import_button)
        main.addLayout(row)
        self.browser = ShotBrowser(ctx, "extended")
        self.browser.picked.connect(self._selection_changed)
        self.browser.activated.connect(self._open)
        self.browser.menuRequested.connect(self._menu)
        self.browser.thumbLoaded.connect(self._thumb_loaded)
        main.addWidget(self.browser, 1)
        outer.addWidget(self._build_side())

        self.watcher = QFileSystemWatcher(self)
        self.rescan_timer = QTimer(self, singleShot=True, interval=700, timeout=self._rescan_if_shown)
        self.watcher.directoryChanged.connect(lambda _: self.rescan_timer.start())
        QShortcut(QKeySequence.Refresh, self, activated=self.refresh)
        delete = QShortcut(QKeySequence.Delete, self.browser, activated=self.recycle_selected)
        delete.setContext(Qt.WidgetWithChildrenShortcut)
        ctx.foldersChanged.connect(self._rescan_if_shown)
        self.set_view(ctx.settings.library_view)
        self.apply_filters()

    def _chip(self, text, tip) -> QPushButton:
        b = ChoiceButton(text)
        b.setObjectName("Chip")
        b.setToolTip(tip)
        b.toggled.connect(lambda _: self.apply_filters())
        return b

    def _build_side(self) -> QWidget:
        side = QWidget()
        side.setObjectName("SidePanel")
        side.setAttribute(Qt.WA_StyledBackground, True)
        side.setFixedWidth(300)
        lay = QVBoxLayout(side)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(10)
        card = QFrame()
        card.setObjectName("ExportCard")
        c = QVBoxLayout(card)
        c.setContentsMargins(12, 12, 12, 12)
        self.picture = _Picture()
        c.addWidget(self.picture)
        self.title = label("", field=True, wrap=True)
        c.addWidget(self.title)
        self.details = label("", muted=True, wrap=True)
        c.addWidget(self.details)
        self.open_button = QPushButton("Use this shot…")
        self.open_button.setObjectName("Primary")
        self.open_button.clicked.connect(lambda: self._open(self.browser.order[0]) if self.browser.order else None)
        c.addWidget(self.open_button)
        self.youtube_button = QPushButton("Send to YouTube…")
        self.youtube_button.setToolTip("Make a new YouTube shot from this picture and open it. The original stays "
                                       "as it is.")
        self.youtube_button.clicked.connect(
            lambda: self.newShot.emit(self.browser.order[0], library.YOUTUBE) if self.browser.order else None)
        c.addWidget(self.youtube_button)
        self.used_button = QPushButton("Mark as used")
        self.used_button.setToolTip("Shots are marked by themselves when you export something that uses them")
        self.used_button.clicked.connect(self._toggle_used)
        c.addWidget(self.used_button)
        lay.addWidget(card)

        head = QLabel("Back up")
        head.setObjectName("StepTitle")
        lay.addWidget(head)
        self.backup_note = label("", muted=True, wrap=True)
        lay.addWidget(self.backup_note)
        row = QHBoxLayout()
        self.backup_button = QPushButton("Back up")
        self.backup_button.setToolTip("Copy these files to your backup folder. Files already there are skipped.")
        self.backup_button.clicked.connect(self.backup)
        row.addWidget(self.backup_button, 1)
        folder = QPushButton("Folder…")
        folder.setToolTip("Choose the backup folder")
        folder.clicked.connect(self.choose_backup_folder)
        row.addWidget(folder)
        lay.addLayout(row)
        lay.addWidget(hline())
        self.recycle_button = QPushButton("Move to Recycle Bin…")
        self.recycle_button.clicked.connect(self.recycle_selected)
        lay.addWidget(self.recycle_button)
        lay.addStretch(1)
        show = QPushButton("Open Screenshots folder")
        show.clicked.connect(lambda: open_folder(self.ctx.screenshots_dir))
        lay.addWidget(show)
        return side

    # -- reading the folder ---------------------------------------------------------
    def showEvent(self, e):
        super().showEvent(e)
        self.refresh()

    def _rescan_if_shown(self):
        if self.isVisible():
            self.refresh()

    def refresh(self):
        folder = self.ctx.screenshots_dir
        there = bool(folder) and Path(folder).is_dir()
        watched = self.watcher.directories()
        if watched:
            self.watcher.removePaths(watched)
        if there:
            self.watcher.addPath(folder)
        self._scan_no += 1
        run_job(_scan, folder, self.ctx.settings.backup_dir,
                done=lambda res, n=self._scan_no: self._scanned(n, res),
                failed=lambda msg: self.message.emit(f"Couldn't read the Screenshots folder: {msg}"))

    def _scanned(self, n, res):
        if n != self._scan_no:
            return                              # a newer scan is on its way
        ok, shots, self.in_mods = res
        self._state = "ok" if ok else "missing"
        self.shots = {s.path: s for s in shots}
        if ok:
            names = [s.name for s in shots]
            self.used.prune(names)
            self.imported.prune(names)
        self.apply_filters()
        if self._select_next:
            self.browser.select_paths(self._select_next)
            self._select_next = []

    def filter(self) -> library.Filter:
        return library.Filter(self.kind.value(), self.only_old.isChecked(), self.exports.switch.isChecked())

    def apply_filters(self):
        f = self.filter()
        entries = [Entry(s.path, s.name, s.created, s.size, s.name in self.used) for s in self.shots.values()
                   if f.matches(s, s.name in self.used, s.name in self.imported)]
        if not self.ctx.screenshots_dir:
            empty = "No Screenshots folder set. Choose one in Settings."
        elif self._state == "reading":
            empty = "Reading your screenshots…"
        elif self._state == "missing":
            empty = "The Screenshots folder can't be found. Check it in Settings."
        elif not self.shots:
            empty = "No screenshots yet. Take one in the game, or import an image."
        else:
            empty = "Nothing matches these filters."
        self.browser.set_entries(entries, empty)
        self._selection_changed()

    def _hide_exports(self, on):
        self.ctx.settings.hide_exports = on
        self.ctx.save()
        self.apply_filters()

    def set_view(self, name):
        self.ctx.settings.library_view = self.browser.set_view(name)
        self.view_buttons.set_value(self.ctx.settings.library_view)

    # -- selection --------------------------------------------------------------------
    def selected(self) -> list[library.Shot]:
        return [self.shots[p] for p in self.browser.order if p in self.shots]

    def _shown(self) -> list[library.Shot]:
        return [s for p, s in self.shots.items() if self.browser.entry(p)]

    def mods_using(self, shot: library.Shot) -> list[str]:
        return self.in_mods.get(os.path.normcase(shot.path), [])

    def _markable(self) -> list[library.Shot]:
        return [s for s in self.selected() if not s.leftover and s.kind != library.EXPORT]

    def _all_used(self, shots) -> bool:
        return bool(shots) and all(s.name in self.used for s in shots)

    def _selection_changed(self):
        shots, shown = self.selected(), self._shown()
        text = f"{len(shown)} shown"
        if shots:
            text += f" · {len(shots)} selected · {files.human_size(sum(s.size for s in shots))}"
        self.count.setText(text)
        one = shots[0] if len(shots) == 1 else None
        self.picture.setVisible(one is not None)
        if one is not None:
            self.picture.set_pixmap(self.browser.thumb(one.path))
            self.title.setText("​".join(one.name))      # lets a long name wrap anywhere
            self.details.setText(self._describe(one))
        else:
            self.title.setText(f"{len(shots)} selected" if shots else "Nothing selected")
            self.details.setText(library.describe(shots) if shots else
                                 "Click a shot to see it here. Double-click to use it.")
        self.open_button.setVisible(one is not None)
        self.open_button.setEnabled(one is not None and not one.leftover)
        if one is not None:
            yt = one.kind == library.YOUTUBE
            self.open_button.setText("Open in YouTube" if yt else "Use this shot…")
            self.open_button.setToolTip("Make the YouTube thumbnail" if yt else
                                        "Put it in a mod, as the thumbnail or one of the images")
        self.youtube_button.setVisible(one is not None and self._can_copy(one) and one.kind != library.YOUTUBE)
        markable = self._markable()
        self.used_button.setVisible(bool(markable))
        self.used_button.setText("Mark as not used" if self._all_used(markable) else "Mark as used")
        target = shots or shown
        self.backup_button.setText("Backing up…" if self._busy == "backup" else
                                   f"Back up {len(target)} {'selected' if shots else 'shown'}")
        self.backup_button.setEnabled(bool(target) and not self._busy)
        self.backup_note.setText(f"To {files.display_path(self.ctx.settings.backup_dir)}"
                                 if self.ctx.settings.backup_dir else "No backup folder chosen yet.")
        self.recycle_button.setEnabled(bool(shots) and not self._busy)

    @staticmethod
    def _can_copy(s: library.Shot) -> bool:
        """Can a new shot be made from it?"""
        return not s.leftover and s.kind != library.EXPORT

    def show_shot(self, path: str):
        """Select a file that was just made."""
        self.kind.set_value("")
        self.only_old.setChecked(False)
        self._select_next = [path]
        self.refresh()

    def _describe(self, s: library.Shot) -> str:
        kind = "Imported image" if s.kind == library.OTHER and s.name in self.imported else library.KIND_NAMES[s.kind]
        lines = [s.leftover or kind, files.ago(s.created) + " · " + files.human_size(s.size)]
        low = [f.name.lower() for f in s.files[1:] if not f.name.lower().endswith(".cid")]
        extras = [text for text, found in (
            ("layout", any(n.endswith(".json") for n in low)), ("rough preview", any("_preview." in n for n in low)),
            ("cropped copy", any("_crop." in n for n in low)),
            ("finished image", any("_final." in n for n in low))) if found]
        if extras:
            lines.append("With its " + ", ".join(extras))
        mods = self.mods_using(s)
        if mods:
            lines.append("In " + ", ".join(sorted(set(mods), key=str.lower)))
        marks = [m for m, on in (("Used", s.name in self.used), ("Backed up", s.backed_up)) if on]
        if marks:
            lines.append(" · ".join(marks))
        return "\n".join(lines)

    def _thumb_loaded(self, path):
        if self.browser.order == [path]:
            self.picture.set_pixmap(self.browser.thumb(path))

    # -- actions ------------------------------------------------------------------------
    def _open(self, path):
        s = self.shots.get(path)
        if s is not None and not s.leftover:
            self.openShot.emit(path)

    def _toggle_used(self):
        shots = self._markable()
        self.mark_used([s.path for s in shots], not self._all_used(shots))

    def mark_used(self, paths, used: bool = True):
        """Also called after an export, with the shots that went into it."""
        self.used.mark([Path(p).name for p in paths], used)
        self.browser.set_used(paths, used)
        if self.kind.value() == library.USED:
            self.apply_filters()
        self._selection_changed()

    def _menu(self, pos):
        shots = self.selected()
        if not shots:
            return
        menu = QMenu(self)
        if len(shots) == 1:
            if not shots[0].leftover:
                menu.addAction(self.open_button.text(), lambda: self._open(shots[0].path))
                if shots[0].kind == library.YOUTUBE:
                    menu.addAction("Use in a mod…", lambda: self.useInMod.emit(shots[0].path))
            if self._can_copy(shots[0]):
                new = menu.addMenu("New shot from this")
                for fmt, text in ((THUMB, "Thumb…"), (PREVIEW, "Preview…"), (library.YOUTUBE, "YouTube…")):
                    new.addAction(text, lambda f=fmt: self.newShot.emit(shots[0].path, f))
            menu.addAction("Show in File Explorer", lambda: self._show_file(shots[0].path))
        if self._markable():
            menu.addAction(self.used_button.text(), self._toggle_used)
        menu.addSeparator()
        menu.addAction("Back up", self.backup)
        menu.addAction("Move to Recycle Bin…", self.recycle_selected)
        menu.exec(pos)

    def _show_file(self, path):
        if os.name == "nt" and Path(path).exists():
            subprocess.Popen(f'explorer /select,"{Path(path)}"')

    def _import(self):
        folder = self.ctx.screenshots_dir
        if not folder or not Path(folder).is_dir():
            QMessageBox.information(self, "ModShot", "Choose your Screenshots folder in Settings first.")
            return
        paths, _ = QFileDialog.getOpenFileNames(self, "Import images", str(Path.home()),
                                                "Images (*.png *.jpg *.jpeg *.webp)")
        if paths:
            self.import_files(paths)

    def import_files(self, paths: list[str]):
        run_job(_import, paths, self.ctx.screenshots_dir, done=self._imported, failed=self._failed)

    def _imported(self, res):
        done, problems = res
        if done:
            self.kind.set_value("")             # so the new images show
            self.only_old.setChecked(False)
            self.imported.mark(Path(p).name for p in done)
            self._select_next = done
            self.message.emit(f"Imported {len(done)} image{'s' if len(done) != 1 else ''}.")
            self.refresh()
        if problems:
            QMessageBox.warning(self, "Import", "\n".join(problems))

    def choose_backup_folder(self) -> bool:
        d = QFileDialog.getExistingDirectory(self, "Backup folder",
                                             self.ctx.settings.backup_dir or str(Path.home()))
        if not d:
            return False
        shots = self.ctx.screenshots_dir
        if shots and Path(d).resolve() == Path(shots).resolve():
            QMessageBox.information(self, "Backup folder", "Choose a folder other than the Screenshots folder.")
            return False
        self.ctx.settings.backup_dir = str(Path(d))
        self.ctx.save()
        self.refresh()
        self._selection_changed()
        return True

    def backup(self):
        shots = self.selected() or self._shown()
        if not shots or self._busy:
            return
        if not self.ctx.settings.backup_dir and not self.choose_backup_folder():
            return
        self._set_busy("backup")
        run_job(manage.backup, [f for s in shots for f in s.files], self.ctx.settings.backup_dir,
                done=self._backed_up, failed=self._failed)

    def _backed_up(self, res):
        self._set_busy(False)
        text = f"Backed up {res['copied']} file{'s' if res['copied'] != 1 else ''}."
        if res["skipped"]:
            text += f" {res['skipped']} already there."
        self.message.emit(text)
        if res["failed"]:
            QMessageBox.warning(self, "Back up", "These files couldn't be copied:\n" + "\n".join(res["failed"][:10]))
        self.refresh()

    def recycle_text(self, shots) -> str:
        text = f"Move {library.describe(shots)} to the Recycle Bin? You can restore them from there."
        in_use = [s for s in shots if self.mods_using(s)]
        if in_use:
            mods = sorted({m for s in in_use for m in self.mods_using(s)}, key=str.lower)
            text += (f"\n\n{len(in_use)} of them {'is' if len(in_use) == 1 else 'are'} used in "
                     f"{', '.join(mods)}, and would be missing there.")
        return text

    def recycle_selected(self):
        shots = self.selected()
        if not shots or self._busy:
            return
        box = QMessageBox(QMessageBox.Question, "Move to Recycle Bin", self.recycle_text(shots),
                          QMessageBox.Cancel, self)
        go = box.addButton("Move to Recycle Bin", QMessageBox.AcceptRole)
        box.setDefaultButton(QMessageBox.Cancel)
        box.setDetailedText("\n".join(f.name for s in shots for f in s.files))
        box.exec()
        if box.clickedButton() is go:
            self._recycle(shots)

    def _recycle(self, shots):
        self._set_busy("recycle")
        run_job(recycle.send_to_recycle_bin, [f.path for s in shots for f in s.files],
                done=lambda _: self._recycled(shots), failed=self._failed)

    def _recycled(self, shots):
        self._set_busy(False)
        self.message.emit(f"Moved {library.describe(shots)} to the Recycle Bin.")
        self.refresh()

    def _failed(self, msg):
        self._set_busy(False)
        QMessageBox.warning(self, "ModShot", msg.partition(": ")[2] or msg)
        self.refresh()

    def _set_busy(self, what):
        self._busy = what
        self._selection_changed()
