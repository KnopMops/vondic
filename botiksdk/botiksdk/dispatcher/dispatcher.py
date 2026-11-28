"""Dispatcher — корневой маршрутизатор с поддержкой polling и webhook (aiohttp.web)."""
from __future__ import annotations

import asyncio
import hmac
import logging
from typing import Any, Optional

from aiohttp import web

from botiksdk.client.bot import Bot
from botiksdk.dispatcher.router import Router
from botiksdk.fsm.context import FSMContext
from botiksdk.fsm.storage.base import BaseStorage, StorageKey
from botiksdk.fsm.storage.memory import MemoryStorage
from botiksdk.types.update import UPDATE_TYPES, Update

logger = logging.getLogger("botiksdk.dispatcher")


class Dispatcher(Router):
    def __init__(self, *, storage: Optional[BaseStorage] = None, name: str = "root") -> None:
        super().__init__(name=name)
        self.storage: BaseStorage = storage or MemoryStorage()

    def _resolve_fsm(self, bot: Bot, event: Any) -> Optional[FSMContext]:
        chat = getattr(event, "chat", None)
        if chat is None and getattr(event, "message", None) is not None:
            chat = getattr(event.message, "chat", None)
        user = getattr(event, "from_user", None)
        chat_id = str(getattr(chat, "id", "") or "")
        user_id = str(getattr(user, "id", "") or "")
        if not chat_id and not user_id:
            return None
        key = StorageKey(bot_id=bot.token[:16], chat_id=chat_id or user_id, user_id=user_id or chat_id)
        return FSMContext(storage=self.storage, key=key)

    async def feed_update(self, bot: Bot, update: Update) -> Any:
        event_type: Optional[str] = None
        event: Any = None
        for et in UPDATE_TYPES:
            val = getattr(update, et, None)
            if val is not None:
                event_type = et
                event = val
                break
        if not event_type or event is None:
            return None

        state = self._resolve_fsm(bot, event)
        raw_state = await state.get_state() if state else None
        data: dict[str, Any] = {
            "bot": bot,
            "dispatcher": self,
            "update": update,
            "state": state,
            "raw_state": raw_state,
        }
        _, result = await self.propagate_event(event_type, event, data)
        return result

    async def feed_raw_update(self, bot: Bot, raw_update: dict[str, Any]) -> Any:
        update = Update.model_validate(raw_update, bot=bot)
        return await self.feed_update(bot, update)

    async def start_polling(
        self,
        bot: Bot,
        *,
        polling_timeout: int = 30,
        limit: int = 100,
        drop_pending_updates: bool = False,
        backoff_seconds: float = 2.0,
    ) -> None:
        """Бесконечный long-polling цикл."""
        if drop_pending_updates:
            await bot.delete_webhook(drop_pending_updates=True)

        offset: Optional[int] = None
        logger.info("Starting polling for bot...")
        try:
            while True:
                try:
                    updates = await bot.get_updates(offset=offset, limit=limit, timeout=polling_timeout)
                    for upd in updates:
                        if upd.update_id:
                            offset = upd.update_id + 1
                        asyncio.create_task(self.feed_update(bot, upd))
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.warning("Polling error: %s (retrying in %.1fs)", exc, backoff_seconds)
                    await asyncio.sleep(backoff_seconds)
        finally:
            await bot.session.close()

    async def start_webhook(
        self,
        bot: Bot,
        *,
        host: str = "0.0.0.0",
        port: int = 8080,
        path: str = "/webhook",
        webhook_url: Optional[str] = None,
        secret_token: Optional[str] = None,
    ) -> None:
        """Встроенный aiohttp webhook-сервер с проверкой X-Vondic-Bot-Api-Secret-Token."""
        if webhook_url:
            await bot.set_webhook(url=webhook_url, secret_token=secret_token)

        async def handle_webhook(request: web.Request) -> web.Response:
            if secret_token:
                got = request.headers.get("X-Vondic-Bot-Api-Secret-Token", "")
                if not hmac.compare_digest(got, secret_token):
                    return web.Response(status=403, text="Invalid secret token")
            try:
                payload = await request.json()
            except Exception:
                return web.Response(status=400, text="Invalid JSON")
            asyncio.create_task(self.feed_raw_update(bot, payload))
            return web.json_response({"ok": True})

        app = web.Application()
        app.router.add_post(path, handle_webhook)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, host=host, port=port)
        logger.info("Webhook server listening on http://%s:%d%s", host, port, path)
        await site.start()
        try:
            await asyncio.Event().wait()
        finally:
            await runner.cleanup()
            await bot.session.close()
