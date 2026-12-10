# AGENTS.md

Guide for developers and coding agents working on `text-detect-parse`.

## What this project is

A document parser for LLM pipelines. It reads `.docx`, `.pdf` and `.txt` files into an ordered list of
text, table and image blocks, with a library API and a CLI. Tables and images can each be switched
off; `False` means that content is skipped entirely (including table text, which must not leak into
text blocks). A parsed `Document` can be rendered to markdown, JSON, plain text, or a single string
for an OpenAI-compatible endpoint (images inlined as base64 data URLs).

## Tooling: use `uv` for everything

Python and the build are managed by `uv`. Do not use `pip`, `python -m venv`, or bare `python`/`pytest`.

```bash
uv sync                       # create .venv and install deps (Python pinned in .python-version, >=3.12)
uv run pytest                 # tests + coverage (fails under 90%)
uv run ruff check .           # lint   (add --fix to autofix)
uv run ruff format .          # format (CI runs `ruff format --check .`)
uv run mypy                   # strict type check of src/
uv run text-detect-parse FILE # run the CLI
uv add <pkg>                  # runtime dependency
uv add --dev <pkg>            # dev dependency (note: --dev applies to ALL packages in the command)
uv build                      # sdist + wheel into dist/ (backend: hatchling + hatch-vcs)
```

Before finishing any change, run the full gate that CI runs:

```bash
uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest
```

Commit `uv.lock`. CI uses `uv sync --locked` and fails if the lockfile is stale.

## Layout

```
src/text_detect_parse/
  __init__.py   public API re-exports (parse, Document, blocks, to_openai_string, main)
  models.py     TextBlock, TableBlock, ImageBlock, Document; markdown/dict rendering; save_images
  richtext.py   Span (styled run) + merge/strip/to_plain/to_markdown; markdown escaping
  omml.py       Office Math (OMML) -> LaTeX
  parser.py     parse() + one private parser per format (_parse_txt/_docx/_pdf), dispatch via _PARSERS
  openai.py     to_openai_string(): markdown with images inlined as data URLs
  cli.py        argparse CLI; main(argv) -> int
tests/
  conftest.py   fixtures that build tiny docx/pdf/txt files in code (no binary fixtures, except `data/`)
  test_*.py     one file per module (test_end_to_end.py: tests/data docs vs golden markdown)
.github/workflows/
  ci.yml        lint+format+types, tests (py3.12/3.13), build; also callable via workflow_call
  release.yml   on tag v*: CI -> build -> PyPI (trusted publishing) -> GitHub Release
```

Console script: `text-detect-parse = text_detect_parse.cli:main` (returns an int exit code).

## Design notes and gotchas

- **Block model.** `Block = TextBlock | TableBlock | ImageBlock`; each has a `type` literal, optional
  `page`, `to_markdown()` and `to_dict()`. Order of `Document.blocks` is reading order.
- **Adding a format:** write `_parse_xxx(path, parse_images, parse_tables) -> list[Block]` in
  `parser.py`, register the extension in `_PARSERS` and `SUPPORTED_EXTENSIONS`, add a fixture in
  `conftest.py` and tests for both flags.
- **Imports of docx/pymupdf are lazy** (inside the `_parse_*` functions) so importing the package
  stays cheap. Type-only imports live under `TYPE_CHECKING`.
- **PDF tables:** `page.find_tables()` runs even when `parse_tables=False`, because the table
  regions are needed to exclude their text. Text blocks overlapping a table bbox by >50% are dropped.
  Text/image blocks keep PyMuPDF's native (content-stream) order so columns stay together; tables are
  inserted before the first block starting at or below them. Detection works best on ruled tables; there is no OCR.
- **DOCX:** body children are walked in order, so tables and images land in the right position.
  Heading levels come from style names (`Heading N`, `Title` -> 1; capped at 6), following `base_style`. Merged cells are
  de-duplicated by underlying `_tc` (horizontal: kept once; vertical: text in the first row, `""`
  below). Body-level `w:sdt` content is unwrapped; nested table text is flattened into the cell. Images inside table cells are not extracted.
- **Rich text.** Parsers build `Span`s (`richtext.py`); `TextBlock.text` is the plain rendering and
  `TextBlock.markdown` the styled one (`None` when identical). Lists are `list_marker`/`list_depth` on
  ordinary `TextBlock`s; `join_blocks()` (models.py) keeps consecutive items in one list and is used by
  `Document.to_markdown`, `Document.text` and `to_openai_string`.
