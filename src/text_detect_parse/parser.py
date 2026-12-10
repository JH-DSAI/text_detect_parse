"""Document parsing for txt, pdf and docx files."""

from __future__ import annotations

import codecs
import re
import warnings
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .models import IMAGE_MARK, Block, Document, ImageBlock, TableBlock, TextBlock
from .omml import omml_to_latex
from .richtext import Span, merge, strip, to_markdown, to_plain

if TYPE_CHECKING:
    import pymupdf
    from docx.table import Table, _Cell
    from docx.text.paragraph import Paragraph

_Element = Any  # lxml ships no type stubs

SUPPORTED_EXTENSIONS = (".txt", ".pdf", ".docx")


def parse(
    path: str | Path,
    *,
    parse_images: bool = True,
    parse_tables: bool = True,
) -> Document:
    """Parse a document into an ordered list of text, table and image blocks.

    When `parse_tables` / `parse_images` is False that content is skipped
    entirely (table text is not leaked into the text blocks either).
    Plain-text files contain neither, so the flags have no effect on them.
    """
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(path)
    try:
        parser = _PARSERS[path.suffix.lower()]
    except KeyError:
        raise ValueError(
            f"Unsupported file type {path.suffix!r}; supported: {', '.join(SUPPORTED_EXTENSIONS)}"
        ) from None
    return Document(source=path, blocks=parser(path, parse_images, parse_tables))


def _parse_txt(path: Path, parse_images: bool, parse_tables: bool) -> list[Block]:
    data = path.read_bytes()
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        content = data.decode("utf-16")
    else:
        try:
            content = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            content = data.decode("latin-1")
    paragraphs = re.split(r"\n\s*\n", content.replace("\r\n", "\n").replace("\r", "\n"))
    return [TextBlock(p.strip()) for p in paragraphs if p.strip()]


def _parse_docx(path: Path, parse_images: bool, parse_tables: bool) -> list[Block]:
    import docx
    from docx.table import Table

    doc = docx.Document(str(path))
    numbering = _Numbering(doc)
    anchors = _heading_anchors(doc)
    blocks: list[Block] = []

    for child in _iter_body(doc.element.body):
        tag = _local_name(child)
        if tag == "p":
            blocks += _docx_paragraph(child, doc, numbering, parse_images, anchors)
        elif tag == "tbl" and parse_tables:
            table = Table(child, doc)
            blocks.append(TableBlock(_docx_rows(table)))
    return blocks


def _docx_paragraph(
    child: _Element,
    doc: Any,
    numbering: _Numbering,
    parse_images: bool,
    anchors: dict[str, str],
) -> list[Block]:
    from docx.text.paragraph import Paragraph
    from docx.text.run import Run

    para = Paragraph(child, doc)
    level = _heading_level(para)
    item = numbering.item(para)  # always evaluated: empty items still advance the count
    if level:
        item = None
    blocks: list[Block] = []
    pending: list[Span] = []
    inline: list[ImageBlock] = []  # inline images in `pending`, in order

    def flush_text() -> None:
        nonlocal item
        spans = strip(pending)
        pending.clear()
        text = to_plain(spans)
        images = inline[:]
        inline.clear()
        if text and not text.strip(IMAGE_MARK):  # nothing but pictures: keep them as blocks
            blocks.extend(images)
        elif text:
            md = to_markdown(spans)
            marker, depth = item or (None, 0)
            blocks.append(
                TextBlock(
                    text,
                    level=level,
                    markdown=None if md == text else md,
                    list_marker=marker,
                    list_depth=depth,
                    images=images,
                )
            )
            item = None  # an image splits the paragraph; only the first part is the item

    # Walk content in order so text after an inline image stays after it.
    for kind, element, link in _iter_inline(child, doc.part, anchors=anchors):
        if kind != "run":
            latex = omml_to_latex(element)
            pending.append(Span(latex, math="inline" if kind == "math" else "display"))
            continue
        run = Run(element, para)
        bold, italic, strike = (_run_flag(run, a) for a in ("bold", "italic", "strike"))
        for what, value in _iter_run_content(element):
            if what == "text":
                # Headings are bold by style, so bold adds nothing there.
                pending.append(Span(value, bold and not level, italic, strike, link))
            elif parse_images:
                part = doc.part.related_parts.get(value)
                if part is not None:
                    ext = Path(part.partname).suffix.lstrip(".") or "png"
                    image = ImageBlock(part.blob, ext=ext)
                    if what == "inline_image":
                        pending.append(Span(IMAGE_MARK))
                        inline.append(image)
                    else:  # floating pictures break the paragraph
                        flush_text()
                        blocks.append(image)
    flush_text()
    return blocks


