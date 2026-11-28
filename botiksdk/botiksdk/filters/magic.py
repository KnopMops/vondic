"""«Магический» фильтр ``F`` — описание условия выражением.

::

    F.text == "привет"                  # точное совпадение
    F.text.startswith("/")              # методы строки
    F.text.lower().contains("цена")     # цепочки
    F.photo                             # есть фото
    F.from_user.id.in_({"id1", "id2"})  # входит в набор
    F.text.len() > 10                   # длина
    F.text.regexp(r"^\\d+$")            # регулярное выражение
    F.data.startswith("buy:") & ~F.data.endswith(":0")
    F.text.as_("query")                 # значение попадёт в обработчик как query=...

Если по пути встречается ``None`` (например, у сообщения нет текста), фильтр просто
не проходит — без исключений.
"""
from __future__ import annotations

import operator
import re
from typing import Any, Callable, Iterable, Optional, Pattern, Union


class _Reject(Exception):
    """Цепочка не может быть вычислена → фильтр не проходит."""


class _Op:
    def resolve(self, value: Any, initial: Any) -> Any:
        raise NotImplementedError


class _GetAttr(_Op):
    def __init__(self, name: str) -> None:
        self.name = name

    def resolve(self, value: Any, initial: Any) -> Any:
        if value is None:
            raise _Reject
        if isinstance(value, dict):
            return value.get(self.name)
        return getattr(value, self.name, None)


class _GetItem(_Op):
    def __init__(self, key: Any) -> None:
        self.key = key

    def resolve(self, value: Any, initial: Any) -> Any:
        try:
            return value[self.key]
        except (KeyError, IndexError, TypeError):
            raise _Reject


class _Call(_Op):
    def __init__(self, args: tuple, kwargs: dict) -> None:
        self.args, self.kwargs = args, kwargs

    def resolve(self, value: Any, initial: Any) -> Any:
        if not callable(value):
            raise _Reject
        args = [a.resolve(initial) if isinstance(a, MagicFilter) else a for a in self.args]
        return value(*args, **self.kwargs)


class _Func(_Op):
    def __init__(self, func: Callable[..., Any], *args: Any, **kwargs: Any) -> None:
        self.func, self.args, self.kwargs = func, args, kwargs

    def resolve(self, value: Any, initial: Any) -> Any:
        try:
            return self.func(value, *self.args, **self.kwargs)
        except (TypeError, ValueError, AttributeError):
            raise _Reject


class _Compare(_Op):
    def __init__(self, op: Callable[[Any, Any], Any], other: Any) -> None:
        self.op, self.other = op, other

    def resolve(self, value: Any, initial: Any) -> Any:
        other = self.other.resolve(initial) if isinstance(self.other, MagicFilter) else self.other
        try:
            return self.op(value, other)
        except TypeError:
            return False


class _Combine(_Op):
    def __init__(self, op: str, other: "MagicFilter") -> None:
        self.op, self.other = op, other

    def resolve(self, value: Any, initial: Any) -> Any:
        if self.op == "and":
            return bool(value) and bool(self.other.resolve(initial))
        return bool(value) or bool(self.other.resolve(initial))


class _Not(_Op):
    def resolve(self, value: Any, initial: Any) -> Any:
        return not value


class _As(_Op):
    def __init__(self, name: str) -> None:
        self.name = name

    def resolve(self, value: Any, initial: Any) -> Any:
        if value is None or value is False:
            raise _Reject
        return {self.name: value}


