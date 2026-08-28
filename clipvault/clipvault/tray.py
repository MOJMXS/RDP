"""System-tray icon - the app's home while the window is hidden."""

from __future__ import annotations

import threading

try:
    import pystray
    from PIL import Image, ImageDraw
    AVAILABLE = True
except ImportError:          # the app still runs, just without a tray icon
    pystray = None
    AVAILABLE = False


def make_icon_image(size: int = 64):
    """A small clipboard glyph, drawn so no icon file has to ship with the app."""
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    margin = size // 8
    draw.rounded_rectangle(
        [margin, margin + size // 12, size - margin, size - margin],
        radius=size // 10, fill=(38, 88, 168, 255),
    )
    clip_w, clip_h = size // 3, size // 7
    draw.rounded_rectangle(
        [(size - clip_w) // 2, margin - size // 24,
         (size + clip_w) // 2, margin - size // 24 + clip_h],
        radius=size // 24, fill=(210, 216, 226, 255),
    )
    for row in range(3):
        top = size // 2 - size // 10 + row * size // 8
        draw.rounded_rectangle(
            [margin * 2, top, size - margin * 2, top + size // 20],
            radius=size // 40, fill=(255, 255, 255, 230),
        )
    return image


class Tray:
    def __init__(self, translate, on_show, on_toggle_pause, on_open_folder, on_quit):
        self.t = translate
        self.on_show = on_show
        self.on_toggle_pause = on_toggle_pause
        self.on_open_folder = on_open_folder
        self.on_quit = on_quit
        self.paused = False
        self.icon = None
        self._thread = None

    @property
    def available(self) -> bool:
        return AVAILABLE

    def _menu(self):
        return pystray.Menu(
            pystray.MenuItem(self.t("tray_show"), lambda *_: self.on_show(), default=True),
            pystray.MenuItem(
                lambda _item: self.t("tray_resume") if self.paused else self.t("tray_pause"),
                lambda *_: self._toggle_pause(),
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(self.t("tray_folder"), lambda *_: self.on_open_folder()),
            pystray.MenuItem(self.t("tray_quit"), lambda *_: self._quit()),
        )

    def _toggle_pause(self) -> None:
        self.on_toggle_pause()      # the controller calls set_paused back

    def set_paused(self, paused: bool) -> None:
        self.paused = paused
        if self.icon:
            self.icon.update_menu()

    def _quit(self) -> None:
        self.stop()
        self.on_quit()

    def start(self) -> bool:
        if not AVAILABLE:
            return False
        self.icon = pystray.Icon(
            "clipvault", make_icon_image(), self.t("app_title"), menu=self._menu()
        )
        self._thread = threading.Thread(target=self.icon.run, name="clipvault-tray", daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        if self.icon:
            try:
                self.icon.stop()
            except Exception:
                pass
            self.icon = None