def _run_flag(run: Any, attr: str) -> bool:
    value = getattr(run.font, attr)
    if value is None and run.style is not None:  # character style (e.g. "Strong")
        value = getattr(run.style.font, attr)
    return bool(value)


def _w_child(
    parent: _Element | None, name: str, attr: str | None = None, value: str | None = None
) -> _Element | None:
    """First `w:<name>` child of `parent` (optionally with `w:<attr>` == value)."""
    if parent is not None and (attr is None or value is not None):
        for c in parent.iterchildren():
            if _local_name(c) == name and (attr is None or c.get(_W + attr) == value):
                return c
    return None


def _w_val(parent: _Element | None, name: str) -> str | None:
    child = _w_child(parent, name)
    return None if child is None else child.get(_W + "val")


class _Numbering:
    """List membership and markers for DOCX paragraphs (numPr in the paragraph or its styles)."""

    def __init__(self, doc: Any) -> None:
        try:
            self._root: _Element = doc.part.numbering_part.element
        except Exception:  # no numbering part: every list paragraph degrades to plain text
            self._root = None
        self._counts: dict[str, dict[int, int]] = {}

    def item(self, para: Paragraph) -> tuple[str, int] | None:
        """(marker, nesting level) if `para` is a list item."""
        ref = self._reference(para)
        if ref is None or self._root is None:
            return None
        num_id, ilvl = ref
        num = _w_child(self._root, "num", "numId", num_id)
        if num_id == "0" or num is None:
            return None
        abstract = _w_child(
            self._root, "abstractNum", "abstractNumId", _w_val(num, "abstractNumId")
        )
        lvl = _w_child(abstract, "lvl", "ilvl", str(ilvl))
        # An undefined level inherits its kind (bullet/number) from the nearest defined parent.
        fmt = next(
            (
                f
                for n in range(ilvl, -1, -1)
                if (f := _w_val(_w_child(abstract, "lvl", "ilvl", str(n)), "numFmt"))
            ),
            None,
        )
        start = _w_val(_w_child(num, "lvlOverride", "ilvl", str(ilvl)), "startOverride")
        start = start or _w_val(lvl, "start")

        counts = self._counts.setdefault(num_id, {})
        for deeper in [k for k in counts if k > ilvl]:
            del counts[deeper]  # a new item at this level restarts the sub-levels
        counts[ilvl] = counts[ilvl] + 1 if ilvl in counts else int(start or 1)
        if fmt in ("bullet", "none"):
            return "-", ilvl
        return f"{counts[ilvl]}.", ilvl

    @staticmethod
    def _reference(para: Paragraph) -> tuple[str, int] | None:
        num_id = ilvl = None
        ppr = [para._p.pPr]
        style = para.style
        while style is not None:
            ppr.append(style.element.pPr)
            style = style.base_style
        for pr in ppr:
            num_pr: Any = pr.numPr if pr is not None else None
            if num_pr is None:
                continue
            if num_id is None and num_pr.numId is not None:
                num_id = num_pr.numId.val
            if ilvl is None and num_pr.ilvl is not None:
                ilvl = num_pr.ilvl.val
        return None if num_id is None else (str(num_id), ilvl or 0)


def _local_name(element: _Element) -> str:
    return str(element.tag).rsplit("}", 1)[-1]


def _iter_body(parent: _Element) -> Iterator[_Element]:
    """Yield paragraph/table elements in order, unwrapping content controls (w:sdt)."""
    for child in parent.iterchildren():
        tag = _local_name(child)
        if tag == "sdt":
            for content in child.iterchildren():
                if _local_name(content) == "sdtContent":
                    yield from _iter_body(content)
        elif tag in ("p", "tbl"):
            yield child


_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
# Wrappers that hold runs inside a paragraph (hyperlinks, inline content controls, ...).
_RUN_WRAPPERS = frozenset({"hyperlink", "sdt", "sdtContent", "ins", "smartTag", "fldSimple"})
_IMAGE_REFS = {
    "{http://schemas.openxmlformats.org/drawingml/2006/main}blip": _R + "embed",
    "{urn:schemas-microsoft-com:vml}imagedata": _R + "id",
}


