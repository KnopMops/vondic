"""Медиа для альбомов (:meth:`Bot.send_media_group`)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional, Union

from botiksdk.types.base import VondicObject
from botiksdk.types.input_file import InputFile
from botiksdk.types.objects import MessageEntity


@dataclass(kw_only=True)
class InputMedia(VondicObject):
    """Элемент альбома. ``media`` — :class:`InputFile`, ссылка или file_id."""

    type: str
    media: Union[InputFile, str]
    caption: Optional[str] = None
    parse_mode: Optional[str] = None
    caption_entities: Optional[list[MessageEntity]] = None

    def to_dict(self) -> dict[str, Any]:
        """Совместимость с botiksdk < 1.0."""
        return self.model_dump()


@dataclass(kw_only=True)
class InputMediaPhoto(InputMedia):
    type: str = "photo"
    has_spoiler: Optional[bool] = None

    def __init__(self, media: Union[InputFile, str], caption: Optional[str] = None,
                 parse_mode: Optional[str] = None, *, has_spoiler: Optional[bool] = None,
                 caption_entities: Optional[list[MessageEntity]] = None, type: str = "photo") -> None:
        self.type, self.media, self.caption, self.parse_mode = "photo", media, caption, parse_mode
        self.has_spoiler, self.caption_entities = has_spoiler, caption_entities


@dataclass(kw_only=True)
class InputMediaVideo(InputMedia):
    type: str = "video"
    width: Optional[int] = None
    height: Optional[int] = None
    duration: Optional[int] = None
    has_spoiler: Optional[bool] = None

    def __init__(self, media: Union[InputFile, str], caption: Optional[str] = None,
                 parse_mode: Optional[str] = None, width: Optional[int] = None, height: Optional[int] = None,
                 duration: Optional[int] = None, *, has_spoiler: Optional[bool] = None,
                 caption_entities: Optional[list[MessageEntity]] = None, type: str = "video") -> None:
        self.type, self.media, self.caption, self.parse_mode = "video", media, caption, parse_mode
        self.width, self.height, self.duration = width, height, duration
        self.has_spoiler, self.caption_entities = has_spoiler, caption_entities


@dataclass(kw_only=True)
class InputMediaAudio(InputMedia):
    type: str = "audio"
    duration: Optional[int] = None
    performer: Optional[str] = None
    title: Optional[str] = None

    def __init__(self, media: Union[InputFile, str], caption: Optional[str] = None,
                 parse_mode: Optional[str] = None, duration: Optional[int] = None,
                 performer: Optional[str] = None, title: Optional[str] = None, *,
                 caption_entities: Optional[list[MessageEntity]] = None, type: str = "audio") -> None:
        self.type, self.media, self.caption, self.parse_mode = "audio", media, caption, parse_mode
        self.duration, self.performer, self.title = duration, performer, title
        self.caption_entities = caption_entities


@dataclass(kw_only=True)
class InputMediaDocument(InputMedia):
    type: str = "document"

    def __init__(self, media: Union[InputFile, str], caption: Optional[str] = None,
                 parse_mode: Optional[str] = None, *,
                 caption_entities: Optional[list[MessageEntity]] = None, type: str = "document") -> None:
        self.type, self.media, self.caption, self.parse_mode = "document", media, caption, parse_mode
        self.caption_entities = caption_entities


@dataclass(kw_only=True)
class InputMediaAnimation(InputMediaVideo):
    type: str = "animation"

    def __init__(self, media: Union[InputFile, str], caption: Optional[str] = None,
                 parse_mode: Optional[str] = None, **kwargs: Any) -> None:
        super().__init__(media, caption, parse_mode, **kwargs)
        self.type = "animation"


MediaUnion = Union[InputMediaPhoto, InputMediaVideo, InputMediaAudio, InputMediaDocument]
