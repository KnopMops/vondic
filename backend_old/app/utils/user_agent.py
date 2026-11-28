"""Лёгкий разбор User-Agent для списка устройств в настройках (без внешних зависимостей)."""
from __future__ import annotations

import re

_BROWSERS = (
    ("Vondic", re.compile(r"Vondic(?:Desktop|App)?/?([\d.]+)?", re.I)),
    ("Electron", re.compile(r"Electron/([\d.]+)")),
    ("Яндекс Браузер", re.compile(r"YaBrowser/([\d.]+)")),
    ("Edge", re.compile(r"Edg(?:e|A|iOS)?/([\d.]+)")),
    ("Opera", re.compile(r"(?:OPR|Opera)/([\d.]+)")),
    ("Samsung Internet", re.compile(r"SamsungBrowser/([\d.]+)")),
    ("Firefox", re.compile(r"(?:Firefox|FxiOS)/([\d.]+)")),
    ("Chrome", re.compile(r"(?:Chrome|CriOS)/([\d.]+)")),
    ("Safari", re.compile(r"Version/([\d.]+).*Safari/")),
)

# HTTP-клиенты нативных приложений (Flutter/Android) — версия клиента не интересна.
_APP_CLIENTS = re.compile(r"\b(?:Dart|okhttp)/", re.I)

_OS = (
    ("iOS", re.compile(r"\((?:iPhone|iPad|iPod)")),
    ("Android", re.compile(r"Android ?([\d.]+)?")),
    ("Windows", re.compile(r"Windows NT")),
    ("macOS", re.compile(r"Mac OS X|Macintosh")),
    ("ChromeOS", re.compile(r"CrOS")),
    ("Linux", re.compile(r"Linux|X11")),
)


def parse_user_agent(ua: str | None) -> dict:
    """Возвращает {"browser", "os", "device_name"}; пустые строки, если UA не распознан."""
    ua = (ua or "").strip()
    browser = ""
    os_name = ""
    if ua and _APP_CLIENTS.search(ua):
        browser = "Приложение Vondic"
    elif ua:
        for name, rx in _BROWSERS:
            m = rx.search(ua)
            if m:
                version = (m.group(1) or "").split(".")[0] if m.groups() else ""
                browser = f"{name} {version}".strip()
                break
        for name, rx in _OS:
            if rx.search(ua):
                os_name = name
                break
    device_name = " · ".join(p for p in (browser, os_name) if p)
    return {"browser": browser, "os": os_name, "device_name": device_name}