- **DOCX rich text:** formatting comes from python-docx `Run.font` falling back to the character style;
  bold is dropped in headings. Hyperlinks resolve `r:id` via `part.rels` (external only) or `w:anchor`;
  `fldSimple HYPERLINK` is handled, complex fields (`w:fldChar`) are not. Lists are resolved from `numPr`
  on the paragraph or its style chain against `numbering.xml`, with per-`numId` counters (a new item
  resets deeper levels; `startOverride` honoured). Numbering is walked with `iterchildren`, not XPath
  (python-docx elements do not accept `namespaces=`). `wp:inline` pictures stay inside their `TextBlock` (marked by `IMAGE_MARK`
  in `text`/`markdown`, objects in `TextBlock.images`; a paragraph of only pictures becomes `ImageBlock`s);
  floating `wp:anchor` / VML pictures still split the paragraph into their own `ImageBlock`. Equations (`m:oMath`/`m:oMathPara`) become
  `$latex$` inside `text`, including in table cells; table cells are otherwise plain text.
- **PDF rich text:** uses `get_text("rawdict")` with `TEXT_COLLECT_STYLES` (needed for strikeout:
  `span["char_flags"] & 1`) so links can be matched per character against `page.get_links()` (URI and internal GOTO links).
  Bullet/number list items are detected from line text and split into their own blocks
  (also a marker alone on its line, Word's Courier "o" sub-bullet, and `a.`/`iv.` markers, which are
  renumbered `1.` `2.` per level like DOCX); nesting depth is
  the rank of the left edge within a run of consecutive list blocks. No equation support.
  Headings come only from the PDF outline (`get_toc`): a text block whose text equals an entry's title
  (marker included) on that page becomes a heading of that level (bold dropped); no outline, no headings.
  A GOTO link within 20pt of an outline entry's destination becomes `#slug` of that heading (same slugs
  as DOCX, resolved after all pages are parsed so forward links work); otherwise it is dropped to plain
  text. Pictures sharing a line of text become inline (`IMAGE_MARK`, joining the two halves PyMuPDF splits
  the line into); other pictures are placed by position like tables (`_insert_by_position`), not at the end
  of the page. Named destinations (`LINK_NAMED`) and links to other files are not handled.
- **TXT:** paragraphs split on blank lines; UTF-8 (BOM tolerated) with latin-1 fallback.
- **OpenAI string:** images in formats other than png/jpeg/gif/webp are re-encoded to PNG via
  pymupdf, or skipped with a `UserWarning`. The result is plain text to the model, not a vision
  input. It is token-heavy; use `parse_images=False` for text-only models.
- **CLI errors:** missing/unsupported/corrupt input prints `error: ...` to stderr and returns 1.
  `--image-dir` is ignored when images are disabled.

## Conventions

- Python >=3.12; use modern syntax (`X | Y`, `list[str]`, `from __future__ import annotations`).
- Ruff: line length 100; rules `E, F, I, UP, B, SIM, C4, RUF`. Mypy is `strict` on `src/` (tests are
  not type-checked, but keep them annotated). `pymupdf`/`docx` are untyped, so the `parser` and
  `openai` modules relax `disallow_untyped_calls` in `pyproject.toml`.
- Match the surrounding style: short docstrings, comments only for non-obvious "why".
- Tests build their own documents in code; do not commit binary fixtures. The one exception is
  `tests/data/test_parsing_doc.{docx,pdf}` (hand-made in Word) with their golden `.md` files, used by
  `test_end_to_end.py`; regenerate goldens with `UPDATE_GOLDEN=1` and review the diff. Every new behavior needs a
  test, including both values of `parse_images`/`parse_tables` where relevant. Keep coverage >= 90%
  (currently ~99%).
- Warnings: pass `stacklevel` to `warnings.warn`; give `zip` an explicit `strict=`.

## CI and releases

- CI runs on pushes to `main` and PRs. For it to *block* merges, the checks `Lint, format & types`,
  `Tests (py3.12)`, `Tests (py3.13)` and `Build` must be marked required in branch protection.
- Versioning is dynamic (`hatchling` + `hatch-vcs`): the version comes from git tags, e.g. `0.1.1.dev3+gabc1234`
  between tags. CI checkouts need `fetch-depth: 0`. `text_detect_parse.__version__` reads installed metadata.
- Release: `git tag vX.Y.Z && git push origin vX.Y.Z`.
  The workflow builds, verifies the wheel version matches the tag, smoke-tests the wheel, publishes to PyPI
  via trusted publishing (environment `pypi`, no tokens), then creates a GitHub Release.
- One-time PyPI setup (trusted publisher: workflow `release.yml`, environment `pypi`) is described
  in `README.md`.

## Git

Work on a branch off `main`; do not commit directly to `main`. Do not commit `dist/`, `.venv/`, or
generated files (they are gitignored).

## When doing any kind of code review or any public posting

Before performing any code review, read
`.claude/REVIEW.md` and follow it. This applies to every review, including ones run through
the `/code-review` skill or a background agent.