class MagicFilter:
    """Ленивое выражение над событием. Объект ``F`` — корень выражения."""

    __slots__ = ("_operations",)

    def __init__(self, operations: tuple[_Op, ...] = ()) -> None:
        self._operations = operations

    def _extend(self, op: _Op) -> "MagicFilter":
        return MagicFilter(self._operations + (op,))

    # ── вычисление ───────────────────────────────────────────────
    def resolve(self, value: Any) -> Any:
        """Вычислить выражение для события; при невозможности — ``False``.

        Если в выражении есть ``.as_(name)``, возвращает ``{name: значение}``.
        """
        initial = value
        try:
            for op in self._operations:
                if isinstance(op, _Combine):
                    # левая часть уже вычислена в value
                    value = op.resolve(_truthy_prefix(value), initial)
                else:
                    value = op.resolve(value, initial)
        except _Reject:
            return False
        return value

    def __call__(self, *args: Any, **kwargs: Any) -> "MagicFilter":
        return self._extend(_Call(args, kwargs))

    # ── построение выражения ─────────────────────────────────────
    def __getattr__(self, name: str) -> "MagicFilter":
        if name.startswith("__") and name.endswith("__"):
            raise AttributeError(name)
        return self._extend(_GetAttr(name))

    def __getitem__(self, key: Any) -> "MagicFilter":
        return self._extend(_GetItem(key))

    def __eq__(self, other: Any) -> "MagicFilter":  # type: ignore[override]
        return self._extend(_Compare(operator.eq, other))

    def __ne__(self, other: Any) -> "MagicFilter":  # type: ignore[override]
        return self._extend(_Compare(operator.ne, other))

    def __lt__(self, other: Any) -> "MagicFilter":
        return self._extend(_Compare(operator.lt, other))

    def __le__(self, other: Any) -> "MagicFilter":
        return self._extend(_Compare(operator.le, other))

    def __gt__(self, other: Any) -> "MagicFilter":
        return self._extend(_Compare(operator.gt, other))

    def __ge__(self, other: Any) -> "MagicFilter":
        return self._extend(_Compare(operator.ge, other))

    def __and__(self, other: Any) -> Any:
        if isinstance(other, MagicFilter):
            return self._extend(_Combine("and", other))
        from botiksdk.filters.base import and_f

        return and_f(self, other)

    def __or__(self, other: Any) -> Any:
        if isinstance(other, MagicFilter):
            return self._extend(_Combine("or", other))
        from botiksdk.filters.base import or_f

        return or_f(self, other)

    def __invert__(self) -> "MagicFilter":
        return self._extend(_Not())

    __hash__ = object.__hash__

    def in_(self, values: Iterable[Any]) -> "MagicFilter":
        """Значение входит в набор."""
        values = set(values) if not isinstance(values, (set, frozenset, dict)) else values
        return self._extend(_Compare(lambda a, b: a in b, values))

    def not_in(self, values: Iterable[Any]) -> "MagicFilter":
        values = set(values) if not isinstance(values, (set, frozenset, dict)) else values
        return self._extend(_Compare(lambda a, b: a not in b, values))

    def contains(self, value: Any) -> "MagicFilter":
        """Значение (строка/список) содержит ``value``."""
        return self._extend(_Compare(lambda a, b: a is not None and b in a, value))

    def len(self) -> "MagicFilter":
        return self._extend(_Func(len))

    def regexp(self, pattern: Union[str, Pattern[str]], *, mode: str = "search", flags: int = 0) -> "MagicFilter":
        """Регулярное выражение. ``mode``: search, match, fullmatch, findall, finditer."""
        compiled = re.compile(pattern, flags) if isinstance(pattern, str) else pattern
        return self._extend(_Func(lambda v: getattr(compiled, mode)(v) if isinstance(v, str) else None))

    def func(self, func: Callable[..., Any], *args: Any, **kwargs: Any) -> "MagicFilter":
        """Произвольная функция: ``F.text.func(str.isdigit)``."""
        return self._extend(_Func(func, *args, **kwargs))

    def cast(self, func: Callable[[Any], Any]) -> "MagicFilter":
        """Преобразование; если не удалось — фильтр не проходит: ``F.text.cast(int) > 10``."""
        return self._extend(_Func(func))

    def is_(self, value: Any) -> "MagicFilter":
        return self._extend(_Compare(operator.is_, value))

    def is_not(self, value: Any) -> "MagicFilter":
        return self._extend(_Compare(operator.is_not, value))

    def as_(self, name: str) -> "MagicFilter":
        """Передать значение в обработчик аргументом ``name``."""
        return self._extend(_As(name))

    def __repr__(self) -> str:
        return f"MagicFilter({len(self._operations)} ops)"


def _truthy_prefix(value: Any) -> Any:
    return value


#: Корень магических фильтров.
F = MagicFilter()

#: Совместимость с botiksdk < 1.0 (там были FieldAccessor/FieldRef)
FieldAccessor = MagicFilter


def magic_data(expr: MagicFilter) -> Callable[..., Any]:
    """Фильтр по данным контекста (а не по событию): ``magic_data(F.event_from_user.id == admin)``."""

    class _MagicData:
        async def __call__(self, event: Any, **data: Any) -> Optional[Any]:
            return expr.resolve(type("Data", (), data)())

    return _MagicData()