def _iter_inline(
    parent: _Element,
    part: Any,
    link: str | None = None,
    anchors: dict[str, str] | None = None,
) -> Iterator[tuple[str, _Element, str | None]]:
    """Yield ("run" | "math" | "display", element, link) for a paragraph's inline content.

    Looks inside run wrappers; `link` is the target of the enclosing hyperlink, if any.
    """
    for child in parent.iterchildren():
        tag = _local_name(child)
        if tag == "r":
            yield "run", child, link
        elif tag == "oMath":
            yield "math", child, None
        elif tag == "oMathPara":
            for m in child.iterchildren():
                if _local_name(m) == "oMath":
                    yield "display", m, None
        elif tag in _RUN_WRAPPERS:
            is_link = tag in ("hyperlink", "fldSimple")
            inner = _link_target(child, part, anchors or {}) if is_link else None
            yield from _iter_inline(child, part, inner or link, anchors)


def _link_target(element: _Element, part: Any, anchors: dict[str, str]) -> str | None:
    if _local_name(element) == "fldSimple":
        m = re.match(r'\s*HYPERLINK\s+"([^"]+)"', element.get(_W + "instr", ""))
        return m.group(1) if m else None
    rel = part.rels.get(element.get(_R + "id", ""))
    url = rel.target_ref if rel is not None and rel.is_external else None
    if anchor := element.get(_W + "anchor"):
        # Bookmarks on headings link to the heading's markdown slug; others are kept as written.
        return f"{url}#{anchor}" if url else f"#{anchors.get(anchor, anchor)}"
    return str(url) if url else None


def _iter_run_content(run: _Element) -> Iterator[tuple[str, str]]:
    """Yield ("text", str) / ("image", rel id) for a run's content, in document order."""
    for child in run.iterchildren():
        tag = _local_name(child)
        if tag == "t":
            yield "text", child.text or ""
        elif tag == "tab":
            yield "text", "\t"
        elif tag == "cr" or (tag == "br" and child.get(_W + "type") in (None, "textWrapping")):
            yield "text", "\n"
        elif tag == "noBreakHyphen":
            yield "text", "-"
        else:
            for rid, inline in _image_rids(child):
                yield ("inline_image" if inline else "image"), rid


def _image_rids(element: _Element, inline: bool = False) -> Iterator[tuple[str, bool]]:
    """(relationship id, is inline) of pictures under `element`, skipping mc:Fallback copies."""
    attr = _IMAGE_REFS.get(str(element.tag))
    if attr and (rid := element.get(attr)):
        yield rid, inline
    inline = inline or _local_name(element) == "inline"  # wp:inline, not wp:anchor
    for child in element.iterchildren():
        if _local_name(child) != "Fallback":
            yield from _image_rids(child, inline)


def _slugger() -> Callable[[str], str]:
    """GitHub-style heading slugs, de-duplicated (`x`, `x-1`, ...) across calls."""
    seen: dict[str, int] = {}

    def slugify(text: str) -> str:
        slug = re.sub(r"[^\w\- ]", "", text.strip().lower()).replace(" ", "-")
        n = seen.get(slug, 0)
        seen[slug] = n + 1
        return f"{slug}-{n}" if n else slug

    return slugify


def _heading_anchors(doc: Any) -> dict[str, str]:
    """Map bookmark names inside headings to the GitHub-style slug of the rendered heading."""
    from docx.text.paragraph import Paragraph

    anchors: dict[str, str] = {}
    slugify = _slugger()
    for child in _iter_body(doc.element.body):
        if _local_name(child) != "p":
            continue
        para = Paragraph(child, doc)
        if not _heading_level(para):
            continue
        slug = slugify(para.text)
        for el in child.iter():
            if _local_name(el) == "bookmarkStart" and (name := el.get(_W + "name")):
                anchors.setdefault(name, slug)
    return anchors


def _heading_level(para: Paragraph) -> int:
    # Walk base styles so custom styles derived from a heading are recognised.
    style = para.style
    while style is not None:
        name = style.name or ""
        if m := re.fullmatch(r"Heading (\d)", name):
            return min(int(m.group(1)), 6)
        if name == "Title":
            return 1
        style = style.base_style
    return 0


