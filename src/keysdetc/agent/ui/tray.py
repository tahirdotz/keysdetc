"""Tray icon: always shows whether recording is on; Pause/Resume; Status; Delete my data; Exit."""
from __future__ import annotations

import ctypes
import threading
from typing import Callable

MB_OK, MB_YESNO, MB_ICONWARNING, MB_ICONINFO, MB_TOPMOST, IDYES = 0x0, 0x4, 0x30, 0x40, 0x40000, 6


def message_box(text: str, title: str = "KeySDetc", flags: int = MB_OK | MB_ICONINFO) -> int:
    return ctypes.windll.user32.MessageBoxW(None, text, title, flags | MB_TOPMOST)


def _image(recording: bool):
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((4, 14, 60, 50), radius=8, fill=(40, 40, 40, 255))
    d.ellipse((22, 22, 42, 42), fill=(46, 204, 64, 255) if recording else (150, 150, 150, 255))
    return img


class Tray:
    def __init__(self, *, is_paused: Callable[[], bool], set_paused: Callable[[bool], None],
                 status_text: Callable[[], str], delete_data: Callable[[], str],
                 about_text: str) -> None:
        import pystray
        self._pystray = pystray
        self._is_paused, self._set_paused = is_paused, set_paused
        self._status_text, self._delete_data, self._about = status_text, delete_data, about_text
        m, item = pystray.Menu, pystray.MenuItem
        self.icon = pystray.Icon("keysdetc", _image(not is_paused()), self._title(), m(
            item(lambda _i: "Status: PAUSED" if is_paused() else "Status: recording typing rhythm",
                 None, enabled=False),
            item(lambda _i: "Resume" if is_paused() else "Pause", self._toggle, default=True),
            m.SEPARATOR,
            item("What is collected?", lambda: self._bg(lambda: message_box(self._about))),
            item("Show counters", lambda: self._bg(lambda: message_box(self._status_text()))),
            item("Delete my data...", lambda: self._bg(self._delete)),
            m.SEPARATOR,
            item("Exit", lambda: self.icon.stop()),
        ))

    def _title(self) -> str:
        return "KeySDetc - paused" if self._is_paused() else "KeySDetc - recording typing rhythm"

    @staticmethod
    def _bg(fn) -> None:           # message boxes must not block the tray loop
        threading.Thread(target=fn, daemon=True).start()

    def _refresh(self) -> None:
        self.icon.icon = _image(not self._is_paused())
        self.icon.title = self._title()
        self.icon.update_menu()

    def _toggle(self) -> None:
        self._set_paused(not self._is_paused())
        self._refresh()

    def _delete(self) -> None:
        if message_box(
            "Delete everything collected about you, on this PC and on the study server?\n\n"
            "Recording will be paused afterwards. This cannot be undone.",
            flags=MB_YESNO | MB_ICONWARNING,
        ) != IDYES:
            return
        result = self._delete_data()
        self._refresh()
        message_box(result)

    def run(self) -> None:
        self.icon.run()
