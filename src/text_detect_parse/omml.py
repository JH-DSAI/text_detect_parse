"""Convert Office Math (OMML, `m:oMath`) elements to LaTeX."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

_Element = Any  # lxml ships no type stubs

_M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"

_SYMBOLS = {
    "α": r"\alpha",
    "β": r"\beta",
    "γ": r"\gamma",
    "δ": r"\delta",
    "ζ": r"\zeta",
    "η": r"\eta",
    "θ": r"\theta",
    "ι": r"\iota",
    "κ": r"\kappa",
    "λ": r"\lambda",
    "μ": r"\mu",
    "ν": r"\nu",
    "ξ": r"\xi",
    "π": r"\pi",
    "ρ": r"\rho",
    "σ": r"\sigma",
    "τ": r"\tau",
    "υ": r"\upsilon",
    "φ": r"\phi",
    "χ": r"\chi",
    "ψ": r"\psi",
    "ω": r"\omega",
    "Γ": r"\Gamma",
    "Δ": r"\Delta",
    "Θ": r"\Theta",
    "Λ": r"\Lambda",
    "Ξ": r"\Xi",
    "Π": r"\Pi",
    "Σ": r"\Sigma",
    "Υ": r"\Upsilon",
    "Φ": r"\Phi",
    "Ψ": r"\Psi",
    "Ω": r"\Omega",
    "ε": r"\epsilon",
    "ϵ": r"\varepsilon",
    "ϕ": r"\varphi",
    "ϑ": r"\vartheta",
    "ς": r"\varsigma",
    "±": r"\pm",
    "∓": r"\mp",
    "×": r"\times",
    "÷": r"\div",
    "·": r"\cdot",
    "⋅": r"\cdot",
    "∘": r"\circ",
    "∗": "*",
    "−": "-",
    "≤": r"\leq",
    "≥": r"\geq",
    "≠": r"\neq",
    "≈": r"\approx",
    "≡": r"\equiv",
    "∼": r"\sim",
    "≃": r"\simeq",
    "∝": r"\propto",
    "≪": r"\ll",
    "≫": r"\gg",
    "∞": r"\infty",
    "∂": r"\partial",
    "∇": r"\nabla",
    "∀": r"\forall",
    "∃": r"\exists",
    "∅": r"\emptyset",
    "∈": r"\in",
    "∉": r"\notin",
    "⊂": r"\subset",
    "⊆": r"\subseteq",
    "⊃": r"\supset",
    "⊇": r"\supseteq",
    "∪": r"\cup",
    "∩": r"\cap",
    "∧": r"\wedge",
    "∨": r"\vee",
    "¬": r"\neg",
    "⊕": r"\oplus",
    "⊗": r"\otimes",
    "→": r"\to",
    "←": r"\leftarrow",
    "↔": r"\leftrightarrow",
    "⇒": r"\Rightarrow",
    "⇐": r"\Leftarrow",
    "⇔": r"\Leftrightarrow",
    "↦": r"\mapsto",
    "…": r"\ldots",
    "⋯": r"\cdots",
    "⋮": r"\vdots",
    "⋱": r"\ddots",
    "°": r"^{\circ}",
    "′": "'",
    "ℓ": r"\ell",
    "ℏ": r"\hbar",
    "ℝ": r"\mathbb{R}",
    "ℕ": r"\mathbb{N}",
    "ℤ": r"\mathbb{Z}",
    "ℚ": r"\mathbb{Q}",
    "ℂ": r"\mathbb{C}",
    "∑": r"\sum",
    "∏": r"\prod",
    "∫": r"\int",
    "∬": r"\iint",
    "∭": r"\iiint",
    "∮": r"\oint",
    "⋃": r"\bigcup",
    "⋂": r"\bigcap",
}
_SPECIAL = {"%": r"\%", "&": r"\&", "#": r"\#", "_": r"\_", "{": r"\{", "}": r"\}", "$": r"\$"}
_FUNCTIONS = frozenset(
    {
        "sin",
        "cos",
        "tan",
        "cot",
        "sec",
        "csc",
        "sinh",
        "cosh",
        "tanh",
        "coth",
        "log",
        "ln",
        "exp",
        "lim",
        "max",
        "min",
        "sup",
        "inf",
        "det",
        "dim",
        "gcd",
        "arg",
        "deg",
        "ker",
        "Pr",
    }
)
_DELIMS = {
    "": ".",
    "{": r"\{",
    "}": r"\}",
    "⟨": r"\langle",
    "⟩": r"\rangle",
    "‖": r"\|",
    "⌊": r"\lfloor",
    "⌋": r"\rfloor",
    "⌈": r"\lceil",
    "⌉": r"\rceil",
}
_ACCENTS = {
    "̂": r"\hat",
    "^": r"\hat",
    "̃": r"\tilde",
    "~": r"\tilde",
    "̄": r"\bar",
    "¯": r"\bar",
    "̇": r"\dot",
    "˙": r"\dot",
    "̈": r"\ddot",
    "¨": r"\ddot",
    "⃗": r"\vec",
    "→": r"\vec",
    "̌": r"\check",
    "̆": r"\breve",
    "́": r"\acute",
    "̀": r"\grave",
}


def omml_to_latex(element: _Element) -> str:
    """LaTeX for an `m:oMath` (or `m:oMathPara`) element, without delimiters."""
    return re.sub(r"\s+", " ", _node(element)).strip()


def _name(el: _Element) -> str:
    return str(el.tag).rsplit("}", 1)[-1]


def _find(el: _Element | None, name: str) -> _Element | None:
    if el is not None:
        for c in el.iterchildren():
            if _name(c) == name:
                return c
    return None


def _val(el: _Element | None, default: str | None = None) -> str | None:
    return default if el is None else el.get(_M + "val", default)


def _flag(el: _Element | None) -> bool:
    # An OMML boolean property is on when present, unless explicitly switched off.
    return el is not None and _val(el, "1") in ("1", "true", "on")


def _kids(el: _Element | None) -> str:
    return "" if el is None else "".join(_node(c) for c in el.iterchildren())


def _sub(el: _Element, name: str) -> str:
    return _kids(_find(el, name))


def _char(ch: str) -> str:
    if ch in _SYMBOLS:
        return _SYMBOLS[ch] + " "
    return _SPECIAL.get(ch, ch)


def _run(el: _Element) -> str:
    raw = "".join(c.text or "" for c in el.iterchildren() if _name(c) == "t")
    pr = _find(el, "rPr")
    if _flag(_find(pr, "nor")):
        return r"\text{" + raw + "}"
    out = "".join(_char(ch) for ch in raw)
    style = _val(_find(pr, "sty"))
    wrap = {"p": r"\mathrm", "b": r"\mathbf", "bi": r"\boldsymbol"}.get(style or "")
    return f"{wrap}{{{out}}}" if wrap and out.strip() else out


def _delim(chars: str | None, default: str) -> str:
    c = default if chars is None else chars
    return _DELIMS.get(c, c)


def _node(el: _Element) -> str:
    tag = _name(el)
    if tag == "r":
        return _run(el)
    if tag.endswith("Pr"):  # property bags (fPr, rPr, ctrlPr, ...)
        return ""
    handler = _HANDLERS.get(tag)
    return handler(el) if handler else _kids(el)


def _frac(el: _Element) -> str:
    num, den = _sub(el, "num"), _sub(el, "den")
    kind = _val(_find(_find(el, "fPr"), "type"))
    if kind == "lin":
        return f"{num}/{den}"
    if kind == "noBar":
        return rf"\binom{{{num}}}{{{den}}}"
    return rf"\frac{{{num}}}{{{den}}}"


def _rad(el: _Element) -> str:
    deg = _sub(el, "deg").strip()
    if _flag(_find(_find(el, "radPr"), "degHide")) or not deg:
        return rf"\sqrt{{{_sub(el, 'e')}}}"
    return rf"\sqrt[{deg}]{{{_sub(el, 'e')}}}"


def _nary(el: _Element) -> str:
    pr = _find(el, "naryPr")
    glyph = _val(_find(pr, "chr"), "∫") or ""  # an explicit empty chr means no operator
    out = _SYMBOLS.get(glyph, glyph)
    sub, sup = _sub(el, "sub"), _sub(el, "sup")
    if sub and not _flag(_find(pr, "subHide")):
        out += f"_{{{sub}}}"
    if sup and not _flag(_find(pr, "supHide")):
        out += f"^{{{sup}}}"
    return f"{out} {_sub(el, 'e')}"


def _delimited(el: _Element) -> str:
    pr = _find(el, "dPr")
    beg = _delim(_val(_find(pr, "begChr")), "(")
    end = _delim(_val(_find(pr, "endChr")), ")")
    sep = _val(_find(pr, "sepChr"), "|")
    sep = r"\mid " if sep == "|" else _delim(sep, "|")
    inner = f" {sep} ".join(_kids(c) for c in el.iterchildren() if _name(c) == "e")
    return rf"\left{beg} {inner} \right{end}"


def _func(el: _Element) -> str:
    name = _sub(el, "fName").strip()
    if name in _FUNCTIONS:
        name = "\\" + name
    elif re.fullmatch(r"[A-Za-z]+", name):
        name = rf"\operatorname{{{name}}}"
    return f"{name} {_sub(el, 'e')}"


def _accent(el: _Element) -> str:
    glyph = _val(_find(_find(el, "accPr"), "chr"), "̂") or "̂"
    return rf"{_ACCENTS.get(glyph, r'\hat')}{{{_sub(el, 'e')}}}"


def _bar(el: _Element) -> str:
    cmd = r"\underline" if _val(_find(_find(el, "barPr"), "pos")) == "bot" else r"\overline"
    return f"{cmd}{{{_sub(el, 'e')}}}"


def _matrix(el: _Element) -> str:
    rows = [
        " & ".join(_kids(c) for c in row.iterchildren() if _name(c) == "e")
        for row in el.iterchildren()
        if _name(row) == "mr"
    ]
    return r"\begin{matrix} " + r" \\ ".join(rows) + r" \end{matrix}"


def _eq_array(el: _Element) -> str:
    rows = [_kids(c).replace(r"\&", "&") for c in el.iterchildren() if _name(c) == "e"]
    return r"\begin{aligned} " + r" \\ ".join(rows) + r" \end{aligned}"


_HANDLERS: dict[str, Callable[[_Element], str]] = {
    "f": _frac,
    "rad": _rad,
    "nary": _nary,
    "d": _delimited,
    "func": _func,
    "acc": _accent,
    "bar": _bar,
    "m": _matrix,
    "eqArr": _eq_array,
    "sSup": lambda el: f"{{{_sub(el, 'e')}}}^{{{_sub(el, 'sup')}}}",
    "sSub": lambda el: f"{{{_sub(el, 'e')}}}_{{{_sub(el, 'sub')}}}",
    "sSubSup": lambda el: f"{{{_sub(el, 'e')}}}_{{{_sub(el, 'sub')}}}^{{{_sub(el, 'sup')}}}",
    "sPre": lambda el: f"{{}}_{{{_sub(el, 'sub')}}}^{{{_sub(el, 'sup')}}}{{{_sub(el, 'e')}}}",
    "limLow": lambda el: rf"\underset{{{_sub(el, 'lim')}}}{{{_sub(el, 'e')}}}",
    "limUpp": lambda el: rf"\overset{{{_sub(el, 'lim')}}}{{{_sub(el, 'e')}}}",
    "borderBox": lambda el: rf"\boxed{{{_sub(el, 'e')}}}",
}