def _docx_rows(table: Table) -> list[list[str]]:
    # A horizontally merged cell shows up several times in one row: keep it once.
    # A vertically merged cell shows up in every row it spans: keep the text in the
    # first row and leave "" below so columns stay aligned.
    seen: set[_Element] = set()
    rows = []
    for row in table.rows:
        in_row: set[_Element] = set()
        cells = []
        for cell in row.cells:
            if cell._tc in in_row:
                continue
            in_row.add(cell._tc)
            cells.append("" if cell._tc in seen else _docx_cell_text(cell))
            seen.add(cell._tc)
        rows.append(cells)
    return rows


def _plain_paragraph(p: _Element, part: Any) -> str:
    spans = []
    for kind, element, _ in _iter_inline(p, part):
        if kind == "run":
            spans += [Span(v) for what, v in _iter_run_content(element) if what == "text"]
        else:
            spans.append(Span(omml_to_latex(element), math="inline"))
    return to_plain(merge(spans))


def _docx_cell_text(cell: _Cell) -> str:
    # cell.text ignores nested tables, so walk the cell body ourselves.
    from docx.table import Table

    parts = []
    for child in _iter_body(cell._tc):
        if _local_name(child) == "p":
            parts.append(_plain_paragraph(child, cell.part))
        else:
            parts.extend(" | ".join(r) for r in _docx_rows(Table(child, cell)))
    return "\n".join(parts).strip()


def _parse_pdf(path: Path, parse_images: bool, parse_tables: bool) -> list[Block]:
    import pymupdf

    blocks: list[Block] = []
    with pymupdf.open(path) as pdf:
        toc = _pdf_outline(pdf)
        matched: dict[int, TextBlock] = {}  # outline index -> the heading block it became
        for page_no, page in enumerate(pdf, 1):
            # Always locate tables so their text is excluded from the text
            # blocks, even when table parsing is disabled.
            try:
                tables = page.find_tables().tables
            except Exception as e:
                warnings.warn(f"Table detection failed on page {page_no}: {e}", stacklevel=3)
                tables = []
            table_boxes = [pymupdf.Rect(t.bbox) for t in tables]

            links = _pdf_links(page, toc)

            # (bbox, block) in PyMuPDF's native order, which follows the content stream
            # and so keeps columns together; sorting by position would interleave them.
            found: list[tuple[pymupdf.Rect, Block]] = []
            spans_of: dict[int, list[Span]] = {}
            flags = pymupdf.TEXTFLAGS_RAWDICT | pymupdf.TEXT_COLLECT_STYLES  # styles: strikeout
            raw = page.get_text("rawdict", flags=flags, sort=False)["blocks"]
            images = [
                (pymupdf.Rect(b["bbox"]), ImageBlock(b["image"], b.get("ext", "png"), page=page_no))
                for b in raw
                if b["type"] == 1 and parse_images
            ]
            placed: set[int] = set()  # images that ended up inside a line of text
            for b in raw:
                box = pymupdf.Rect(b["bbox"])
                if b["type"] == 0 and not any(_mostly_inside(box, t) for t in table_boxes):
                    for x0, tb in _pdf_text_blocks(b, links, page_no, spans_of, images, placed):
                        found.append((pymupdf.Rect(x0, box.y0, box.x1, box.y1), tb))
            for box, img in images:
                if id(img) not in placed:
                    _insert_by_position(found, box, img)

            # Before list depths: a numbered heading must not count as a list item.
            matched |= _promote_headings(found, spans_of, toc, page_no)
            _set_list_depths(found)

            if parse_tables:
                for t, box in sorted(
                    zip(tables, table_boxes, strict=True), key=lambda tb: tb[1].y0, reverse=True
                ):
                    rows = [[c or "" for c in r] for r in t.extract()]
                    _insert_by_position(found, box, TableBlock(rows, page=page_no))

            blocks += [blk for _, blk in found]
    _resolve_goto_links(blocks, matched)
    return blocks


