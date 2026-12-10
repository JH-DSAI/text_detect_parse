"""Format-independent document model."""

from __future__ import annotations

import base64
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote

_INDENT = "    "  # per list nesting level
IMAGE_MARK = "\ufffc"  # stands for an inline image inside TextBlock.text / .markdown


@dataclass
class TextBlock:
    text: str  # plain text; equations appear as `$latex$`, inline images as IMAGE_MARK
    level: int = 0  # heading level (1-6); 0 means body text
    page: int | None = None
    markdown: str | None = None  # inline-styled markdown (emphasis, links); None if same as text
    list_marker: str | None = None  # "-" or "3." when this block is a list item
    list_depth: int = 0  # nesting level of the list item (0 = top level)
    images: list[ImageBlock] = field(default_factory=list)  # inline images, one per IMAGE_MARK

    type: Literal["text"] = "text"

    @property
    def is_list_item(self) -> bool:
        return bool(self.list_marker) and not self.level

    def to_text(self) -> str:
        """Plain text without inline images; list items get their marker and nesting indent."""
        text = self.text.replace(IMAGE_MARK, "")
        return self._as_list_item(text) if self.is_list_item else text

    def to_markdown(
        self, image_markdown: Callable[[ImageBlock], str] | None = None, **_: Any
    ) -> str:
        """Markdown; `image_markdown` renders inline images (default `ImageBlock.to_markdown`)."""
        render = image_markdown or (lambda img: img.to_markdown())
        body = self.text if self.markdown is None else self.markdown
        if self.images:
            parts = iter(self.images)
            body = re.sub(re.escape(IMAGE_MARK), lambda _: render(next(parts)), body)
        if self.level:
            return f"{'#' * self.level} {' '.join(body.split())}"  # headings are one line
        if self.is_list_item:
            return self._as_list_item(body)
        return body

    def _as_list_item(self, body: str) -> str:
        indent = _INDENT * self.list_depth
        marker = self.list_marker or ""
        pad = indent + " " * (len(marker) + 1)
        return f"{indent}{marker} " + body.replace("\n", "\n" + pad)

    def to_dict(self, **kw: Any) -> dict[str, Any]:
        return {
            "type": self.type,
            "text": self.text,
            "level": self.level,
            "page": self.page,
            "markdown": self.markdown,
            "list_marker": self.list_marker,
            "list_depth": self.list_depth,
            "images": [i.to_dict(**kw) for i in self.images],
        }


@dataclass
class TableBlock:
    rows: list[list[str]]
    page: int | None = None

    type: Literal["table"] = "table"

    def to_markdown(self, **_: Any) -> str:
        width = max((len(r) for r in self.rows), default=0)
        if not width:
            return ""
        rows = [[_cell(c) for c in r] + [""] * (width - len(r)) for r in self.rows]
        header, *body = rows
        lines = ["| " + " | ".join(header) + " |", "|" + " --- |" * width]
        lines += ["| " + " | ".join(r) + " |" for r in body]
        return "\n".join(lines)

    def to_dict(self, **_: Any) -> dict[str, Any]:
        return {"type": self.type, "rows": self.rows, "page": self.page}


@dataclass
class ImageBlock:
    data: bytes
    ext: str = "png"
    page: int | None = None
    path: Path | None = None  # set when images are saved to disk

    type: Literal["image"] = "image"

    def to_markdown(self, **_: Any) -> str:
        if self.path:
            return f"![image]({quote(self.path.as_posix())})"
        return f"[image: page {self.page}]" if self.page else "[image]"

    def to_dict(self, include_data: bool = False, **_: Any) -> dict[str, Any]:
        d: dict[str, Any] = {
            "type": self.type,
            "ext": self.ext,
            "page": self.page,
            "path": str(self.path) if self.path else None,
            "size_bytes": len(self.data),
        }
        if include_data:
            d["data_base64"] = base64.b64encode(self.data).decode("ascii")
        return d


Block = TextBlock | TableBlock | ImageBlock


@dataclass
class Document:
    source: Path
    blocks: list[Block] = field(default_factory=list)

    @property
    def tables(self) -> list[TableBlock]:
        return [b for b in self.blocks if isinstance(b, TableBlock)]

    @property
    def images(self) -> list[ImageBlock]:
        """All images in reading order, including those inline in text blocks."""
        out: list[ImageBlock] = []
        for b in self.blocks:
            if isinstance(b, ImageBlock):
                out.append(b)
            elif isinstance(b, TextBlock):
                out += b.images
        return out

    @property
    def text(self) -> str:
        """Text blocks only, joined by blank lines; tables and images are omitted."""
        texts = [b for b in self.blocks if isinstance(b, TextBlock)]
        return join_blocks((b, b.to_text()) for b in texts)

    def to_markdown(self) -> str:
        return join_blocks((b, m) for b in self.blocks if (m := b.to_markdown())) + "\n"

    def to_dict(self, include_image_data: bool = False) -> dict[str, Any]:
        return {
            "source": str(self.source),
            "blocks": [b.to_dict(include_data=include_image_data) for b in self.blocks],
        }

    def to_openai_string(self) -> str:
        """One markdown string (images inlined as data URLs) for an OpenAI-compatible endpoint."""
        from .openai import to_openai_string

        return to_openai_string(self)

    def save_images(self, directory: str | Path) -> None:
        """Write every image to `directory` and record the path on the block."""
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        for i, img in enumerate(self.images, 1):
            img.path = directory / f"{self.source.stem}_image_{i:03d}.{img.ext}"
            img.path.write_bytes(img.data)


def join_blocks(rendered: Iterable[tuple[Block, str]]) -> str:
    """Join rendered blocks with blank lines; consecutive list items stay one list.

    A top-level switch between bullets and numbers starts a new list (blank line).
    """
    out = ""
    in_list = False
    top_bullet = False  # kind of the latest top-level item
    for block, text in rendered:
        item = isinstance(block, TextBlock) and block.is_list_item
        same_list = False
        if item:
            assert isinstance(block, TextBlock)
            if block.list_depth:
                same_list = in_list
            else:
                bullet = block.list_marker == "-"
                same_list = in_list and bullet == top_bullet
                top_bullet = bullet
        if out:
            out += "\n" if same_list else "\n\n"
        out += text
        in_list = item
    return out


_MATH = re.compile(r"(\$\$?[^$]+\$\$?)")


def _cell(value: str) -> str:
    # Backslashes are escaped except inside $math$, where LaTeX needs them verbatim.
    parts = _MATH.split(" ".join(value.split()))
    return "".join(
        p.replace("|", "\\|") if i % 2 else p.replace("\\", "\\\\").replace("|", "\\|")
        for i, p in enumerate(parts)
    )
