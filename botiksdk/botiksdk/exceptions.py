"""Исключения botiksdk.

Иерархия повторяет aiogram, поэтому ``except TelegramBadRequest`` из бота на aiogram
работает и здесь (имена-синонимы объявлены в конце модуля).

::

    BotikSDKError
    ├── DetailedBotikError
    │   ├── VondicAPIError                 — сервер ответил ошибкой
    │   │   ├── VondicBadRequest           — 400: неверные параметры
    │   │   ├── VondicUnauthorizedError    — 401: неверный токен
    │   │   ├── VondicForbiddenError       — 403: нет прав (например, бот пишет первым)
    │   │   ├── VondicNotFound             — 404: метод/объект не найден
    │   │   ├── VondicConflictError        — 409: getUpdates при активном вебхуке
    │   │   ├── VondicEntityTooLarge       — 413: файл слишком большой
    │   │   ├── VondicRetryAfter           — 429: слишком много запросов
    │   │   └── VondicServerError          — 5xx
    │   └── VondicNetworkError             — сервер недоступен / таймаут
    ├── CallbackDataError                  — неверные CallbackData
    └── UnsupportedFeatureError            — функция Telegram, которой нет в Вондике
"""
from __future__ import annotations

from typing import Any, Optional


class BotikSDKError(Exception):
    """Базовое исключение SDK."""


class DetailedBotikError(BotikSDKError):
    """Исключение с текстом ``message`` (как ``DetailedAiogramError``)."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message

    def __str__(self) -> str:
        return self.message


class VondicAPIError(DetailedBotikError):
    """Ошибка, которую вернул сервер Bot API.

    :ivar method: имя вызванного метода (``sendMessage``)
    :ivar status_code: HTTP-код ответа
    :ivar payload: тело ответа сервера (как есть)
    """

    status_code: int = 0

    def __init__(
        self,
        method: str,
        message: str,
        status_code: Optional[int] = None,
        payload: Any = None,
    ) -> None:
        super().__init__(message)
        self.method = method
        if status_code is not None:
            self.status_code = status_code
        self.payload = payload

    def __str__(self) -> str:
        return f"Вондик сервер: {self.message} (метод {self.method}, код {self.status_code})"


class VondicBadRequest(VondicAPIError):
    status_code = 400


class VondicUnauthorizedError(VondicAPIError):
    status_code = 401


class VondicForbiddenError(VondicAPIError):
    status_code = 403


class VondicNotFound(VondicAPIError):
    status_code = 404


class VondicConflictError(VondicAPIError):
    status_code = 409


class VondicEntityTooLarge(VondicAPIError):
    status_code = 413


class VondicRetryAfter(VondicAPIError):
    """Лимит запросов. Повторите через ``retry_after`` секунд."""

    status_code = 429

    def __init__(self, method: str, message: str, retry_after: int = 1, payload: Any = None) -> None:
        super().__init__(method, message, payload=payload)
        self.retry_after = retry_after


class VondicServerError(VondicAPIError):
    status_code = 500


class VondicNetworkError(DetailedBotikError):
    """Не удалось связаться с сервером (DNS, таймаут, обрыв соединения)."""


class CallbackDataError(DetailedBotikError):
    """Неверный формат или слишком длинные данные CallbackData."""


class UnsupportedFeatureError(DetailedBotikError):
    """Возможность Telegram, которой пока нет на платформе Вондик."""


#: Код ответа → класс исключения.
STATUS_EXCEPTIONS: dict[int, type[VondicAPIError]] = {
    400: VondicBadRequest,
    401: VondicUnauthorizedError,
    403: VondicForbiddenError,
    404: VondicNotFound,
    409: VondicConflictError,
    413: VondicEntityTooLarge,
}

# ── Синонимы для переноса ботов с aiogram без правок ──────────────
AiogramError = BotikSDKError
DetailedAiogramError = DetailedBotikError
TelegramAPIError = VondicAPIError
TelegramBadRequest = VondicBadRequest
TelegramUnauthorizedError = VondicUnauthorizedError
TelegramForbiddenError = VondicForbiddenError
TelegramNotFound = VondicNotFound
TelegramConflictError = VondicConflictError
TelegramEntityTooLarge = VondicEntityTooLarge
TelegramRetryAfter = VondicRetryAfter
TelegramServerError = VondicServerError
TelegramNetworkError = VondicNetworkError

# ── Имена из botiksdk < 1.0 ───────────────────────────────────────
APIError = VondicAPIError
BadRequestError = VondicBadRequest
UnauthorizedError = VondicUnauthorizedError
NotFoundError = VondicNotFound
