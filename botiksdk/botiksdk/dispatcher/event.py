"""Инъекция зависимостей и наблюдатель событий для Router / Dispatcher."""
from __future__ import annotations

import inspect
from dataclasses import dataclass, field
from typing import Any, Callable, Optional


async def call_with_injection(func: Callable[..., Any], event: Any, data: dict[str, Any]) -> Any:
    """Вызвать sync/async callable, передав event и запрошенные аргументы из data."""
    sig = inspect.signature(func)
    params = list(sig.parameters.values())
    has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params)

    kwargs: dict[str, Any] = {}
    positional_event = False
    for idx, p in enumerate(params):
        if p.kind in (inspect.Parameter.VAR_POSITIONAL, inspect.Parameter.VAR_KEYWORD):
            continue
        if idx == 0 and p.name not in data:
            positional_event = True
            continue
        if p.name in data:
            kwargs[p.name] = data[p.name]

    if has_var_kw:
        for k, v in data.items():
            kwargs.setdefault(k, v)

    res = func(event, **kwargs) if positional_event else func(**kwargs)
    if inspect.isawaitable(res):
        return await res
    return res


@dataclass
class HandlerObject:
    callback: Callable[..., Any]
    filters: tuple[Any, ...] = field(default_factory=tuple)


class EventObserver:
    """Список обработчиков для одного типа событий (message, callback_query, ...)."""

    def __init__(self, event_name: str) -> None:
        self.event_name = event_name
        self.handlers: list[HandlerObject] = []

    def register(self, callback: Callable[..., Any], *filters: Any) -> Callable[..., Any]:
        self.handlers.append(HandlerObject(callback=callback, filters=filters))
        return callback

    def __call__(self, *filters: Any) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        def decorator(callback: Callable[..., Any]) -> Callable[..., Any]:
            return self.register(callback, *filters)
        return decorator

    async def trigger(self, event: Any, data: dict[str, Any]) -> tuple[bool, Optional[Any]]:
        from botiksdk.filters.base import call_filter

        for handler in self.handlers:
            merged = dict(data)
            matched = True
            for flt in handler.filters:
                res = await call_filter(flt, event, merged)
                if not res:
                    matched = False
                    break
                if isinstance(res, dict):
                    merged.update(res)
            if matched:
                return True, await call_with_injection(handler.callback, event, merged)
        return False, None
