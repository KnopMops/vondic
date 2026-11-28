"""HTTP-сессия к Bot API (aiohttp).

Одна сессия держит пул соединений и переиспользуется всеми запросами бота —
в отличие от botiksdk < 1.0, где каждый запрос шёл через ``requests`` в отдельном потоке.
"""
from __future__ import annotations

import asyncio
import json
import logging
from typing import TYPE_CHECKING, Any, Optional

import aiohttp

from botiksdk.__meta__ import __version__
from botiksdk.exceptions import (
    STATUS_EXCEPTIONS,
    VondicAPIError,
    VondicNetworkError,
    VondicRetryAfter,
    VondicServerError,
)
from botiksdk.types.base import VondicObject
from botiksdk.types.input_file import InputFile, URLInputFile

if TYPE_CHECKING:
    from botiksdk.client.bot import Bot

logger = logging.getLogger("botiksdk.session")

DEFAULT_API_URL = "https://api.vondic.ru"
DEFAULT_TIMEOUT = 60.0


class AiohttpSession:
    """Сессия HTTP-запросов бота.

    :param api_url: адрес сервера Bot API (по умолчанию ``https://api.vondic.ru``)
    :param timeout: таймаут запроса в секундах (к long-polling добавляется время ожидания)
    :param proxy: HTTP-прокси, например ``http://user:pass@host:3128``
    """

    def __init__(self, api_url: str = DEFAULT_API_URL, *, timeout: float = DEFAULT_TIMEOUT,
                 proxy: Optional[str] = None, limit: int = 100) -> None:
        api_url = (api_url or DEFAULT_API_URL).strip()
        if "://" not in api_url:
            api_url = f"https://{api_url}"
        self.api_url = api_url.rstrip("/")
        self.timeout = timeout
        self.proxy = proxy
        self._limit = limit
        self._session: Optional[aiohttp.ClientSession] = None
        self._lock = asyncio.Lock()

    async def create_session(self) -> aiohttp.ClientSession:
        async with self._lock:
            if self._session is None or self._session.closed:
                self._session = aiohttp.ClientSession(
                    connector=aiohttp.TCPConnector(limit=self._limit),
                    headers={"User-Agent": f"botiksdk/{__version__}"},
                )
        return self._session

    async def close(self) -> None:
        if self._session is not None and not self._session.closed:
            await self._session.close()
            # Даём aiohttp закрыть сокеты (иначе предупреждение «Unclosed connector»).
            await asyncio.sleep(0.25)
        self._session = None

    # ── Вызов метода Bot API ─────────────────────────────────────
    async def make_request(self, bot: "Bot", method: str, params: dict[str, Any],
                           *, timeout: Optional[float] = None) -> Any:
        """``POST /api/public/v1/bot/{method}``; возвращает ``result`` или бросает исключение."""
        url = f"{self.api_url}/api/public/v1/bot/{method}"
        data, json_body = self._build_body(params)
        response = await self._send(
            "POST", url, method=method, token=bot.token, data=data, json_body=json_body,
            timeout=timeout or self.timeout,
        )
        return response.get("result") if isinstance(response, dict) and "result" in response else response

    async def request(self, http_method: str, path: str, *, token: Optional[str] = None,
                      api_key: Optional[str] = None, params: Optional[dict] = None,
                      json_body: Any = None, timeout: Optional[float] = None) -> Any:
        """Произвольный запрос к REST API Вондика (публичный API, игры ботов и т.п.)."""
        return await self._send(
            http_method, f"{self.api_url}{path}", method=path, token=token, api_key=api_key,
            params=params, json_body=json_body, timeout=timeout or self.timeout,
        )

    async def download(self, url: str, *, timeout: Optional[float] = None) -> bytes:
        """Скачать файл по ссылке (например, ``file.url`` из сообщения)."""
        session = await self.create_session()
        try:
            async with session.get(url, proxy=self.proxy,
                                   timeout=aiohttp.ClientTimeout(total=timeout or self.timeout)) as resp:
                resp.raise_for_status()
                return await resp.read()
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            raise VondicNetworkError(f"Не удалось скачать файл: {e}") from e

    # ── Внутреннее ───────────────────────────────────────────────
    async def _send(self, http_method: str, url: str, *, method: str, token: Optional[str] = None,
                    api_key: Optional[str] = None, data: Any = None, json_body: Any = None,
                    params: Optional[dict] = None, timeout: float) -> Any:
        headers: dict[str, str] = {}
        if token:
            headers["Authorization"] = f"Bot {token}"
        if api_key:
            headers["X-API-Key"] = api_key
        session = await self.create_session()
        try:
            async with session.request(
                http_method, url, data=data, json=json_body, params=params, headers=headers,
                proxy=self.proxy, timeout=aiohttp.ClientTimeout(total=timeout),
            ) as resp:
                raw = await resp.text()
                return self._check_response(method, resp.status, raw, resp.headers)
        except asyncio.TimeoutError as e:
            raise VondicNetworkError(f"Таймаут запроса {method} ({timeout:.0f} с)") from e
        except aiohttp.ClientError as e:
            raise VondicNetworkError(f"Сервер недоступен ({method}): {e}") from e

    @staticmethod
    def _check_response(method: str, status: int, raw: str, headers: Any) -> Any:
        try:
            payload = json.loads(raw) if raw else None
        except json.JSONDecodeError:
            payload = raw
        if 200 <= status < 300 and not (isinstance(payload, dict) and payload.get("ok") is False):
            return payload
        description = "Ошибка сервера"
        if isinstance(payload, dict):
            description = str(payload.get("description") or payload.get("error") or payload.get("detail")
                              or description)
            status = int(payload.get("error_code") or status)
        elif isinstance(payload, str) and payload:
            description = payload[:300]
        if status == 429:
            retry_after = 1
            if isinstance(payload, dict):
                retry_after = int((payload.get("parameters") or {}).get("retry_after") or retry_after)
            retry_after = int(headers.get("Retry-After", retry_after) or retry_after)
            raise VondicRetryAfter(method, description, retry_after=retry_after, payload=payload)
        exc_class = STATUS_EXCEPTIONS.get(status) or (VondicServerError if status >= 500 else VondicAPIError)
        raise exc_class(method, description, status_code=status, payload=payload)

    def _build_body(self, params: dict[str, Any]) -> tuple[Optional[aiohttp.FormData], Optional[dict]]:
        """JSON, если файлов нет; multipart/form-data, если есть хотя бы один :class:`InputFile`."""
        files: dict[str, InputFile] = {}
        prepared: dict[str, Any] = {}
        for key, value in params.items():
            if value is None:
                continue
            prepared[key] = self._prepare_value(value, files, key)
        if not files:
            return None, prepared
        form = aiohttp.FormData(quote_fields=False)
        for key, value in prepared.items():
            if isinstance(value, _FilePlaceholder):
                continue  # само поле передаётся файлом ниже
            form.add_field(key, value if isinstance(value, str) else json.dumps(value, ensure_ascii=False))
        for name, file in files.items():
            form.add_field(name, file.read(), filename=file.filename, content_type=file.content_type)
        return form, None

    def _prepare_value(self, value: Any, files: dict[str, InputFile], key: str) -> Any:
        if isinstance(value, URLInputFile):
            return value.url
        if isinstance(value, InputFile):
            # Поле верхнего уровня (photo=...) передаём файлом под тем же именем.
            if key and key not in files:
                files[key] = value
                return _FILE_PLACEHOLDER
            name = f"file{len(files)}"
            files[name] = value
            return f"attach://{name}"
        if isinstance(value, VondicObject):
            return self._prepare_value(value.model_dump(), files, "")
        if hasattr(value, "as_markup") and not isinstance(value, dict):
            return self._prepare_value(value.as_markup(), files, "")
        if isinstance(value, dict):
            return {k: self._prepare_value(v, files, "") for k, v in value.items() if v is not None}
        if isinstance(value, (list, tuple)):
            return [self._prepare_value(v, files, "") for v in value]
        if hasattr(value, "value") and isinstance(getattr(value, "value"), str):  # Enum
            return value.value
        return value


class _FilePlaceholder(str):
    """Метка: значение поля передаётся файлом, а не строкой."""


_FILE_PLACEHOLDER = _FilePlaceholder("")
