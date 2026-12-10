import io
from collections.abc import Callable
from pathlib import Path

import docx
import pymupdf
import pytest
from conftest import PNG, draw_table

from text_detect_parse import Document, ImageBlock, TableBlock, TextBlock, parse
from text_detect_parse.models import IMAGE_MARK


def kinds(doc: Document) -> list[str]:
    return [b.type for b in doc.blocks]


def texts(doc: Document) -> list[TextBlock]:
    return [b for b in doc.blocks if isinstance(b, TextBlock)]


# ---- general ---------------------------------------------------------------


def test_unsupported_extension(tmp_path: Path) -> None:
    (tmp_path / "x.csv").write_text("a")
    with pytest.raises(ValueError, match="Unsupported"):
        parse(tmp_path / "x.csv")


def test_missing_file(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        parse(tmp_path / "nope.txt")


def test_accepts_str_path_and_uppercase_extension(tmp_path: Path) -> None:
    p = tmp_path / "A.TXT"
    p.write_text("hello")
    assert parse(str(p)).text == "hello"


# ---- txt -------------------------------------------------------------------


def test_txt_paragraphs(txt_file: Path) -> None:
    doc = parse(txt_file, parse_images=False, parse_tables=False)
    assert [b.text for b in texts(doc)] == ["First para\nstill first", "Second para"]


def test_txt_flags_are_noops(txt_file: Path) -> None:
    assert parse(txt_file).blocks == parse(txt_file, parse_images=False, parse_tables=False).blocks


def test_txt_empty(tmp_path: Path) -> None:
    p = tmp_path / "e.txt"
    p.write_text("  \n\n  \n")
    assert parse(p).blocks == []


def test_txt_crlf_and_bom(tmp_path: Path) -> None:
    p = tmp_path / "w.txt"
    p.write_bytes(b"\xef\xbb\xbfone\r\n\r\ntwo\r\n")
    assert [b.text for b in texts(parse(p))] == ["one", "two"]


def test_txt_bare_cr_and_utf16(tmp_path: Path) -> None:
    p = tmp_path / "cr.txt"
    p.write_bytes(b"one\r\rtwo")
    assert [b.text for b in texts(parse(p))] == ["one", "two"]
    u = tmp_path / "u16.txt"
    u.write_text("caf\u00e9\n\nnew", encoding="utf-16")
    assert [b.text for b in texts(parse(u))] == ["caf\u00e9", "new"]


def test_txt_latin1_fallback(tmp_path: Path) -> None:
    p = tmp_path / "l.txt"
    p.write_bytes("caf\xe9".encode("latin-1"))
    assert parse(p).text == "café"


# ---- docx ------------------------------------------------------------------


def test_docx_all(docx_file: Path) -> None:
    doc = parse(docx_file)
    assert kinds(doc) == ["text", "text", "table", "image", "text"]
    assert texts(doc)[0].level == 1
    assert doc.tables[0].rows == [["h1", "h2"], ["c1", "c2"]]
    assert doc.images[0].data == PNG
    assert doc.images[0].ext == "png"


def test_docx_flags(docx_file: Path) -> None:
    assert "table" not in kinds(parse(docx_file, parse_tables=False))
    assert "image" not in kinds(parse(docx_file, parse_images=False))
    assert kinds(parse(docx_file, parse_images=False, parse_tables=False)) == ["text"] * 3


def test_docx_table_text_not_leaked_when_disabled(docx_file: Path) -> None:
    assert "c1" not in parse(docx_file, parse_tables=False).text


def test_docx_heading_levels_and_title(tmp_path: Path) -> None:
    d = docx.Document()
    d.add_heading("T", level=0)
    d.add_heading("H2", level=2)
    d.add_heading("H9", level=9)
    d.add_paragraph("body")
    p = tmp_path / "h.docx"
    d.save(str(p))
    assert [(b.text, b.level) for b in texts(parse(p))] == [
        ("T", 1),
        ("H2", 2),
        ("H9", 6),
        ("body", 0),
    ]


def test_docx_blank_paragraphs_skipped(tmp_path: Path) -> None:
    d = docx.Document()
    d.add_paragraph("")
    d.add_paragraph("   ")
    d.add_paragraph("x")
    p = tmp_path / "b.docx"
    d.save(str(p))
    assert [b.text for b in texts(parse(p))] == ["x"]


def test_docx_merged_cells_not_duplicated(tmp_path: Path) -> None:
    d = docx.Document()
    t = d.add_table(rows=2, cols=2)
    t.cell(0, 0).merge(t.cell(0, 1)).text = "merged"
    t.cell(1, 0).text = "a"
    t.cell(1, 1).text = "b"
    p = tmp_path / "m.docx"
    d.save(str(p))
    assert parse(p).tables[0].rows == [["merged"], ["a", "b"]]


def test_docx_vertical_merge_not_repeated(tmp_path: Path) -> None:
    d = docx.Document()
    t = d.add_table(rows=3, cols=2)
    t.cell(0, 0).merge(t.cell(2, 0)).text = "tall"
    for i in range(3):
        t.cell(i, 1).text = str(i)
    p = tmp_path / "v.docx"
    d.save(str(p))
    assert parse(p).tables[0].rows == [["tall", "0"], ["", "1"], ["", "2"]]


def test_docx_nested_table_text_kept(tmp_path: Path) -> None:
    d = docx.Document()
    outer = d.add_table(rows=1, cols=1)
    cell = outer.cell(0, 0)
    cell.text = "outer"
    inner = cell.add_table(rows=1, cols=2)
    inner.cell(0, 0).text = "in1"
    inner.cell(0, 1).text = "in2"
    p = tmp_path / "n.docx"
    d.save(str(p))
    assert parse(p).tables[0].rows == [["outer\nin1 | in2"]]


def test_docx_content_control_body_not_dropped(tmp_path: Path) -> None:
    from docx.oxml import parse_xml

    d = docx.Document()
    para = d.add_paragraph("inside control")
    xml = (
        '<w:sdt xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:sdtContent/></w:sdt>"
    )
    sdt = parse_xml(xml)
    para._p.addprevious(sdt)
    sdt[0].append(para._p)
    p = tmp_path / "s.docx"
    d.save(str(p))
    assert [b.text for b in texts(parse(p))] == ["inside control"]


def test_docx_custom_style_based_on_heading(tmp_path: Path) -> None:
    from docx.enum.style import WD_STYLE_TYPE

    d = docx.Document()
    style = d.styles.add_style("My Heading", WD_STYLE_TYPE.PARAGRAPH)
    style.base_style = d.styles["Heading 2"]
    d.add_paragraph("custom", style="My Heading")
    p = tmp_path / "c.docx"
    d.save(str(p))
    assert [(b.text, b.level) for b in texts(parse(p))] == [("custom", 2)]


def test_docx_multiple_images_in_order(tmp_path: Path) -> None:
    d = docx.Document()
    d.add_paragraph("before")
    d.add_picture(io.BytesIO(PNG))
    d.add_paragraph("middle")
    d.add_picture(io.BytesIO(PNG))
    p = tmp_path / "i.docx"
    d.save(str(p))
    assert kinds(parse(p)) == ["text", "image", "text", "image"]


def test_docx_inline_image_stays_inline(tmp_path: Path) -> None:
    d = docx.Document()
    para = d.add_paragraph("before ")
    para.add_run().add_picture(io.BytesIO(PNG))
    para.add_run(" after")
    p = tmp_path / "inline.docx"
    d.save(str(p))
    doc = parse(p)
    (block,) = doc.blocks
    assert isinstance(block, TextBlock)
    assert block.text == "before \ufffc after"
    assert [i.data for i in block.images] == [PNG]
    assert doc.images == block.images
    assert block.to_markdown() == "before [image] after"
    assert doc.text == "before  after"
    assert [b.text for b in texts(parse(p, parse_images=False))] == ["before  after"]


def test_docx_paragraph_of_only_inline_image_is_image_block(tmp_path: Path) -> None:
    d = docx.Document()
    d.add_paragraph().add_run().add_picture(io.BytesIO(PNG))
    assert kinds(parse(_save(d, tmp_path))) == ["image"]


def test_docx_floating_image_splits_paragraph(tmp_path: Path) -> None:
    p = _docx_with_paragraph_xml(
        tmp_path,
        "<w:r><w:t>A </w:t><w:drawing>"
        '<wp:anchor xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing">'
        '<a:blip r:embed="RID"/></wp:anchor></w:drawing><w:t> B</w:t></w:r>',
    )
    doc = parse(p)
    assert kinds(doc) == ["text", "image", "text"]
    assert [b.text for b in texts(doc)] == ["A", "B"]


def _docx_with_paragraph_xml(tmp_path: Path, inner: str) -> Path:
    from docx.oxml import parse_xml

    d = docx.Document()
    para = d.add_paragraph()
    rid, _ = d.part.get_or_add_image(io.BytesIO(PNG))
    ns = (
        'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
        'xmlns:v="urn:schemas-microsoft-com:vml" '
        'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"'
    )
    for el in parse_xml(f"<w:p {ns}>{inner.replace('RID', rid)}</w:p>"):
        para._p.append(el)
    p = tmp_path / "x.docx"
    d.save(str(p))
    return p


def test_docx_image_between_text_in_one_run(tmp_path: Path) -> None:
    p = _docx_with_paragraph_xml(
        tmp_path,
        '<w:r><w:t>A</w:t><w:drawing><a:blip r:embed="RID"/></w:drawing><w:t>B</w:t></w:r>',
    )
    doc = parse(p)
    assert kinds(doc) == ["text", "image", "text"]
    assert [b.text for b in texts(doc)] == ["A", "B"]


def test_docx_vml_image_and_alternate_content_not_duplicated(tmp_path: Path) -> None:
    p = _docx_with_paragraph_xml(
        tmp_path,
        '<w:r><w:pict><v:shape><v:imagedata r:id="RID"/></v:shape></w:pict></w:r>'
        "<w:r><mc:AlternateContent>"
        '<mc:Choice><w:drawing><a:blip r:embed="RID"/></w:drawing></mc:Choice>'
        '<mc:Fallback><w:pict><v:imagedata r:id="RID"/></w:pict></mc:Fallback>'
        "</mc:AlternateContent></w:r>",
    )
    assert kinds(parse(p)) == ["image", "image"]
    assert kinds(parse(p, parse_images=False)) == []


def test_docx_inline_wrappers_text_kept(tmp_path: Path) -> None:
    p = _docx_with_paragraph_xml(
        tmp_path,
        "<w:r><w:t>a </w:t></w:r>"
        "<w:sdt><w:sdtContent><w:r><w:t>b </w:t></w:r></w:sdtContent></w:sdt>"
        "<w:ins><w:r><w:t>c</w:t></w:r></w:ins>",
    )
    assert [b.text for b in texts(parse(p))] == ["a b c"]


def test_docx_corrupt(tmp_path: Path) -> None:
    p = tmp_path / "bad.docx"
    p.write_bytes(b"not a zip")
    with pytest.raises(Exception, match=r".+"):
        parse(p)


# ---- pdf -------------------------------------------------------------------


def test_pdf_all(pdf_file: Path) -> None:
    doc = parse(pdf_file)
    assert kinds(doc) == ["text", "table", "image", "text"]
    assert doc.tables[0].rows == [["r0c0", "r0c1"], ["r1c0", "r1c1"], ["r2c0", "r2c1"]]
    assert doc.tables[0].page == 1
    assert isinstance(doc.blocks[2], ImageBlock) and doc.blocks[2].data


def test_pdf_flags_skip_content(pdf_file: Path) -> None:
    doc = parse(pdf_file, parse_tables=False, parse_images=False)
    assert kinds(doc) == ["text", "text"]
    assert "r0c0" not in doc.text


def test_pdf_tables_only_and_images_only(pdf_file: Path) -> None:
    assert kinds(parse(pdf_file, parse_images=False)) == ["text", "table", "text"]
    assert kinds(parse(pdf_file, parse_tables=False)) == ["text", "image", "text"]


def test_pdf_multipage_numbers_and_order(tmp_path: Path) -> None:
    pdf = pymupdf.open()
    pdf.new_page().insert_text((72, 72), "page one")
    p2 = pdf.new_page()
    p2.insert_text((72, 72), "page two")
    draw_table(p2, 72, 120, rows=2)
    path = tmp_path / "m.pdf"
    pdf.save(path)
    doc = parse(path)
    assert [(b.type, b.page) for b in doc.blocks] == [("text", 1), ("text", 2), ("table", 2)]
    assert all(isinstance(b, TableBlock) for b in doc.tables)


def test_pdf_empty_page(tmp_path: Path) -> None:
    pdf = pymupdf.open()
    pdf.new_page()
    path = tmp_path / "e.pdf"
    pdf.save(path)
    assert parse(path).blocks == []


def test_pdf_corrupt(tmp_path: Path) -> None:
    p = tmp_path / "bad.pdf"
    p.write_bytes(b"not a pdf")
    with pytest.raises(Exception, match=r".+"):
        parse(p)


def test_pdf_columns_stay_together(tmp_path: Path) -> None:
    doc = pymupdf.open()
    page = doc.new_page()
    for y, label in [(100, "L1"), (300, "L2")]:
        page.insert_text((72, y), label)
    for y, label in [(101, "R1"), (301, "R2")]:
        page.insert_text((350, y), label)
    p = tmp_path / "cols.pdf"
    doc.save(p)
    assert [b.text for b in texts(parse(p))] == ["L1", "L2", "R1", "R2"]


def test_pdf_table_placed_within_its_column(tmp_path: Path) -> None:
    doc = pymupdf.open()
    page = doc.new_page()
    # Content-stream order: left column first, then right column above the table.
    page.insert_text((72, 100), "L1")
    page.insert_text((72, 700), "L2")
    page.insert_text((350, 100), "R1")
    draw_table(page, 350, 200, rows=2, cols=2)
    page.insert_text((350, 400), "R2")
    p = tmp_path / "t.pdf"
    doc.save(p)
    out = parse(p)
    assert [b.text if isinstance(b, TextBlock) else "T" for b in out.blocks] == [
        "L1",
        "L2",
        "R1",
        "T",
        "R2",
    ]


def test_pdf_table_detection_failure_warns_and_continues(
    pdf_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(self: pymupdf.Page, *a: object, **k: object) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr(pymupdf.Page, "find_tables", boom)
    with pytest.warns(UserWarning, match="Table detection failed") as rec:
        doc = parse(pdf_file, parse_tables=False)
    assert rec[0].filename == __file__
    assert "Intro paragraph" in doc.text


# ---- rich text: emphasis, links, lists, equations ---------------------------

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
M_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"


def _save(d: "docx.document.Document", tmp_path: Path, name: str = "r.docx") -> Path:
    p = tmp_path / name
    d.save(str(p))
    return p


def _add_hyperlink(para: object, rid_or_anchor: str, text: str, *, anchor: bool = False) -> None:
    from docx.oxml import parse_xml

    attr = f'w:anchor="{rid_or_anchor}"' if anchor else f'r:id="{rid_or_anchor}"'
    xml = (
        f'<w:hyperlink xmlns:w="{W_NS}" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
        f"{attr}><w:r><w:t>{text}</w:t></w:r></w:hyperlink>"
    )
    para._p.append(parse_xml(xml))  # type: ignore[attr-defined]


def test_docx_inline_styles(tmp_path: Path) -> None:
    d = docx.Document()
    para = d.add_paragraph("plain ")
    para.add_run("bold").bold = True
    para.add_run(" ")
    para.add_run("ital").italic = True
    para.add_run(" ")
    para.add_run("gone").font.strike = True
    para.add_run(" ")
    para.add_run("strong", style="Strong")  # style-inherited bold
    (block,) = texts(parse(_save(d, tmp_path)))
    assert block.text == "plain bold ital gone strong"
    assert block.markdown == "plain **bold** *ital* ~~gone~~ **strong**"
    assert block.to_markdown() == block.markdown


def test_docx_unstyled_paragraph_has_no_markdown(tmp_path: Path) -> None:
    d = docx.Document()
    d.add_paragraph("just text")
    (block,) = texts(parse(_save(d, tmp_path)))
    assert block.markdown is None


def test_docx_bold_not_added_to_headings(tmp_path: Path) -> None:
    d = docx.Document()
    h = d.add_heading(level=2)
    h.add_run("Head").bold = True
    h.add_run(" it").italic = True
    (block,) = texts(parse(_save(d, tmp_path)))
    assert block.to_markdown() == "## Head *it*"


def test_docx_markdown_chars_are_escaped(tmp_path: Path) -> None:
    d = docx.Document()
    para = d.add_paragraph("a_b * ")
    para.add_run("x").bold = True
    (block,) = texts(parse(_save(d, tmp_path)))
    assert block.text == "a_b * x"
    assert block.markdown == r"a\_b \* **x**"


def test_docx_hyperlinks(tmp_path: Path) -> None:
    from docx.opc.constants import RELATIONSHIP_TYPE as RT

    d = docx.Document()
    para = d.add_paragraph("see ")
    rid = d.part.relate_to("https://example.com/a", RT.HYPERLINK, is_external=True)
    _add_hyperlink(para, rid, "the site")
    para.add_run(" or ")
    _add_hyperlink(para, "sec1", "below", anchor=True)
    (block,) = texts(parse(_save(d, tmp_path)))
    assert block.text == "see the site or below"
    assert block.markdown == "see [the site](https://example.com/a) or [below](#sec1)"


def test_docx_internal_link_targets_heading_slug(tmp_path: Path) -> None:
    from docx.oxml import parse_xml

    d = docx.Document()
    para = d.add_paragraph("go to ")
    _add_hyperlink(para, "_Headings", "headings", anchor=True)
    _add_hyperlink(para, "plain", "other", anchor=True)
    for _ in range(2):  # duplicate heading text gets a -1 suffix, as renderers do
        d.add_heading("Heading Two: A/B", level=2)
    h = d.paragraphs[-1]
    h._p.insert(
        0,
        parse_xml(
            '<w:bookmarkStart xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
            ' w:id="0" w:name="_Headings"/>'
        ),
    )
    first, *_ = texts(parse(_save(d, tmp_path)))
    assert first.markdown == "go to [headings](#heading-two-ab-1)[other](#plain)"


def test_docx_hyperlink_with_unknown_relationship_keeps_text(tmp_path: Path) -> None:
    d = docx.Document()
    para = d.add_paragraph()
    _add_hyperlink(para, "rId999", "dangling")
    (block,) = texts(parse(_save(d, tmp_path)))
    assert (block.text, block.markdown) == ("dangling", None)


def test_docx_simple_field_hyperlink(tmp_path: Path) -> None:
    from docx.oxml import parse_xml

    d = docx.Document()
    para = d.add_paragraph()
    para._p.append(
        parse_xml(
            f'<w:fldSimple xmlns:w="{W_NS}" w:instr=\' HYPERLINK "http://f.example" \'>'
            "<w:r><w:t>field</w:t></w:r></w:fldSimple>"
        )
    )
    para._p.append(
        parse_xml(
            f'<w:fldSimple xmlns:w="{W_NS}" w:instr=" PAGE "><w:r><w:t>1</w:t></w:r></w:fldSimple>'
        )
    )
    (block,) = texts(parse(_save(d, tmp_path)))
    assert block.markdown == "[field](http://f.example)1"


def test_docx_bullet_and_numbered_lists(tmp_path: Path) -> None:
    d = docx.Document()
    d.add_paragraph("intro")
    d.add_paragraph("apple", style="List Bullet")
    d.add_paragraph("pear", style="List Bullet")
    d.add_paragraph("first", style="List Number")
    d.add_paragraph("second", style="List Number")
    d.add_paragraph("outro")
    doc = parse(_save(d, tmp_path))
    assert [(b.text, b.list_marker) for b in texts(doc)] == [
        ("intro", None),
        ("apple", "-"),
        ("pear", "-"),
        ("first", "1."),
        ("second", "2."),
        ("outro", None),
    ]
    assert doc.to_markdown() == "intro\n\n- apple\n- pear\n\n1. first\n2. second\n\noutro\n"


def _add_numbering(d: "docx.document.Document", abstract: str) -> None:
    from docx.oxml import parse_xml

    root = d.part.numbering_part.element
    root.insert(
        0,
        parse_xml(
            f'<w:abstractNum xmlns:w="{W_NS}" w:abstractNumId="90">{abstract}</w:abstractNum>'
        ),
    )
    root.append(
        parse_xml(f'<w:num xmlns:w="{W_NS}" w:numId="90"><w:abstractNumId w:val="90"/></w:num>')
    )
    root.append(
        parse_xml(
            f'<w:num xmlns:w="{W_NS}" w:numId="91"><w:abstractNumId w:val="90"/>'
            '<w:lvlOverride w:ilvl="0"><w:startOverride w:val="5"/></w:lvlOverride></w:num>'
        )
    )


def _numbered(d: "docx.document.Document", text: str, num_id: int, ilvl: int = 0) -> None:
    from docx.oxml import parse_xml

    para = d.add_paragraph(text)
    para._p.get_or_add_pPr().append(
        parse_xml(
            f'<w:numPr xmlns:w="{W_NS}"><w:ilvl w:val="{ilvl}"/>'
            f'<w:numId w:val="{num_id}"/></w:numPr>'
        )
    )


def test_docx_nested_lists_and_numbering_restart(tmp_path: Path) -> None:
    d = docx.Document()
    _add_numbering(
        d,
        '<w:lvl w:ilvl="0"><w:start w:val="3"/><w:numFmt w:val="decimal"/></w:lvl>'
        '<w:lvl w:ilvl="1"><w:start w:val="1"/><w:numFmt w:val="bullet"/></w:lvl>',
    )
    _numbered(d, "a", 90)
    _numbered(d, "a.1", 90, 1)
    _numbered(d, "a.2", 90, 1)
    _numbered(d, "b", 90)
    _numbered(d, "restarted", 91)
    _numbered(d, "not a list", 0)
    doc = parse(_save(d, tmp_path))
    assert [(b.text, b.list_marker, b.list_depth) for b in texts(doc)] == [
        ("a", "3.", 0),
        ("a.1", "-", 1),
        ("a.2", "-", 1),
        ("b", "4.", 0),
        ("restarted", "5.", 0),
        ("not a list", None, 0),
    ]
    assert doc.to_markdown().startswith("3. a\n    - a.1\n    - a.2\n4. b\n5. restarted\n\n")


def test_docx_list_levels_restart_after_parent(tmp_path: Path) -> None:
    d = docx.Document()
    _add_numbering(
        d,
        '<w:lvl w:ilvl="0"><w:numFmt w:val="decimal"/></w:lvl>'
        '<w:lvl w:ilvl="1"><w:numFmt w:val="decimal"/></w:lvl>',
    )
    for text, lvl in [("1", 0), ("1a", 1), ("1b", 1), ("2", 0), ("2a", 1)]:
        _numbered(d, text, 90, lvl)
    markers = [b.list_marker for b in texts(parse(_save(d, tmp_path)))]
    assert markers == ["1.", "1.", "2.", "2.", "1."]


def test_docx_list_with_unknown_numbering_is_plain(tmp_path: Path) -> None:
    d = docx.Document()
    _numbered(d, "orphan", 777)
    (block,) = texts(parse(_save(d, tmp_path)))
    assert block.list_marker is None


def test_docx_list_item_with_image_marks_only_first_part(tmp_path: Path) -> None:
    d = docx.Document()
    para = d.add_paragraph("before ", style="List Bullet")
    para.add_run().add_picture(io.BytesIO(PNG))
    para.add_run(" after")
    (block,) = parse(_save(d, tmp_path)).blocks
    assert isinstance(block, TextBlock)
    assert (block.text, block.list_marker, len(block.images)) == ("before \ufffc after", "-", 1)
    assert block.to_markdown() == "- before [image] after"


def test_docx_heading_in_list_style_stays_heading(tmp_path: Path) -> None:
    d = docx.Document()
    d.add_heading("Numbered heading", level=1)
    _numbered(d, "item", 0)
    (head, _) = texts(parse(_save(d, tmp_path)))
    assert (head.level, head.list_marker) == (1, None)


def test_docx_equations(tmp_path: Path) -> None:
    from docx.oxml import parse_xml

    d = docx.Document()
    para = d.add_paragraph("Energy ")
    para._p.append(
        parse_xml(
            f'<m:oMath xmlns:m="{M_NS}"><m:r><m:t>E=m</m:t></m:r>'
            "<m:sSup><m:e><m:r><m:t>c</m:t></m:r></m:e><m:sup><m:r><m:t>2</m:t></m:r></m:sup>"
            "</m:sSup></m:oMath>"
        )
    )
    display = d.add_paragraph()
    display._p.append(
        parse_xml(
            f'<m:oMathPara xmlns:m="{M_NS}"><m:oMath><m:f><m:num><m:r><m:t>a</m:t></m:r></m:num>'
            "<m:den><m:r><m:t>b</m:t></m:r></m:den></m:f></m:oMath></m:oMathPara>"
        )
    )
    inline, shown = texts(parse(_save(d, tmp_path)))
    assert inline.text == "Energy $E=m{c}^{2}$"
    assert inline.markdown is None
    assert shown.text == r"$$\frac{a}{b}$$"


def test_docx_equation_in_table_cell(tmp_path: Path) -> None:
    from docx.oxml import parse_xml

    d = docx.Document()
    t = d.add_table(rows=1, cols=1)
    cell_para = t.cell(0, 0).paragraphs[0]
    cell_para.add_run("area ")
    cell_para._p.append(parse_xml(f'<m:oMath xmlns:m="{M_NS}"><m:r><m:t>πr</m:t></m:r></m:oMath>'))
    (table,) = parse(_save(d, tmp_path)).tables
    assert table.rows == [[r"area $\pi r$"]]
    # with tables off the equation must not leak into text either
    assert texts(parse(_save(d, tmp_path), parse_tables=False)) == []


def test_docx_styles_kept_when_images_and_tables_off(tmp_path: Path) -> None:
    d = docx.Document()
    para = d.add_paragraph()
    para.add_run("x").bold = True
    p = _save(d, tmp_path)
    assert parse(p, parse_images=False, parse_tables=False).to_markdown() == "**x**\n"


# ---- PDF rich text ----------------------------------------------------------


def _pdf(tmp_path: Path, build: "Callable[[pymupdf.Page], None]") -> Path:
    doc = pymupdf.open()
    build(doc.new_page())
    p = tmp_path / "r.pdf"
    doc.save(p)  # saved so link annotations round-trip like a real file
    return p


def test_pdf_emphasis(tmp_path: Path) -> None:
    def build(page: pymupdf.Page) -> None:
        page.insert_text((72, 72), "plain", fontname="helv")
        page.insert_text((72, 90), "bold", fontname="hebo")
        page.insert_text((72, 108), "ital", fontname="heit")

    doc = parse(_pdf(tmp_path, build))
    assert doc.text == "plain\n\nbold\n\nital"  # one block per insert_text call
    assert doc.to_markdown() == "plain\n\n**bold**\n\n*ital*\n"


def test_pdf_strikeout(tmp_path: Path) -> None:
    def build(page: pymupdf.Page) -> None:
        page.insert_text((72, 72), "keep gone", fontname="helv")
        word = next(w for w in page.get_text("words") if w[4] == "gone")
        y = (word[1] + word[3]) / 2
        page.draw_line((word[0], y), (word[2], y))

    (block,) = texts(parse(_pdf(tmp_path, build)))
    assert block.markdown == "keep ~~gone~~"


def test_pdf_links(tmp_path: Path) -> None:
    def build(page: pymupdf.Page) -> None:
        page.insert_text((72, 72), "go to site now", fontname="helv")
        site = next(w for w in page.get_text("words") if w[4] == "site")
        page.insert_link(
            {"kind": pymupdf.LINK_URI, "from": pymupdf.Rect(site[:4]), "uri": "http://x.example"}
        )
        # non-URI links are ignored
        page.insert_link({"kind": pymupdf.LINK_GOTO, "from": pymupdf.Rect(0, 0, 5, 5), "page": 0})

    (block,) = texts(parse(_pdf(tmp_path, build)))
    assert block.text == "go to site now"
    assert block.markdown == "go to [site](http://x.example) now"


def test_pdf_lists(tmp_path: Path) -> None:
    def build(page: pymupdf.Page) -> None:
        lines = [
            (72, "Shopping:"),
            (72, "- milk"),
            (72, "and eggs"),
            (100, "- nested"),
            (72, "- bread"),
            (72, "3. numbered"),
            (72, "4) paren"),
        ]
        for i, (x, text) in enumerate(lines):
            page.insert_text((x, 72 + 14 * i), text, fontname="helv")

    doc = parse(_pdf(tmp_path, build))
    assert [(b.text, b.list_marker, b.list_depth) for b in texts(doc)] == [
        ("Shopping:", None, 0),
        ("milk\nand eggs", "-", 0),
        ("nested", "-", 1),
        ("bread", "-", 0),
        ("numbered", "3.", 0),
        ("paren", "4.", 0),
    ]
    assert doc.to_markdown().splitlines()[2:5] == ["- milk", "  and eggs", "    - nested"]


def _raw_block(*lines: tuple[float, str]) -> dict[str, object]:
    """A minimal PyMuPDF rawdict text block: (x0, text) per line."""
    return {
        "lines": [
            {
                "bbox": (x0, 0, x0 + 10, 10),
                "spans": [
                    {
                        "font": "Test",
                        "flags": 0,
                        "chars": [{"c": c, "bbox": (0, 0, 1, 1)} for c in t],
                    }
                ],
            }
            for x0, t in lines
        ]
    }


def test_pdf_bullet_glyphs_and_private_use_markers() -> None:
    from text_detect_parse.parser import _pdf_text_blocks

    block = _raw_block(
        (72, "\u2022 dot"), (72, "\uf0b7 symbol"), (72, "\u2013 dash"), (72, "-nope")
    )
    items = [b for _, b in _pdf_text_blocks(block, [], page_no=1)]  # type: ignore[arg-type]
    assert [(b.text, b.list_marker) for b in items] == [
        ("dot", "-"),
        ("symbol", "-"),
        ("dash\n-nope", "-"),
    ]


def test_pdf_blank_lines_and_empty_blocks_are_dropped() -> None:
    from text_detect_parse.parser import _pdf_text_blocks

    assert _pdf_text_blocks(_raw_block((0, "   ")), [], 1) == []  # type: ignore[arg-type]
    assert _pdf_text_blocks(_raw_block((0, "\u2022 ")), [], 1)[0][1].list_marker is None  # type: ignore[arg-type]


def test_pdf_plain_text_unaffected(pdf_file: Path) -> None:
    blocks = texts(parse(pdf_file))
    assert all(b.markdown is None and b.list_marker is None for b in blocks)


def test_docx_undefined_list_level_inherits_kind_from_parent(tmp_path: Path) -> None:
    d = docx.Document()  # the default "List Bullet" numbering only defines level 0
    for level in (0, 1, 2):
        para = d.add_paragraph("x", style="List Bullet")
        para._p.get_or_add_pPr().get_or_add_numPr().get_or_add_ilvl().val = level
    items = [(b.list_marker, b.list_depth) for b in texts(parse(_save(d, tmp_path)))]
    assert items == [("-", 0), ("-", 1), ("-", 2)]


# ---- PDF outline: headings and internal links ------------------------------


def _outline_pdf(tmp_path: Path, link_y: float = 0.0, with_toc: bool = True) -> Path:
    doc = pymupdf.open()
    doc.new_page()
    doc.new_page()
    p1, p2 = doc[0], doc[1]
    p1.insert_text((72, 72), "see the Details section", fontname="helv")
    word = next(w for w in p1.get_text("words") if w[4] == "Details")
    p1.insert_text((72, 120), "1. Intro", fontname="hebo", fontsize=16)
    p2.insert_text((72, 100), "Details", fontname="hebo", fontsize=16)
    p2.insert_text((72, 140), "body text", fontname="helv")
    p1.insert_link(
        {
            "kind": pymupdf.LINK_GOTO,
            "from": pymupdf.Rect(word[:4]),
            "page": 1,
            "to": pymupdf.Point(72, 86 + link_y),
        }
    )
    if with_toc:
        doc.set_toc([[1, "1. Intro", 1, 108], [2, "Details", 2, 86]])
    p = tmp_path / "outline.pdf"
    doc.save(p)
    return p


def test_pdf_outline_entries_become_headings(tmp_path: Path) -> None:
    blocks = texts(parse(_outline_pdf(tmp_path)))
    assert [(b.level, b.text, b.list_marker) for b in blocks[1:]] == [
        (1, "1. Intro", None),
        (2, "Details", None),
        (0, "body text", None),
    ]
    assert blocks[2].markdown is None  # bold is dropped in headings


def test_pdf_internal_link_targets_heading_slug(tmp_path: Path) -> None:
    doc = parse(_outline_pdf(tmp_path))
    assert texts(doc)[0].markdown == "see the [Details](#details) section"
    assert "[Details](#details)" in doc.to_markdown()


def test_pdf_internal_link_without_heading_keeps_text(tmp_path: Path) -> None:
    far = parse(_outline_pdf(tmp_path, link_y=200))  # destination matches no outline entry
    assert texts(far)[0].markdown is None
    none = parse(_outline_pdf(tmp_path, with_toc=False))  # no outline at all
    assert texts(none)[0].markdown is None
    assert all(b.level == 0 for b in texts(none))


# ---- PDF lists as Word lays them out ---------------------------------------


def test_pdf_marker_alone_on_its_line_joins_the_next_line() -> None:
    from text_detect_parse.parser import _pdf_text_blocks

    items = [b for _, b in _pdf_text_blocks(_raw_block((90, "- "), (108, "Top level ")), [], 1)]  # type: ignore[arg-type]
    assert [(b.list_marker, b.text) for b in items] == [("-", "Top level")]


def test_pdf_courier_o_is_a_bullet_but_other_o_is_text() -> None:
    from text_detect_parse.parser import _pdf_text_blocks

    def block(font: str, first: str) -> dict[str, object]:
        raw = _raw_block((126, first), (126, "x"))
        line = raw["lines"][0]  # type: ignore[index]
        line["spans"] = [  # type: ignore[index]
            {"font": font, "flags": 0, "chars": [{"c": "o", "bbox": (0, 0, 1, 1)}]},
            {"font": "Aptos", "flags": 0, "chars": [{"c": c, "bbox": (0, 0, 1, 1)} for c in " hi"]},
        ]
        return raw

    (_, bullet), *_ = _pdf_text_blocks(block("CourierNewPSMT", "o hi"), [], 1)  # type: ignore[arg-type]
    assert (bullet.list_marker, bullet.text) == ("-", "hi\nx")
    (_, plain), *_ = _pdf_text_blocks(block("Aptos", "o hi"), [], 1)  # type: ignore[arg-type]
    assert plain.list_marker is None


def test_pdf_letter_and_roman_markers_renumber_by_level(tmp_path: Path) -> None:
    def build(page: pymupdf.Page) -> None:
        rows = [
            (72, "1. first"),
            (72, "2. second"),
            (100, "a. sub one"),
            (100, "b. sub two"),
            (128, "i. deep"),
            (100, "c. sub three"),
            (72, "3. third"),
        ]
        for i, (x, t) in enumerate(rows):
            page.insert_text((x, 72 + 18 * i), t, fontname="helv")
        page.insert_text((72, 300), "mix. is a word", fontname="helv")

    blocks = texts(parse(_pdf(tmp_path, build)))
    assert [(b.list_depth, b.list_marker) for b in blocks[:7]] == [
        (0, "1."),
        (0, "2."),
        (1, "1."),
        (1, "2."),
        (2, "1."),
        (1, "3."),
        (0, "3."),
    ]
    assert blocks[7].list_marker is None  # "mix." is a word, not a roman numeral


# ---- PDF image placement ----------------------------------------------------


def test_pdf_inline_image_stays_in_its_line_of_text(tmp_path: Path) -> None:
    def build(page: pymupdf.Page) -> None:
        page.insert_text((72, 100), "before ", fontname="helv")
        page.insert_text((140, 100), " after", fontname="helv")
        page.insert_image(pymupdf.Rect(110, 88, 130, 104), stream=PNG)

    doc = parse(_pdf(tmp_path, build))
    (block,) = doc.blocks
    assert isinstance(block, TextBlock)
    assert block.text.replace(" ", "") == f"before{IMAGE_MARK}after"
    assert len(block.images) == 1
    assert "\n" not in block.text
    assert parse(_pdf(tmp_path, build), parse_images=False).blocks[0].images == []  # type: ignore[union-attr]


def test_pdf_standalone_image_goes_between_surrounding_paragraphs(tmp_path: Path) -> None:
    def build(page: pymupdf.Page) -> None:
        page.insert_text((72, 100), "above", fontname="helv")
        page.insert_text((72, 300), "below", fontname="helv")
        page.insert_image(pymupdf.Rect(72, 150, 172, 250), stream=PNG)

    kinds = [type(b).__name__ for b in parse(_pdf(tmp_path, build)).blocks]
    assert kinds == ["TextBlock", "ImageBlock", "TextBlock"]
    assert not any(
        isinstance(b, ImageBlock) for b in parse(_pdf(tmp_path, build), parse_images=False).blocks
    )
