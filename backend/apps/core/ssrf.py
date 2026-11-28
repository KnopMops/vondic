"""SSRF-защита для исходящих запросов (вебхуки ботов, OAuth, превью ссылок)."""
from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlparse


def validate_url_ssrf(url: str) -> tuple[bool, str | None]:
    if not url or not isinstance(url, str):
        return False, "пустой URL"
    try:
        parsed = urlparse(url)
    except Exception:
        return False, "некорректный URL"

    if parsed.scheme not in ("http", "https"):
        return False, "разрешены только http/https"

    host = (parsed.hostname or "").strip().lower()
    if not host or host in ("localhost", "localhost.localdomain"):
        return False, "локальный хост запрещён"

    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))
    except socket.gaierror:
        return False, "не удалось разрешить доменное имя"

    for info in infos:
        ip_str = info[4][0]
        try:
            ip = ipaddress.ip_address(ip_str)
        except ValueError:
            continue
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_unspecified
        ):
            return False, f"запрещённый IP-адрес ({ip_str})"

    return True, None
