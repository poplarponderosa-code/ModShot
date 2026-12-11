"""Entry point: python -m modshot  (or the packaged ModShot.exe)."""
from __future__ import annotations

import faulthandler
import sys
import traceback
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox

from . import APP_NAME, VERSION
from .core import locations
from .core.fonts import FontResolver, scan_fonts
from .core.settings import Settings, app_data_dir, cache_dir
from .resources import icon_path
from .ui import theme
from .ui.context import AppContext
from .ui.first_run import FirstRunWizard, FoldersDialog
from .ui.main_window import MainWindow
from .ui.widgets import WheelGuard, set_usual_colours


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


def _load_fonts(app: QApplication) -> FontResolver:
    """Font scan (cached after the first run, when it can take a few seconds)."""
    note = QLabel("  Getting your fonts ready…  ")
    note.setWindowFlags(Qt.SplashScreen | Qt.FramelessWindowHint)
    note.setStyleSheet("font-size: 12pt; padding: 24px;")
    note.show()
    app.processEvents()
    try:
        return FontResolver(scan_fonts(cache_dir() / "fonts.json"))
    finally:
        note.close()


def _resolve_folders(ctx: AppContext) -> bool:
    """Folders from the shared locations file win over ModShot's own settings."""
    s = ctx.settings
    status, shared = locations.locations_status()
    if status == "too_new":
        QMessageBox.information(None, APP_NAME, locations.TOO_NEW_MESSAGE)
    if shared:
        s.screenshots_dir = shared.get("screenshots_dir") or s.screenshots_dir
        s.data_dir = shared.get("data_dir") or s.data_dir
    if not s.first_run_done:
        return bool(FirstRunWizard(ctx).exec())
    gone = [p for p in (s.screenshots_dir, s.data_dir) if not p or not Path(p).is_dir()]
    if gone:
        reason = "A folder ModShot uses can't be found any more. Please check both folders."
    elif status in ("missing", "broken") and locations.game_installed():
        reason = ("ModShot and Photo Mode Overlay share a screenshots folder and a data folder for presets "
                  "and images. Check both below; either app can change them later.")
    else:
        return True
    FoldersDialog(ctx, reason).exec()
    return bool(s.screenshots_dir and Path(s.screenshots_dir).is_dir())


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
    guard = WheelGuard(app)
    app.installEventFilter(guard)
    ctx = AppContext(settings, _load_fonts(app))
    set_usual_colours(settings.brand.colors)

    if not _resolve_folders(ctx):
        return 0
    if settings.data_dir:
        try:
            locations.ensure_data_dirs(settings.data_dir)
        except OSError:
            pass
    ctx.reload_images()
    ctx.save()

    win = MainWindow(ctx)
    win.show()
    code = app.exec()
    ctx.save()
    return code


if __name__ == "__main__":
    sys.exit(main())
