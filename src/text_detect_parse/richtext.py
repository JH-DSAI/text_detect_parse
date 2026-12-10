"""Inline rich text: styled spans and their plain-text / markdown renderings."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, replace
from typing import Literal


@dataclass(frozen=True)
class Span:
    """A run of text sharing one style. For math spans `text` is LaTeX."""

    text: str
    bold: bool = False
    italic: bool = False
    strike: bool = False
    link: str | None = None
    math: Literal["inline", "display"] | None = None

    @property
    def _style(self) -> tuple[bool, bool, bool, str | None]:
        return self.bold, self.italic, self.strike, self.link


def merge(spans: Iterable[Span]) -> list[Span]:
    """Drop empty spans and join neighbours with identical style."""
    out: list[Span] = []
    for s in spans:
        if not s.text:
            continue
        if out and not s.math and not out[-1].math and out[-1]._style == s._style:
            out[-1] = replace(out[-1], text=out[-1].text + s.text)
        else:
            out.append(s)
    return out


def strip(spans: Iterable[Span]) -> list[Span]:
    """Merge, then strip whitespace from both ends of the whole sequence."""
    out = merge(spans)
    while out and not out[0].math and not out[0].text.strip():
        out.pop(0)
    while out and not out[-1].math and not out[-1].text.strip():
        out.pop()
    if out and not out[0].math:
        out[0] = replace(out[0], text=out[0].text.lstrip())
    if out and not out[-1].math:
        out[-1] = replace(out[-1], text=out[-1].text.rstrip())
    return out


def to_plain(spans: Iterable[Span]) -> str:
    """Text without styling; math is kept as `$latex$` / `$$latex$$`."""
    return "".join(_math(s) if s.math else s.text for s in spans)


def to_markdown(spans: Iterable[Span]) -> str:
    return "".join(_math(s) if s.math else _styled(s) for s in merge(spans))


def _math(s: Span) -> str:
    return f"$${s.text}$$" if s.math == "display" else f"${s.text}$"


_ESCAPE = re.compile(r"([\\`*_~\[\]$<])")
_EDGES = re.compile(r"(\s*)(.*?)(\s*)", re.DOTALL)


def _styled(s: Span) -> str:
    # Emphasis markers must hug the text, so whitespace stays outside them; each line
    # is wrapped separately because markers do not reliably span a line break.
    marks = "***" if s.bold and s.italic else "**" if s.bold else "*" if s.italic else ""
    lines = []
    for line in s.text.split("\n"):
        m = _EDGES.fullmatch(line)
        assert m  # the pattern matches any string
        lead, core, trail = m.groups()
        if core:
            core = _ESCAPE.sub(r"\\\1", core)
            if s.strike:
                core = f"~~{core}~~"
            core = f"{marks}{core}{marks}"
            if s.link:
                url = s.link.replace(" ", "%20").replace("(", "%28").replace(")", "%29")
                core = f"[{core}]({url})"
        lines.append(lead + core + trail)
    return "\n".join(lines)