def _insert_by_position(
    found: list[tuple[pymupdf.Rect, Block]], box: pymupdf.Rect, blk: Block
) -> None:
    """Put a table or picture before the first block that starts at or below it.

    Only blocks in its own column span are compared (the stream order is not sorted by y);
    with none below, it goes after the last such block.
    """
    beside = [i for i, (b, _) in enumerate(found) if b.x0 < box.x1 and b.x1 > box.x0]
    at = next((i for i in beside if found[i][0].y0 >= box.y0), None)
    if at is None:
        at = beside[-1] + 1 if beside else len(found)
    found.insert(at, (box, blk))


@dataclass
class _OutlineEntry:
    level: int
    title: str
    page: int  # 1-based
    y: float  # destination, from the top of the page


def _pdf_outline(pdf: pymupdf.Document) -> list[_OutlineEntry]:
    """The PDF's bookmarks/table of contents that point at a position in the document."""
    out = []
    for level, title, page, dest in pdf.get_toc(simple=False):
        if page >= 1 and title.strip():
            to = dest.get("to")
            out.append(_OutlineEntry(level, title, page, to.y if to is not None else 0.0))
    return out


def _pdf_links(page: pymupdf.Page, toc: list[_OutlineEntry]) -> list[tuple[pymupdf.Rect, str]]:
    """Link rectangles with their target: a URL, or `#__tocN__` for a jump to outline entry N."""
    import pymupdf

    links = []
    for ln in page.get_links():
        if ln.get("kind") == pymupdf.LINK_URI and ln.get("uri"):
            links.append((pymupdf.Rect(ln["from"]), ln["uri"]))
        elif ln.get("kind") == pymupdf.LINK_GOTO and ln.get("to") is not None:
            near = [
                (abs(e.y - ln["to"].y), i)
                for i, e in enumerate(toc)
                if e.page == ln.get("page", -1) + 1 and abs(e.y - ln["to"].y) <= _GOTO_TOLERANCE
            ]
            if near:
                links.append((pymupdf.Rect(ln["from"]), f"#__toc{min(near)[1]}__"))
    return links


def _promote_headings(
    found: list[tuple[pymupdf.Rect, Block]],
    spans_of: dict[int, list[Span]],
    toc: list[_OutlineEntry],
    page_no: int,
) -> dict[int, TextBlock]:
    """Turn the text blocks the outline names on this page into headings (index -> block)."""

    def norm(text: str) -> str:
        return " ".join(text.split())

    promoted: dict[int, TextBlock] = {}
    for i, entry in enumerate(toc):
        if entry.page != page_no:
            continue
        cands = [
            (abs(box.y0 - entry.y), blk)
            for box, blk in found
            if isinstance(blk, TextBlock)
            and not blk.level
            and id(blk) in spans_of
            and norm(f"{blk.list_marker or ''} {blk.text}") == norm(entry.title)
        ]
        if not cands:
            continue
        blk = min(cands, key=lambda c: c[0])[1]
        spans = [replace(s, bold=False) for s in spans_of[id(blk)]]  # headings are bold anyway
        if blk.list_marker:  # the "7." of a numbered heading is part of its title
            spans.insert(0, Span(f"{blk.list_marker} "))
        blk.text = to_plain(spans)
        md = to_markdown(spans)
        blk.markdown = None if md == blk.text else md
        blk.level = min(entry.level, 6)
        blk.list_marker, blk.list_depth = None, 0
        promoted[i] = blk
    return promoted


_TOC_LINK = re.compile(r"\[((?:\\.|[^\]\\])*)\]\(#__toc(\d+)__\)")


def _resolve_goto_links(blocks: list[Block], matched: dict[int, TextBlock]) -> None:
    """Point internal links at their heading's slug; drop links whose target is no heading."""
    slugify = _slugger()
    slugs: dict[int, str] = {}
    by_block = {id(b): i for i, b in matched.items()}
    for blk in blocks:
        if isinstance(blk, TextBlock) and blk.level and id(blk) in by_block:
            slugs[by_block[id(blk)]] = slugify(blk.text)

    def sub(m: re.Match[str]) -> str:
        slug = slugs.get(int(m[2]))
        return f"[{m[1]}](#{slug})" if slug else m[1]

    for blk in blocks:
        if isinstance(blk, TextBlock) and blk.markdown and "#__toc" in blk.markdown:
            blk.markdown = _TOC_LINK.sub(sub, blk.markdown)
            if blk.markdown == blk.text:
                blk.markdown = None


