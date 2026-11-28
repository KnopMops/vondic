"""Router — группировка обработчиков по модулям (в стиле aiogram 3)."""
from __future__ import annotations

from typing import Any, Optional

from botiksdk.dispatcher.event import EventObserver
from botiksdk.types.update import UPDATE_TYPES


class Router:
    def __init__(self, *, name: Optional[str] = None) -> None:
        self.name = name or hex(id(self))
        self.sub_routers: list[Router] = []
        self.observers: dict[str, EventObserver] = {
            event_type: EventObserver(event_type) for event_type in UPDATE_TYPES
        }
        self.message = self.observers["message"]
        self.edited_message = self.observers["edited_message"]
        self.callback_query = self.observers["callback_query"]
        self.channel_post = self.observers["channel_post"]
        self.poll = self.observers["poll"]
        self.poll_answer = self.observers["poll_answer"]

    def include_router(self, router: "Router") -> "Router":
        if router is self:
            raise ValueError("Нельзя подключить роутер к самому себе")
        self.sub_routers.append(router)
        return router

    def include_routers(self, *routers: "Router") -> None:
        for r in routers:
            self.include_router(r)

    async def propagate_event(self, event_type: str, event: Any, data: dict[str, Any]) -> tuple[bool, Any]:
        observer = self.observers.get(event_type)
        if observer:
            handled, result = await observer.trigger(event, data)
            if handled:
                return True, result
        for sub in self.sub_routers:
            handled, result = await sub.propagate_event(event_type, event, data)
            if handled:
                return True, result
        return False, None
