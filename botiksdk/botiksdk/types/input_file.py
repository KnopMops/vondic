"""Файлы для отправки ботом.

Способы передать файл в ``send_photo``/``send_document``/…:

* ``FSInputFile("cat.jpg")`` — файл с диска;
* ``BufferedInputFile(data, filename="cat.jpg")`` — байты в памяти;
* ``URLInputFile("https://…")`` или просто строка ``"https://…"`` — ссылка;
* ``file_id`` из полученного сообщения (в Вондике это постоянная ссылка на файл).
"""
from __future__ import annotations

import mimetypes
import os
from pathlib import Path
from typing import Optional, Union


class InputFile:
    """Файл для загрузки на сервер.

    Совместимость с botiksdk < 1.0: ``InputFile(path="a.jpg")`` и
    ``InputFile(file_bytes=b"...", filename="a.jpg")`` по-прежнему работают.
    """

    def __init__(
        self,
        path: Union[str, Path, None] = None,
        filename: Optional[str] = None,
        file_bytes: Optional[bytes] = None,
        *,
        content_type: Optional[str] = None,
    ) -> None:
        if path is None and file_bytes is None and type(self) is InputFile:
            raise ValueError("Укажите path или file_bytes")
        self.path = Path(path) if path is not None else None
        self._data = file_bytes
        self.filename = filename or (self.path.name if self.path else "file")
        self.content_type = content_type or mimetypes.guess_type(self.filename)[0] or "application/octet-stream"

    def read(self) -> bytes:
        """Содержимое файла (читается при отправке, а не при создании объекта)."""
        if self._data is not None:
            return self._data
        if self.path is not None:
            return self.path.read_bytes()
        raise ValueError("У файла нет содержимого")

    def to_base64(self) -> str:
        """Совместимость с botiksdk < 1.0."""
        import base64

        return base64.b64encode(self.read()).decode()

    def __repr__(self) -> str:
        return f"{type(self).__name__}({self.filename!r})"


class FSInputFile(InputFile):
    """Файл с диска: ``FSInputFile("photo.jpg")``."""

    def __init__(self, path: Union[str, Path, os.PathLike], filename: Optional[str] = None,
                 *, content_type: Optional[str] = None) -> None:
        super().__init__(path=Path(path), filename=filename, content_type=content_type)


class BufferedInputFile(InputFile):
    """Файл из байтов в памяти: ``BufferedInputFile(png_bytes, filename="chart.png")``."""

    def __init__(self, file: bytes, filename: str, *, content_type: Optional[str] = None) -> None:
        super().__init__(file_bytes=file, filename=filename, content_type=content_type)

    @classmethod
    def from_file(cls, path: Union[str, Path], filename: Optional[str] = None) -> "BufferedInputFile":
        p = Path(path)
        return cls(p.read_bytes(), filename or p.name)


class URLInputFile(InputFile):
    """Файл по ссылке. Сервер Вондика не скачивает его — пользователи получат ссылку как есть."""

    def __init__(self, url: str, filename: Optional[str] = None) -> None:
        self.url = url
        self.path = None
        self._data = None
        self.filename = filename or url.rsplit("/", 1)[-1] or "file"
        self.content_type = mimetypes.guess_type(self.filename)[0] or "application/octet-stream"

    def read(self) -> bytes:
        raise TypeError("URLInputFile передаётся ссылкой и не читается")


#: Что можно передать вместо файла: загружаемый файл, ссылку или file_id.
InputFileOrStr = Union[InputFile, str]
