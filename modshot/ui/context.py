"""What every screen shares: settings, fonts, the shared images and folders."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, Signal

from ..core import images as image_rules
from ..core import locations, shapes
from ..core.fonts import FontResolver
from ..core.render import RenderContext, clear_logo_cache
from ..core.settings import Settings


def load_images(data_dir: str, progress=None) -> dict:
    """Every image in the shared Images folder that follows the image rules, by file name.
    Slow with many big images, and safe to run off the UI thread."""
    found = {}
    paths = locations.list_shared_logos(data_dir)
    for n, p in enumerate(paths):
        if progress is not None:
            progress("Loading your images…", n, len(paths))
        img = image_rules.load_image(p)
        if img is not None:
            found[p.name] = img
    return found


class AppContext(QObject):
    brandChanged = Signal()       # brand kit edited (logo, body font, caption style, colours)
    imagesChanged = Signal()      # shared Images folder reloaded
    guidesChanged = Signal()
    foldersChanged = Signal()
    themeChanged = Signal()

    def __init__(self, settings: Settings, fonts: FontResolver, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.fonts = fonts
        self.images: dict = {}
        self.reload_images()

    # -- folders ------------------------------------------------------------
    @property
    def screenshots_dir(self) -> str:
        return self.settings.screenshots_dir

    @property
    def data_dir(self) -> str:
        return self.settings.data_dir

    def images_dir(self) -> Path | None:
        return locations.logos_dir(self.data_dir) if self.data_dir else None

    # -- shared images ------------------------------------------------------
    def reload_images(self) -> None:
        self.use_images(load_images(self.data_dir))

    def use_images(self, found: dict) -> None:
        self.images = found
        clear_logo_cache()
        self.imagesChanged.emit()

    def image_names(self) -> list[str]:
        """The images to choose from. The shapes' own files are left out: they're under Add shape."""
        return sorted((n for n in self.images if n.lower() not in shapes.FILES), key=str.lower)

    # -- rendering ----------------------------------------------------------
    def render_ctx(self, name: str = "", fonts: FontResolver | None = None) -> RenderContext:
        return RenderContext(fonts=fonts or self.fonts, images=self.images, name=name,
                             brand_logo=self.settings.brand.logo_file)

    # -- saving -------------------------------------------------------------
    def save(self) -> None:
        try:
            self.settings.save()
        except OSError:
            pass

    def set_theme(self, mode: str) -> None:
        """"system", "light" or "dark": applied straight away and remembered."""
        from . import theme
        self.settings.theme = mode
        self.save()
        theme.apply(mode)
        self.themeChanged.emit()

    def brand_edited(self) -> None:
        self.save()
        self.brandChanged.emit()
