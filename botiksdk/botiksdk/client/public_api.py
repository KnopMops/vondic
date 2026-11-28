"""Клиент публичного REST API Вондика по API-ключу (не Bot API).

API-ключ выпускается в настройках разработчика. С ним доступны ``/api/public/v1``,
``/api/public/v2`` и сервисный ``/api/v1`` от имени владельца ключа::

    async with PublicAPIClient(api_key="...") as api:
        me = await api.get("/api/public/v2/users/me")
        await api.post("/api/public/v2/posts", json={"content": "Привет из бота"})
"""
from __future__ import annotations

from typing import Any, Optional

from botiksdk.client.session import DEFAULT_API_URL, AiohttpSession


class PublicAPIClient:
    """Асинхронный клиент REST API.

    :param api_key: API-ключ владельца (заголовок ``X-API-Key``)
    :param base_url: адрес API, по умолчанию ``https://api.vondic.ru``
    """

    def __init__(self, api_key: Optional[str] = None, *, base_url: str = DEFAULT_API_URL,
                 session: Optional[AiohttpSession] = None) -> None:
        self.api_key = api_key
        self.session = session or AiohttpSession(base_url)

    @property
    def base_url(self) -> str:
        return self.session.api_url

    async def __aenter__(self) -> "PublicAPIClient":
        return self

    async def __aexit__(self, *exc: Any) -> None:
        await self.close()

    async def close(self) -> None:
        await self.session.close()

    # ── Универсальные запросы ────────────────────────────────────
    async def request(self, method: str, path: str, *, params: Optional[dict] = None, json: Any = None) -> Any:
        return await self.session.request(method, path, api_key=self.api_key, params=params, json_body=json)

    async def get(self, path: str, **params: Any) -> Any:
        return await self.request("GET", path, params=params or None)

    async def post(self, path: str, json: Any = None) -> Any:
        return await self.request("POST", path, json=json)

    async def put(self, path: str, json: Any = None) -> Any:
        return await self.request("PUT", path, json=json)

    async def delete(self, path: str) -> Any:
        return await self.request("DELETE", path)

    # ── Частые операции ──────────────────────────────────────────
    async def get_me(self) -> dict[str, Any]:
        """Профиль владельца ключа."""
        return await self.get("/api/public/v2/users/me")

    async def list_bots(self) -> dict[str, Any]:
        return await self.get("/api/public/v1/bots")

    async def get_bot(self, bot_id: str) -> dict[str, Any]:
        return await self.get(f"/api/public/v1/bots/{bot_id}")

    async def search_bots(self, query: str) -> dict[str, Any]:
        return await self.get("/api/public/v1/bots/search", q=query)

    async def generate_bot_token(self, bot_id: str) -> str:
        """Выпустить новый токен своего бота (старый перестанет работать)."""
        result = await self.post(f"/api/public/v1/bots/{bot_id}/token")
        return result["token"]

    async def send_message(self, *, content: str, target_user_id: Optional[str] = None,
                           group_id: Optional[str] = None, channel_id: Optional[str] = None,
                           attachments: Optional[list] = None, reply_to: Optional[str] = None) -> dict[str, Any]:
        """Сообщение от имени владельца ключа (в личку, группу или канал)."""
        body = {k: v for k, v in {
            "content": content, "target_user_id": target_user_id, "group_id": group_id,
            "channel_id": channel_id, "attachments": attachments, "reply_to": reply_to,
        }.items() if v is not None}
        return await self.post("/api/public/v2/chat/messages", json=body)

    async def send_mail(self, to: str, subject: str, body_text: str, *, body_html: Optional[str] = None,
                        cc: Optional[str] = None) -> dict[str, Any]:
        """Письмо с ящика @vondic.ru владельца (нужно право ``send`` в настройках почты)."""
        return await self.post("/api/public/v2/mail/send", json={
            k: v for k, v in {"to": to, "subject": subject, "body_text": body_text,
                              "body_html": body_html, "cc": cc}.items() if v is not None
        })
