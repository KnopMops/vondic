"""Базовый класс всех объектов Bot API.

Объекты — обычные ``dataclass``-ы с аннотациями типов. :meth:`VondicObject.model_validate`
разбирает JSON-ответ сервера по этим аннотациям (вложенные объекты, списки,
``Optional``), а :meth:`VondicObject.model_dump` превращает объект обратно в JSON.

Объекты, пришедшие от сервера, «привязаны» к боту, который их получил, — поэтому
работают сокращения вроде ``await message.answer("Привет")``.
"""
from __future__ import annotations

import dataclasses
import sys
import typing
from datetime import datetime
from enum import Enum
from typing import TYPE_CHECKING, Any, ClassVar, Optional, TypeVar, Union, get_args, get_origin

if TYPE_CHECKING:
    from botiksdk.client.bot import Bot

T = TypeVar("T", bound="VondicObject")

_NoneType = type(None)
_HINTS_CACHE: dict[type, dict[str, Any]] = {}


class VondicObject:
    """Базовый объект Bot API.

    Подклассы объявляются так::

        @dataclass(kw_only=True)
        class User(VondicObject):
            id: str
            username: Optional[str] = None

    ``__aliases__`` переименовывает поля, совпадающие со служебными словами Python:
    ``from_user`` в Python ↔ ``from`` в JSON.
    """

    __aliases__: ClassVar[dict[str, str]] = {}

    # ── разбор ───────────────────────────────────────────────────
    @classmethod
    def model_validate(cls: type[T], data: Any, *, bot: Optional["Bot"] = None) -> T:
        """Создаёт объект из словаря (JSON-ответа). Лишние ключи сохраняются в ``model_extra``."""
        if isinstance(data, cls):
            if bot is not None:
                data.as_(bot)
            return data
        if not isinstance(data, dict):
            raise TypeError(f"{cls.__name__}: ожидался объект, получено {type(data).__name__}")
        hints = _type_hints(cls)
        kwargs: dict[str, Any] = {}
        used: set[str] = set()
        for f in dataclasses.fields(cls):  # type: ignore[arg-type]
            key = cls.__aliases__.get(f.name, f.name)
            if key in data:
                used.add(key)
                kwargs[f.name] = _convert(hints.get(f.name, Any), data[key], bot)
        obj = cls(**kwargs)
        object.__setattr__(obj, "model_extra", {k: v for k, v in data.items() if k not in used})
        obj.as_(bot)
        return obj

    @classmethod
    def model_validate_list(cls: type[T], data: Any, *, bot: Optional["Bot"] = None) -> list[T]:
        return [cls.model_validate(item, bot=bot) for item in (data or [])]

    # ── сериализация ─────────────────────────────────────────────
    def model_dump(self, *, exclude_none: bool = True) -> dict[str, Any]:
        """Объект → JSON-совместимый словарь (с учётом ``__aliases__``)."""
        result: dict[str, Any] = {}
        for f in dataclasses.fields(self):  # type: ignore[arg-type]
            value = getattr(self, f.name)
            if exclude_none and value is None:
                continue
            result[self.__aliases__.get(f.name, f.name)] = _dump(value, exclude_none)
        return result

    # ── привязка к боту ──────────────────────────────────────────
    def as_(self: T, bot: Optional["Bot"]) -> T:
        """Привязывает объект (и вложенные объекты) к боту."""
        if bot is None:
            return self
        object.__setattr__(self, "_bot", bot)
        for f in dataclasses.fields(self):  # type: ignore[arg-type]
            _bind(getattr(self, f.name), bot)
        return self

    @property
    def bot(self) -> "Bot":
        """Бот, получивший этот объект. Нужен для сокращений ``answer()``, ``edit_text()``..."""
        bot = getattr(self, "_bot", None)
        if bot is None:
            raise RuntimeError(
                f"{type(self).__name__} не привязан к боту. "
                "Получите объект через бота/диспетчер или вызовите .as_(bot)."
            )
        return bot

    def __getattr__(self, name: str) -> Any:
        # Поля, которые сервер прислал, но которых нет в классе, доступны как атрибуты.
        extra = self.__dict__.get("model_extra") or {}
        if name in extra:
            return extra[name]
        raise AttributeError(f"{type(self).__name__} не имеет атрибута {name!r}")


def _type_hints(cls: type) -> dict[str, Any]:
    hints = _HINTS_CACHE.get(cls)
    if hints is None:
        module = sys.modules.get(cls.__module__)
        globalns = dict(vars(module)) if module else {}
        globalns.setdefault("ClassVar", typing.ClassVar)
        # Все типы пакета доступны по имени — для взаимных ссылок между модулями.
        from botiksdk import types as types_pkg

        globalns.update({k: v for k, v in vars(types_pkg).items() if isinstance(v, type)})
        hints = typing.get_type_hints(cls, globalns=globalns)
        _HINTS_CACHE[cls] = hints
    return hints


def _convert(tp: Any, value: Any, bot: Optional["Bot"]) -> Any:
    if value is None or tp is Any:
        return value
    origin = get_origin(tp)
    if origin is Union:
        args = [a for a in get_args(tp) if a is not _NoneType]
        for arg in args:
            if isinstance(arg, type) and issubclass(arg, VondicObject) and isinstance(value, dict):
                return arg.model_validate(value, bot=bot)
        return _convert(args[0], value, bot) if len(args) == 1 else value
    if origin in (list, typing.List):
        (item_tp,) = get_args(tp) or (Any,)
        return [_convert(item_tp, v, bot) for v in value] if isinstance(value, list) else value
    if origin in (dict, typing.Dict):
        return value
    if isinstance(tp, type):
        if issubclass(tp, VondicObject):
            return tp.model_validate(value, bot=bot) if isinstance(value, dict) else value
        if issubclass(tp, Enum):
            try:
                return tp(value)
            except ValueError:
                return value
        if tp is str and isinstance(value, (int, float)) and not isinstance(value, bool):
            return str(value)  # id в Вондике — строки (uuid), но сервер может прислать число
        if tp is int and isinstance(value, str) and value.lstrip("-").isdigit():
            return int(value)
        if tp is float and isinstance(value, (int, str)):
            try:
                return float(value)
            except ValueError:
                return value
    return value


def _dump(value: Any, exclude_none: bool) -> Any:
    if isinstance(value, VondicObject):
        return value.model_dump(exclude_none=exclude_none)
    if isinstance(value, (list, tuple)):
        return [_dump(v, exclude_none) for v in value]
    if isinstance(value, dict):
        return {k: _dump(v, exclude_none) for k, v in value.items() if not (exclude_none and v is None)}
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, datetime):
        return int(value.timestamp())
    return value


def _bind(value: Any, bot: "Bot") -> None:
    if isinstance(value, VondicObject):
        value.as_(bot)
    elif isinstance(value, list):
        for item in value:
            _bind(item, bot)
