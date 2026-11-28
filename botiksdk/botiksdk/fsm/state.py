"""Состояния диалога (машина состояний, FSM).

::

    class Order(StatesGroup):
        product = State()
        address = State()

    @router.message(Command("order"))
    async def start(message: Message, state: FSMContext):
        await state.set_state(Order.product)
        await message.answer("Что заказать?")

    @router.message(Order.product)
    async def got_product(message: Message, state: FSMContext):
        await state.update_data(product=message.text)
        await state.set_state(Order.address)
        await message.answer("Куда доставить?")
"""
from __future__ import annotations

from typing import Any, Iterator, Optional, Union


class State:
    """Одно состояние. Строковое значение — ``"Группа:имя"`` (как в aiogram)."""

    def __init__(self, state: Optional[str] = None, group_name: Optional[str] = None) -> None:
        self._state = state
        self._group_name = group_name
        self._group: Optional[type["StatesGroup"]] = None

    @property
    def group(self) -> type["StatesGroup"]:
        if self._group is None:
            raise RuntimeError("Состояние не принадлежит группе")
        return self._group

    @property
    def state(self) -> Optional[str]:
        if self._state is None or self._state == "*":
            return self._state
        if self._group_name is None and self._group is not None:
            group = self._group.__full_group_name__
        else:
            group = self._group_name or "@"
        return f"{group}:{self._state}"

    def set_parent(self, group: type["StatesGroup"]) -> None:
        self._group = group

    def __set_name__(self, owner: type, name: str) -> None:
        if self._state is None:
            self._state = name
        if isinstance(owner, StatesGroupMeta):
            self.set_parent(owner)

    def __str__(self) -> str:
        return f"<State {self.state!r}>"

    __repr__ = __str__

    def __eq__(self, other: Any) -> bool:
        if isinstance(other, State):
            return self.state == other.state
        if isinstance(other, str) or other is None:
            return self.state == other
        return NotImplemented

    def __hash__(self) -> int:
        return hash(self.state)

    def __call__(self, event: Any, raw_state: Optional[str] = None) -> bool:
        """Состояние можно использовать как фильтр: ``@router.message(Form.name)``."""
        if self.state == "*":
            return True
        return raw_state == self.state


class StatesGroupMeta(type):
    __parent__: Optional[type["StatesGroup"]]
    __childs__: tuple[type["StatesGroup"], ...]
    __states__: tuple[State, ...]
    __state_names__: tuple[str, ...]

    def __new__(mcs, name: str, bases: tuple[type, ...], namespace: dict[str, Any], **kwargs: Any) -> "StatesGroupMeta":
        cls = super().__new__(mcs, name, bases, namespace)
        states, childs = [], []
        for value in namespace.values():
            if isinstance(value, State):
                states.append(value)
            elif isinstance(value, StatesGroupMeta):
                childs.append(value)
                value.__parent__ = cls  # type: ignore[assignment]
        cls.__parent__ = None
        cls.__childs__ = tuple(childs)
        cls.__states__ = tuple(states)
        cls.__state_names__ = tuple(s.state for s in states if s.state)
        return cls

    @property
    def __full_group_name__(cls) -> str:
        if cls.__parent__:
            return f"{cls.__parent__.__full_group_name__}.{cls.__name__}"
        return cls.__name__

    @property
    def __all_childs__(cls) -> tuple[type["StatesGroup"], ...]:
        result = list(cls.__childs__)
        for child in cls.__childs__:
            result.extend(child.__all_childs__)
        return tuple(result)

    @property
    def __all_states__(cls) -> tuple[State, ...]:
        result = list(cls.__states__)
        for child in cls.__childs__:
            result.extend(child.__all_states__)
        return tuple(result)

    @property
    def __all_states_names__(cls) -> tuple[str, ...]:
        return tuple(s.state for s in cls.__all_states__ if s.state)

    def __contains__(cls, item: Any) -> bool:
        if isinstance(item, str):
            return item in cls.__all_states_names__
        if isinstance(item, State):
            return item in cls.__all_states__
        if isinstance(item, StatesGroupMeta):
            return item in cls.__all_childs__
        return False

    def __iter__(cls) -> Iterator[State]:
        return iter(cls.__all_states__)

    def __str__(cls) -> str:
        return f"<StatesGroup '{cls.__full_group_name__}'>"


class StatesGroup(metaclass=StatesGroupMeta):
    """Группа состояний. Используется и как фильтр «любое состояние группы»."""

    @classmethod
    def get_root(cls) -> type["StatesGroup"]:
        root = cls
        while root.__parent__:
            root = root.__parent__
        return root

    def __call__(self, event: Any, raw_state: Optional[str] = None) -> bool:
        return raw_state in type(self).__all_states_names__


#: Состояние «без состояния» (до set_state или после clear()).
default_state = State()
#: Любое состояние, включая отсутствие состояния.
any_state = State(state="*")

StateType = Union[str, State, None]


def resolve_state(value: StateType) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, State):
        return value.state
    return str(value)