# Numbers, letters and small roman numerals ("a.", "iv)"); letters are renumbered afterwards.
_MARK = (
    r"\s*(?:(?P<bullet>[•◦▪▫●○■□‣⁃∙·–—\-\ue000-\uf8ff])"
    r"|(?P<number>\d{1,3}|iv|ix|v?i{1,3}|[a-z])[.)])"
)
_LIST_MARKER = re.compile(_MARK + r"\s+(?=\S)")
_LONE_MARKER = re.compile(_MARK + r"\s*$")
_BOLD, _ITALIC = 16, 2  # PyMuPDF span flags
_INDENT_TOLERANCE = 3  # points
_INLINE_GAP = 30  # points a picture may sit from the text it ends or starts a line with
_GOTO_TOLERANCE = 20  # points between a link's destination and the outline entry it targets


def _pdf_text_blocks(
    block: dict[str, Any],
    links: list[tuple[pymupdf.Rect, str]],
    page_no: int,
    spans_of: dict[int, list[Span]] | None = None,
    images: list[tuple[pymupdf.Rect, ImageBlock]] | None = None,
    placed: set[int] | None = None,
) -> list[tuple[float, TextBlock]]:
    """One PyMuPDF text block as (left edge, TextBlock): plain, or split per list item.

    `spans_of`, when given, receives each block's spans keyed by `id(block)`. Pictures from
    `images` that sit in a line of text become inline (IMAGE_MARK + `TextBlock.images`) and
    their ids are added to `placed`.
    """
    rows: list[_Row] = []
    for ln in block["lines"]:
        spans = merge(s for sp in _courier_bullet(ln["spans"]) for s in _pdf_spans(sp, links))
        if to_plain(spans).strip():
            x0, y0, x1, y1 = ln["bbox"]
            rows.append(_Row(x0, y0, x1, y1, spans))
    if images and placed is not None:
        _attach_inline_images(rows, images, placed)
    lines = [(r.x0, r.spans) for r in rows]
    pictures = [img for r in rows for img in r.images]  # in order of their marks

    head: list[list[Span]] = []
    items: list[tuple[str, float, list[list[Span]]]] = []  # marker, x0, lines
    for i, (x0, spans) in enumerate(lines):
        text = to_plain(spans)
        m = _LIST_MARKER.match(text)
        # A marker alone on its line (text starts on the next) still opens an item.
        lone = _LONE_MARKER.match(text) if i + 1 < len(lines) else None
        m = m or lone
        if m:
            marker = f"{m['number']}." if m["number"] else "-"
            items.append((marker, x0, [_drop_prefix(spans, m.end())]))
        elif items:
            items[-1][2].append(spans)
        else:
            head.append(spans)

    def make(rows: list[list[Span]], marker: str | None = None) -> TextBlock:
        if marker:  # hanging indent of continuation lines is layout, not content
            rows = [rows[0], *(strip(r) for r in rows[1:])]
        joined = [s for i, row in enumerate(rows) for s in ([Span("\n")] if i else []) + row]
        spans = strip(joined)
        text = to_plain(spans)
        md = to_markdown(spans)
        tb = TextBlock(
            text,
            page=page_no,
            markdown=None if md == text else md,
            list_marker=marker,
            images=[pictures.pop(0) for _ in range(text.count(IMAGE_MARK))],
        )
        if spans_of is not None:
            spans_of[id(tb)] = spans
        return tb

    out = [(lines[0][0], make(head))] if head else []
    out += [(x0, make(rows, marker)) for marker, x0, rows in items]
    return [(x0, tb) for x0, tb in out if tb.text]


@dataclass
class _Row:
    """One line of a PyMuPDF text block, with the pictures embedded in it."""

    x0: float
    y0: float
    x1: float
    y1: float
    spans: list[Span]
    images: list[ImageBlock] = field(default_factory=list)


