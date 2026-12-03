"""Entry point: python -m modshot  (or the packaged ModShot.exe)."""
from __future__ import annotations

import faulthandler
import sys
import traceback

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

from . import APP_NAME, VERSION
from .core import locations
from .core.settings import Settings, app_data_dir
from .ui import theme
from .ui.dialogs import FirstRunDialog
from .ui.main_window import MainWindow
from .resources import icon_path


def _excepthook(exc_type, exc, tb):
    text = "".join(traceback.format_exception(exc_type, exc, tb))
    try:
        (app_data_dir() / "error.log").write_text(text, encoding="utf-8")
    except OSError:
        pass
    QMessageBox.critical(None, APP_NAME, f"Something went wrong:\n\n{exc}\n\n"
                                         f"Details were saved to {app_data_dir() / 'error.log'}")


_CRASH_LOG = None


def _start_crash_log():
    """If Windows or Qt closes ModShot without a Python error, faulthandler writes
    where it happened to crash.log (in the ModShot settings folder)."""
    global _CRASH_LOG
    try:
        _CRASH_LOG = open(app_data_dir() / "crash.log", "w", encoding="utf-8")
        faulthandler.enable(_CRASH_LOG, all_threads=True)
    except OSError:
        pass


def main() -> int:
    _start_crash_log()
    if sys.platform == "win32":
        try:  # own taskbar icon instead of python.exe's
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(f"{APP_NAME}.{APP_NAME}")
        except Exception:
            pass
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(VERSION)
    app.setOrganizationName(APP_NAME)
    app.setStyle("Fusion")
    icon = icon_path()
    if icon:
        app.setWindowIcon(QIcon(str(icon)))
    sys.excepthook = _excepthook

    settings = Settings.load()
    app.setStyleSheet(theme.stylesheet(theme.palette_for(settings.theme)))

    # Folders shared with the Video Thumbnail Overlay mod win over ModShot's own settings.
    status, shared = locations.locations_status()
    if status == "too_new":
        QMessageBox.information(None, APP_NAME, locations.TOO_NEW_MESSAGE)
    if shared:
        if shared.get("screenshots_dir"):
            settings.source_dir = shared["screenshots_dir"]
            settings.dest_dir = settings.dest_dir or settings.source_dir
        if shared.get("data_dir"):
            settings.data_dir = shared["data_dir"]
        if settings.source_dir and settings.data_dir:
            settings.first_run_done = True
    if not settings.first_run_done or not settings.source_dir:
        dlg = FirstRunDialog(settings)
        if not dlg.exec():
            return 0
        settings.save()
    elif status in ("missing", "broken") and locations.game_installed():
        FirstRunDialog(settings, shared_only=True).exec()   # one-time: agree on shared folders
        settings.save()
    if settings.data_dir:
        try:
            locations.ensure_data_dirs(settings.data_dir)
        except OSError:
            pass

    win = MainWindow(settings)
    win.show()
    code = app.exec()
    settings.save()
    return code


if __name__ == "__main__":
    sys.exit(main())
