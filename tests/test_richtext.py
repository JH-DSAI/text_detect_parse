from text_detect_parse.richtext import Span, merge, strip, to_markdown, to_plain


def test_merge_joins_same_style_and_drops_empty() -> None:
    out = merge([Span("a"), Span(""), Span("b"), Span("c", bold=True), Span("d", bold=True)])
    assert out == [Span("ab"), Span("cd", bold=True)]


def test_merge_keeps_math_separate() -> None:
    out = merge([Span("x", math="inline"), Span("y", math="inline")])
    assert len(out) == 2


def test_strip_whole_sequence() -> None:
    out = strip([Span("  "), Span(" a ", bold=True), Span(" b "), Span("  ")])
    assert to_plain(out) == "a  b"
    assert strip([Span("   ")]) == []
    assert to_plain(strip([Span("x", math="inline"), Span(" ")])) == "$x$"


def test_emphasis_markers_hug_text() -> None:
    assert to_markdown([Span(" bold ", bold=True)]) == " **bold** "
    assert to_markdown([Span("i", italic=True)]) == "*i*"
    assert to_markdown([Span("bi", bold=True, italic=True)]) == "***bi***"
    assert to_markdown([Span("gone", strike=True)]) == "~~gone~~"


def test_styles_apply_per_line() -> None:
    assert to_markdown([Span("a\nb", bold=True)]) == "**a**\n**b**"
    assert to_markdown([Span("a\n\nb", bold=True)]) == "**a**\n\n**b**"


def test_whitespace_only_span_is_not_wrapped() -> None:
    assert to_markdown([Span("  ", bold=True, link="http://x")]) == "  "


def test_link_and_escaping() -> None:
    link = Span("a*b [x]", link="http://e.com/a b(1)")
    assert to_markdown([link]) == r"[a\*b \[x\]](http://e.com/a%20b%281%29)"
    assert to_markdown([Span("snake_case $5")]) == r"snake\_case \$5"


def test_html_like_text_is_escaped_not_rendered() -> None:
    spans = [Span('<a href="x">not a link</a>'), Span(" b", bold=True)]
    assert to_markdown(spans) == r'\<a href="x">not a link\</a> **b**'
    assert to_plain(spans) == '<a href="x">not a link</a> b'


def test_math_rendering() -> None:
    spans = [Span("see "), Span("x^2", math="inline"), Span(" and "), Span("y", math="display")]
    assert to_plain(spans) == "see $x^2$ and $$y$$"
    assert to_markdown(spans) == "see $x^2$ and $$y$$"
