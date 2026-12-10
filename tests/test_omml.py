import pytest
from lxml import etree

from text_detect_parse.omml import omml_to_latex

NS = 'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"'


def latex(inner: str) -> str:
    return omml_to_latex(etree.fromstring(f"<m:oMath {NS}>{inner}</m:oMath>"))


def r(text: str, pr: str = "") -> str:
    return f"<m:r>{pr}<m:t>{text}</m:t></m:r>"


@pytest.mark.parametrize(
    ("xml", "expected"),
    [
        (r("x+1"), "x+1"),
        (r("α≤β"), r"\alpha \leq \beta"),
        (r("50%_a"), r"50\%\_a"),
        (f"<m:f><m:num>{r('a')}</m:num><m:den>{r('b')}</m:den></m:f>", r"\frac{a}{b}"),
        (
            f'<m:f><m:fPr><m:type m:val="lin"/></m:fPr><m:num>{r("a")}</m:num>'
            f"<m:den>{r('b')}</m:den></m:f>",
            "a/b",
        ),
        (
            f'<m:f><m:fPr><m:type m:val="noBar"/></m:fPr><m:num>{r("n")}</m:num>'
            f"<m:den>{r('k')}</m:den></m:f>",
            r"\binom{n}{k}",
        ),
        (f"<m:sSup><m:e>{r('x')}</m:e><m:sup>{r('2')}</m:sup></m:sSup>", "{x}^{2}"),
        (f"<m:sSub><m:e>{r('x')}</m:e><m:sub>{r('i')}</m:sub></m:sSub>", "{x}_{i}"),
        (
            f"<m:sSubSup><m:e>{r('x')}</m:e><m:sub>{r('i')}</m:sub><m:sup>{r('2')}</m:sup>"
            "</m:sSubSup>",
            "{x}_{i}^{2}",
        ),
        (
            f"<m:sPre><m:sub>{r('1')}</m:sub><m:sup>{r('2')}</m:sup><m:e>{r('X')}</m:e></m:sPre>",
            "{}_{1}^{2}{X}",
        ),
        (f"<m:rad><m:radPr><m:degHide/></m:radPr><m:deg/><m:e>{r('x')}</m:e></m:rad>", r"\sqrt{x}"),
        (f"<m:rad><m:deg>{r('3')}</m:deg><m:e>{r('x')}</m:e></m:rad>", r"\sqrt[3]{x}"),
        (f"<m:rad><m:deg/><m:e>{r('x')}</m:e></m:rad>", r"\sqrt{x}"),
        (
            f'<m:nary><m:naryPr><m:chr m:val="∑"/></m:naryPr><m:sub>{r("i=1")}</m:sub>'
            f"<m:sup>{r('n')}</m:sup><m:e>{r('i')}</m:e></m:nary>",
            r"\sum_{i=1}^{n} i",
        ),
        (
            f'<m:nary><m:naryPr><m:supHide m:val="1"/></m:naryPr><m:sub>{r("0")}</m:sub>'
            f"<m:sup>{r('1')}</m:sup><m:e>{r('f')}</m:e></m:nary>",
            r"\int_{0} f",
        ),
        (
            f"<m:nary><m:naryPr><m:subHide/></m:naryPr><m:sub/><m:sup/><m:e>{r('f')}</m:e></m:nary>",
            r"\int f",
        ),
        (f"<m:d><m:e>{r('a')}</m:e><m:e>{r('b')}</m:e></m:d>", r"\left( a \mid b \right)"),
        (
            f'<m:d><m:dPr><m:begChr m:val="{{"/><m:endChr m:val=""/><m:sepChr m:val=","/></m:dPr>'
            f"<m:e>{r('a')}</m:e><m:e>{r('b')}</m:e></m:d>",
            r"\left\{ a , b \right.",
        ),
        (f"<m:func><m:fName>{r('sin')}</m:fName><m:e>{r('x')}</m:e></m:func>", r"\sin x"),
        (
            f"<m:func><m:fName>{r('foo')}</m:fName><m:e>{r('x')}</m:e></m:func>",
            r"\operatorname{foo} x",
        ),
        (f"<m:acc><m:e>{r('x')}</m:e></m:acc>", r"\hat{x}"),
        (
            f'<m:acc><m:accPr><m:chr m:val="̃"/></m:accPr><m:e>{r("x")}</m:e></m:acc>',
            r"\tilde{x}",
        ),
        (f"<m:bar><m:e>{r('x')}</m:e></m:bar>", r"\overline{x}"),
        (
            f'<m:bar><m:barPr><m:pos m:val="bot"/></m:barPr><m:e>{r("x")}</m:e></m:bar>',
            r"\underline{x}",
        ),
        (
            f"<m:limLow><m:e>{r('lim')}</m:e><m:lim>{r('n')}</m:lim></m:limLow>",
            r"\underset{n}{lim}",
        ),
        (f"<m:limUpp><m:e>{r('a')}</m:e><m:lim>{r('b')}</m:lim></m:limUpp>", r"\overset{b}{a}"),
        (f"<m:borderBox><m:e>{r('x')}</m:e></m:borderBox>", r"\boxed{x}"),
        (
            f"<m:m><m:mr><m:e>{r('1')}</m:e><m:e>{r('2')}</m:e></m:mr>"
            f"<m:mr><m:e>{r('3')}</m:e><m:e>{r('4')}</m:e></m:mr></m:m>",
            r"\begin{matrix} 1 & 2 \\ 3 & 4 \end{matrix}",
        ),
        (
            f"<m:eqArr><m:e>{r('a&amp;=b')}</m:e><m:e>{r('c')}</m:e></m:eqArr>",
            r"\begin{aligned} a&=b \\ c \end{aligned}",
        ),
        (r("f", "<m:rPr><m:nor/></m:rPr>"), r"\text{f}"),
        (r("d", '<m:rPr><m:sty m:val="p"/></m:rPr>'), r"\mathrm{d}"),
        (r("v", '<m:rPr><m:sty m:val="b"/></m:rPr>'), r"\mathbf{v}"),
        (f"<m:ctrlPr/>{r('x')}", "x"),  # property elements are ignored
    ],
)
def test_omml_to_latex(xml: str, expected: str) -> None:
    assert latex(xml) == expected
