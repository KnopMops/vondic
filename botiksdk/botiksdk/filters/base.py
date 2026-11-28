"""Базовый фильтр и комбинирование фильтров (``&``, ``|``, ``~``).

Фильтр — любой callable, принимающий событие (и, по желанию, данные по именам:
``bot``, ``state``, ``raw_state``...). Результат:

* ``False``/``None`` — обработчик не подходит;
* ``True`` — подходит;
* ``dict`` — подходит, а словарь добавляется в аргументы обработчика
  (так :class:`Command` передаёт ``command: CommandObject``).
"""
from __future__ import annotations

import inspect
from abc import ABC, abstractmethod
from typing import Any, Callable, Union

FilterResult = Union[bool, dict, None]


class Filter(ABC):
    """Базовый класс фильтров. Реализуйте ``async def __call__(self, event, ...)``."""

    @abstractmethod
    async def __call__(self, *args: Any, **kwargs: Any) -> FilterResult: ...

    def __and__(self, other: Any) -> "Filter":
        return _AndFilter(self, other)

    def __rand__(self, other: Any) -> "Filter":
        return _AndFilter(other, self)

    def __or__(self, other: Any) -> "Filter":
        return _OrFilter(self, other)

    def __ror__(self, other: Any) -> "Filter":
        return _OrFilter(other, self)

    def __invert__(self) -> "Filter":
        return _InvertFilter(self)

    def update_handler_flags(self, flags: dict[str, Any]) -> None:
        """Фильтр может добавить флаги обработчику (используется редко)."""


#: Совместимость с botiksdk < 1.0
BaseFilter = Filter


async def call_filter(flt: Any, event: Any, data: dict[str, Any]) -> FilterResult:
    """Вызвать фильтр, передав ему только те аргументы, которые он объявил."""
    from botiksdk.filters.magic import MagicFilter

    if isinstance(flt, MagicFilter):
        return flt.resolve(event)
    from botiksdk.dispatcher.event import call_with_injection

    return await call_with_injection(flt, event, data)


def _merge(acc: dict, result: Any) -> dict:
    if isinstance(result, dict):
        acc.update(result)
    return acc


class _AndFilter(Filter):
    def __init__(self, *filters: Any) -> None:
        self.filters = filters

    async def __call__(self, event: Any, **data: Any) -> FilterResult:
        acc: dict[str, Any] = {}
        for flt in self.filters:
            result = await call_filter(flt, event, {**data, **acc})
            if not result:
                return False
            _merge(acc, result)
        return acc or True


class _OrFilter(Filter):
    def __init__(self, *filters: Any) -> None:
        self.filters = filters

    async def __call__(self, event: Any, **data: Any) -> FilterResult:
        for flt in self.filters:
            result = await call_filter(flt, event, data)
            if result:
                return result
        return False


class _InvertFilter(Filter):
    def __init__(self, target: Any) -> None:
        self.target = target

    async def __call__(self, event: Any, **data: Any) -> FilterResult:
        return not await call_filter(self.target, event, data)


def and_f(*filters: Any) -> Filter:
    """Все фильтры должны пройти: ``and_f(F.text, ~Command("start"))``."""
    return _AndFilter(*filters)


def or_f(*filters: Any) -> Filter:
    """Хотя бы один фильтр должен пройти."""
    return _OrFilter(*filters)


def invert_f(target: Any) -> Filter:
    return _InvertFilter(target)


def is_async_callable(func: Callable[..., Any]) -> bool:
    return inspect.iscoroutinefunction(func) or inspect.iscoroutinefunction(getattr(func, "__call__", None))
