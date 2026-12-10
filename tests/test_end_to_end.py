"""End-to-end: real Word/PDF documents in tests/data parse to their checked-in markdown.

Each `<name>.<ext>` is paired with `<name>.<ext>.md`, the `openai` rendering (images inlined as
data URLs). To accept an intentional change, run
`UPDATE_GOLDEN=1 uv run pytest tests/test_end_to_end.py` and review the diff of the `.md` files.
"""

import os
from pathlib import Path

import pytest

from text_detect_parse import main, parse, to_openai_string

DATA = Path(__file__).parent / "data"
DOCS = sorted(p for p in DATA.glob("test_parsing_doc.*") if p.suffix in {".docx", ".pdf"})


def _check(actual: str, golden: Path) -> None:
    if os.environ.get("UPDATE_GOLDEN"):
        golden.write_text(actual, encoding="utf-8")
    assert actual == golden.read_text(encoding="utf-8")


@pytest.mark.parametrize("doc", DOCS, ids=lambda p: p.suffix)
def test_library_output_matches_golden(doc: Path) -> None:
    _check(to_openai_string(parse(doc)), doc.with_name(doc.name + ".md"))


@pytest.mark.parametrize("doc", DOCS, ids=lambda p: p.suffix)
def test_cli_output_matches_golden(doc: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main([str(doc), "-f", "openai"]) == 0
    out = capsys.readouterr().out
    assert out.rstrip("\n") == doc.with_name(doc.name + ".md").read_text(encoding="utf-8").rstrip(
        "\n"
    )


def test_docx_and_pdf_agree_on_structure() -> None:
    """The two files hold the same content; headings, lists and links should line up."""
    docx_md, pdf_md = (
        to_openai_string(
            parse(DATA / f"test_parsing_doc.{ext}"),
        )
        for ext in ("docx", "pdf")
    )
    for needle in (
        "**bold**",
        "~~strikethrough~~",
        "[link](https://example.com/)",
        "- Top level\n    - Sub-level 1",
        "1. This the first item in a numbered list\n2. This is the second item\n    1. The is",
        "This is an inline image ![image](data:image/png;base64,",
    ):
        assert needle in docx_md
        assert needle in pdf_md
