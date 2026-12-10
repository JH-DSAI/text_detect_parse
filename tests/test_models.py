from pathlib import Path

from text_detect_parse import Document, ImageBlock, TableBlock, TextBlock


def test_text_block_markdown() -> None:
    assert TextBlock("hi").to_markdown() == "hi"
    assert TextBlock("Head", level=2).to_markdown() == "## Head"


def test_text_block_to_dict() -> None:
    assert TextBlock("hi", page=3).to_dict() == {
        "type": "text",
        "text": "hi",
        "level": 0,
        "page": 3,
        "markdown": None,
        "list_marker": None,
        "list_depth": 0,
        "images": [],
    }


def test_inline_images_render_in_place() -> None:
    img = ImageBlock(b"x", path=Path("a b.png"))
    block = TextBlock("see \ufffc here", images=[img])
    assert block.to_markdown() == "see ![image](a%20b.png) here"
    assert block.to_markdown(image_markdown=lambda i: "<IMG>") == "see <IMG> here"
    assert block.to_text() == "see  here"
    doc = Document(Path("d.docx"), [block, ImageBlock(b"y")])
    assert doc.images == [img, doc.blocks[1]]
    assert block.to_dict(include_data=True)["images"][0]["data_base64"] == "eA=="


def test_table_markdown() -> None:
    md = TableBlock([["a", "b"], ["1", "2"]]).to_markdown()
    assert md == "| a | b |\n| --- | --- |\n| 1 | 2 |"


def test_table_markdown_pads_ragged_rows() -> None:
    md = TableBlock([["a", "b", "c"], ["1"]]).to_markdown()
    assert md.splitlines()[-1] == "| 1 |  |  |"


def test_table_markdown_escapes_pipes_and_newlines() -> None:
    md = TableBlock([["a|b", "x\ny"], ["1", "2"]]).to_markdown()
    assert md.splitlines()[0] == "| a\\|b | x y |"


def test_table_markdown_escapes_backslashes_before_pipes() -> None:
    md = TableBlock([["a\\|b", "c\\d"], ["1", "2"]]).to_markdown()
    assert md.splitlines()[0] == "| a\\\\\\|b | c\\\\d |"


def test_empty_table_markdown() -> None:
    assert TableBlock([]).to_markdown() == ""
    assert TableBlock([[]]).to_markdown() == ""


def test_table_to_dict() -> None:
    assert TableBlock([["a"]], page=1).to_dict() == {"type": "table", "rows": [["a"]], "page": 1}


def test_image_markdown_and_dict(png_bytes: bytes) -> None:
    img = ImageBlock(png_bytes)
    assert img.to_markdown() == "[image]"
    assert ImageBlock(png_bytes, page=3).to_markdown() == "[image: page 3]"
    d = img.to_dict()
    assert d["size_bytes"] == len(png_bytes) and "data_base64" not in d
    assert img.to_dict(include_data=True)["data_base64"]
    img.path = Path("x/y.png")
    assert img.to_markdown() == "![image](x/y.png)"
    assert img.to_dict()["path"] == "x/y.png"
    img.path = Path("my dir/a (1).png")
    assert img.to_markdown() == "![image](my%20dir/a%20%281%29.png)"


def test_heading_newline_collapsed() -> None:
    assert TextBlock("a\nb  c", level=2).to_markdown() == "## a b c"
    assert TextBlock("a\nb").to_markdown() == "a\nb"


def test_document_accessors(png_bytes: bytes) -> None:
    doc = Document(
        Path("d.txt"),
        [TextBlock("a"), TableBlock([["x"]]), ImageBlock(png_bytes), TextBlock("b")],
    )
    assert doc.text == "a\n\nb"
    assert len(doc.tables) == 1 and len(doc.images) == 1
    assert doc.to_dict()["source"] == "d.txt"
    assert [b["type"] for b in doc.to_dict()["blocks"]] == ["text", "table", "image", "text"]


def test_document_markdown_skips_empty_blocks() -> None:
    doc = Document(Path("d"), [TextBlock("a"), TableBlock([]), TextBlock("b")])
    assert doc.to_markdown() == "a\n\nb\n"


def test_save_images(tmp_path: Path, png_bytes: bytes) -> None:
    doc = Document(Path("report.pdf"), [ImageBlock(png_bytes), ImageBlock(png_bytes, ext="jpg")])
    doc.save_images(tmp_path / "out" / "imgs")
    names = sorted(p.name for p in (tmp_path / "out" / "imgs").iterdir())
    assert names == ["report_image_001.png", "report_image_002.jpg"]
    assert doc.images[0].path is not None and doc.images[0].path.read_bytes() == png_bytes


def test_text_block_markdown_field_preferred() -> None:
    b = TextBlock("bold", markdown="**bold**")
    assert b.to_markdown() == "**bold**"
    assert b.text == "bold"
    assert TextBlock("Head", level=1, markdown="**Head**").to_markdown() == "# **Head**"


def test_list_item_rendering() -> None:
    top = TextBlock("one\ntwo", list_marker="-", markdown="**one**\ntwo")
    nested = TextBlock("sub", list_marker="3.", list_depth=1)
    assert top.to_markdown() == "- **one**\n  two"
    assert top.to_text() == "- one\n  two"
    assert nested.to_markdown() == "    3. sub"
    assert TextBlock("h", level=1, list_marker="-").to_markdown() == "# h"  # headings win


def test_consecutive_list_items_form_one_list() -> None:
    doc = Document(
        Path("d"),
        [
            TextBlock("intro"),
            TextBlock("a", list_marker="-"),
            TextBlock("b", list_marker="-"),
            TextBlock("outro"),
        ],
    )
    assert doc.to_markdown() == "intro\n\n- a\n- b\n\noutro\n"
    assert doc.text == "intro\n\n- a\n- b\n\noutro"


def test_table_cell_keeps_latex_backslashes_but_escapes_pipes() -> None:
    md = TableBlock([[r"area $\pi r^2$ | a\b", r"$|x|$"]]).to_markdown()
    assert md.splitlines()[0] == r"| area $\pi r^2$ \| a\\b | $\|x\|$ |"