def _attach_inline_images(
    rows: list[_Row], images: list[tuple[pymupdf.Rect, ImageBlock]], placed: set[int]
) -> None:
    """Embed pictures that sit on a line of text as IMAGE_MARK, joining the halves they split."""
    for box, img in images:
        if id(img) in placed:
            continue
        hits = sorted(
            (
                r
                for r in rows
                if min(r.y1, box.y1) - max(r.y0, box.y0) >= (r.y1 - r.y0) / 2  # shares the line
            ),
            key=lambda r: r.x0,
        )
        if not hits or any(
            r.x0 < box.x1 - _INDENT_TOLERANCE and r.x1 > box.x0 + _INDENT_TOLERANCE for r in hits
        ):  # none, or drawn over the text
            continue
        left = [r for r in hits if r.x1 <= box.x0 + _INDENT_TOLERANCE]
        right = hits[len(left) :]
        if left and right:
            a, b = left[-1], right[0]
            a.spans, a.images, a.x1 = (
                [*a.spans, Span(IMAGE_MARK), *b.spans],
                [*a.images, img, *b.images],
                b.x1,
            )
            rows.remove(b)
        elif left and box.x0 - left[-1].x1 <= _INLINE_GAP:
            left[-1].spans.append(Span(IMAGE_MARK))
            left[-1].images.append(img)
        elif right and right[0].x0 - box.x1 <= _INLINE_GAP:
            right[0].spans.insert(0, Span(IMAGE_MARK))
            right[0].images.insert(0, img)
        else:
            continue
        placed.add(id(img))


def _courier_bullet(spans: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Word's second-level bullet is a Courier "o"; show it as a bullet so it reads as a marker."""
    first = spans[0] if spans else None
    if (
        first is None
        or "".join(c["c"] for c in first["chars"]).strip() != "o"
        or "courier" not in str(first["font"]).lower()
        or len(spans) < 2
    ):
        return spans
    chars = [{**c, "c": "•"} if c["c"] == "o" else c for c in first["chars"]]
    return [{**first, "chars": chars}, *spans[1:]]


def _set_list_depths(found: list[tuple[pymupdf.Rect, Block]]) -> None:
    """Nesting from indentation: rank of an item's left edge within its run of list items."""
    run: list[TextBlock] = []
    edges: list[float] = []

    def close() -> None:
        indents: list[float] = []
        for x in sorted(edges):
            if not indents or x - indents[-1] > _INDENT_TOLERANCE:
                indents.append(x)
        for blk, x in zip(run, edges, strict=True):
            blk.list_depth = max(i for i, e in enumerate(indents) if e <= x + _INDENT_TOLERANCE)
        counters: dict[int, int] = {}  # per depth, so "a. b. c." and "i." read as 1. 2. 3.
        for blk in run:
            d = blk.list_depth
            counters = {k: v for k, v in counters.items() if k <= d}
            number = (blk.list_marker or "-")[:-1]
            if number.isdigit():
                counters[d] = int(number)
            elif blk.list_marker != "-":
                counters[d] = counters.get(d, 0) + 1
                blk.list_marker = f"{counters[d]}."
            else:
                counters.pop(d, None)
        run.clear()
        edges.clear()

    for box, blk in found:
        if isinstance(blk, TextBlock) and blk.is_list_item:
            run.append(blk)
            edges.append(box.x0)
        else:
            close()
    close()


def _drop_prefix(spans: list[Span], n: int) -> list[Span]:
    """Remove the first `n` characters (a list marker) from a span sequence."""
    out = []
    for s in spans:
        cut = min(n, len(s.text))
        n -= cut
        if cut < len(s.text):
            out.append(replace(s, text=s.text[cut:]))
    return out


def _pdf_spans(span: dict[str, Any], links: list[tuple[pymupdf.Rect, str]]) -> list[Span]:
    font = str(span["font"]).lower()
    bold = bool(span["flags"] & _BOLD) or "bold" in font
    italic = bool(span["flags"] & _ITALIC) or "italic" in font or "oblique" in font
    strike = bool(span.get("char_flags", 0) & 1)
    if not links:
        return [Span("".join(c["c"] for c in span["chars"]), bold, italic, strike)]
    out = []
    for c in span["chars"]:
        x0, y0, x1, y1 = c["bbox"]
        pt = ((x0 + x1) / 2, (y0 + y1) / 2)
        url = next((u for rect, u in links if rect.contains(pt)), None)
        out.append(Span(c["c"], bold, italic, strike, url))
    return out


def _mostly_inside(box: pymupdf.Rect, container: pymupdf.Rect) -> bool:
    area = box.get_area()
    return bool(area > 0 and (box & container).get_area() / area > 0.5)


_PARSERS: dict[str, Callable[[Path, bool, bool], list[Block]]] = {
    ".txt": _parse_txt,
    ".docx": _parse_docx,
    ".pdf": _parse_pdf,
}
