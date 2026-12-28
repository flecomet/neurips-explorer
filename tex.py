r"""Make the LaTeX in titles and abstracts readable.

    clean(text)  resolves text commands and leaves formulas between \( and \) for the browser
    plain(text)  also turns the formulas into Unicode, for lists, tooltips and exports
    prose(text)  drops the formulas, for naming topics from words only

Only the standard library is used, because the Pages workflow builds the site without installs.
"""
import re
import unicodedata

# A dollar sign opens a formula only when text follows it directly, and closes one only when no
# digit comes next, so "$5 and $10" stays an amount. Content with a command, ^ or _ is always one.
MATH = re.compile(
    r"\$\$(.+?)\$\$|(?<!\\)\$(?=\S)((?:\\.|[^$\\])+?)(?<=\S)\$(?!\d)"
    r"|(?<!\\)\$((?:\\.|[^$\\])*?(?:\\[A-Za-z]|[\^_])(?:\\.|[^$\\])*?)\$|\\\((.+?)\\\)|\\\[(.+?)\\\]", re.S)
# Formulas are swapped for a numbered private-use mark while the text around them is cleaned.
OPEN, CLOSE = chr(0xE000), chr(0xE001)
# Macros authors define for their own method and forget to expand on the submission form.
OWN_METHOD = r"\\(?:[Oo]urs?|(?:our|my|the)?(?:method|model|approach|framework)(?:name)?)(?![A-Za-z])(?:\{\})?"
STYLE = r"emph|text(?:bf|it|tt|sc|rm|sf|sl|normal|superscript|subscript)?|underline|mbox|hbox|uline|enquote"
GRAVE = "\N{GRAVE ACCENT}"
ACCENTS = {
    "'": "\N{COMBINING ACUTE ACCENT}", GRAVE: "\N{COMBINING GRAVE ACCENT}",
    "^": "\N{COMBINING CIRCUMFLEX ACCENT}", '"': "\N{COMBINING DIAERESIS}", "~": "\N{COMBINING TILDE}",
    "=": "\N{COMBINING MACRON}", ".": "\N{COMBINING DOT ABOVE}", "c": "\N{COMBINING CEDILLA}",
    "v": "\N{COMBINING CARON}", "u": "\N{COMBINING BREVE}", "H": "\N{COMBINING DOUBLE ACUTE ACCENT}",
    "k": "\N{COMBINING OGONEK}", "r": "\N{COMBINING RING ABOVE}",
}
LETTERS = {"ss": "ß", "o": "ø", "O": "Ø", "l": "ł", "L": "Ł", "ae": "æ", "AE": "Æ", "aa": "å", "AA": "Å",
           "i": "ı", "S": "§", "dag": "†", "textendash": "–", "textemdash": "—", "textasciitilde": "~",
           "textgreater": ">", "textless": "<", "textquotesingle": "'", "LaTeX": "LaTeX", "TeX": "TeX",
           "xspace": "", "newline": " ", "par": " ", "noindent": "", "centering": "", "checkmark": "✓",
           "eg": "e.g.", "ie": "i.e.", "etc": "etc.", "etal": "et al.", "wrt": "w.r.t.", "vs": "vs."}
SYMBOLS = {
    "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ε", "varepsilon": "ε", "zeta": "ζ",
    "eta": "η", "theta": "θ", "vartheta": "ϑ", "iota": "ι", "kappa": "κ", "lambda": "λ", "mu": "μ", "nu": "ν",
    "xi": "ξ", "pi": "π", "rho": "ρ", "sigma": "σ", "tau": "τ", "upsilon": "υ", "phi": "φ", "varphi": "φ",
    "chi": "χ", "psi": "ψ", "omega": "ω", "Gamma": "Γ", "Delta": "Δ", "Theta": "Θ", "Lambda": "Λ", "Xi": "Ξ",
    "Pi": "Π", "Sigma": "Σ", "Phi": "Φ", "Psi": "Ψ", "Omega": "Ω", "ell": "ℓ", "infty": "∞", "partial": "∂",
    "nabla": "∇", "times": "×", "cdot": "·", "pm": "±", "mp": "∓", "leq": "≤", "le": "≤", "geq": "≥", "ge": "≥",
    "neq": "≠", "ne": "≠", "approx": "≈", "sim": "~", "simeq": "≃", "equiv": "≡", "propto": "∝", "ll": "≪",
    "gg": "≫", "lesssim": "≲", "gtrsim": "≳", "to": "→", "rightarrow": "→", "leftarrow": "←", "mapsto": "↦",
    "Rightarrow": "⇒", "leftrightarrow": "↔", "uparrow": "↑", "downarrow": "↓", "in": "∈", "notin": "∉",
    "subset": "⊂", "subseteq": "⊆", "cup": "∪", "cap": "∩", "forall": "∀", "exists": "∃", "emptyset": "∅",
    "sum": "∑", "prod": "∏", "int": "∫", "sqrt": "√", "ldots": "…", "dots": "…", "cdots": "…", "circ": "∘",
    "star": "⋆", "ast": "*", "dagger": "†", "perp": "⊥", "parallel": "∥", "mid": "|", "vert": "|", "Vert": "‖",
    "langle": "⟨", "rangle": "⟩", "lfloor": "⌊", "rfloor": "⌋", "lceil": "⌈", "rceil": "⌉", "oplus": "⊕",
    "otimes": "⊗", "odot": "⊙", "setminus": "∖", "prime": "′", "degree": "°", "quad": " ", "qquad": " ",
}
SUPER = str.maketrans("0123456789+-=()nTi*∘°", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿᵀⁱ*°°")
SUB = str.maketrans("0123456789+-=()aehijklmnoprstuvx", "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑₕᵢⱼₖₗₘₙₒₚᵣₛₜᵤᵥₓ")


def _until_stable(pattern, repl, text):
    """Apply a substitution until nothing changes, so nested commands are resolved."""
    while True:
        new = re.sub(pattern, repl, text)
        if new == text:
            return text
        text = new


def _accent(m):
    base = m.group(2).lstrip("\\")
    return unicodedata.normalize("NFC", base + ACCENTS[m.group(1)])


def _text(s):
    """Text-mode LaTeX to Unicode."""
    s = re.sub(r"\\href\s*\{[^{}]*\}\s*\{([^{}]*)\}", r"\1", s)
    s = re.sub(r"\\(?:url|path)\s*\{([^{}]*)\}", r"\1", s)
    s = s.replace("{,}", ",")
    s = re.sub(r"~?\\(?:cite\w*|label|[cCv]?ref|autoref|eqref|footnote|vspace|hspace|color|ding)\*?(?:\[[^\]]*\])*\{[^{}]*\}", "", s)
    s = re.sub(r"\\textcolor\s*\{[^{}]*\}", "", s)
    s = _until_stable(rf"\\(?:{STYLE})\s*\{{([^{{}}]*)\}}", r"\1", s)
    s = re.sub(r"\{\\(?:em|bf|it|tt|sc|rm|sf|sl|bfseries|itshape|ttfamily|scshape)\b\s*([^{}]*)\}", r"\1", s)
    s = re.sub(r"\\(?:em|bf|it|tt|sc|rm|sf|bfseries|itshape|ttfamily|scshape)\b\s*", "", s)
    s = re.sub(r"\{?\\(['\x60^\"~=.])\s*\{(\\?[A-Za-z])\}\}?", _accent, s)
    s = re.sub(r"\{\\(['\x60^\"~=.])\s*(\\?[A-Za-z])\}|\\(['\x60^\"~=.])([A-Za-z])",
               lambda m: unicodedata.normalize(
                   "NFC", (m.group(2) or m.group(4)).lstrip("\\") + ACCENTS[m.group(1) or m.group(3)]), s)
    s = re.sub(r"\{?\\([cvuHkr])\s*\{([A-Za-z])\}\}?", _accent, s)
    s = re.sub(r"\\([A-Za-z]+)(?![A-Za-z])(?:\{\})?",
               lambda m: LETTERS.get(m.group(1), SYMBOLS.get(m.group(1), m.group(0))), s)
    s = re.sub(OWN_METHOD + r"(?=\W|$)", "our method", s)
    s = _until_stable(r"\\[A-Za-z]+\s*\{([^{}]+)\}", r"\1", s)  # an unknown command keeps its argument
    s = re.sub(r"\\([A-Za-z]+)(?:\{\})?", r"\1", s)
    s = re.sub(r"\\([%&_#$\{\}()*~|'\"-])", r"\1", s)
    s = re.sub(r"\\\\\s*|\\(?=\s)", " ", s)
    s = re.sub(r"\\[,;:!/]", " ", s)
    s = re.sub(r"(?<=\w[.)])~(?=\w)|(?<=[A-Za-z])~(?=[A-Za-z\\(" + OPEN + "])", " ", s)
    s = re.sub(r"(?<!-)---(?!-)", "—", s)
    s = re.sub(r"(?<=\w)--(?=\w)|(?<= )--(?= )", "–", s)
    return s.replace(GRAVE * 2, "“").replace("''", "”")


def _script(body, table, mark):
    body = body.strip()
    if not body:
        return ""
    if all(ord(ch) in table for ch in body):
        return body.translate(table)
    return mark + (body if len(body) == 1 else f"({body})")


def _math(s):
    """A formula as Unicode text. Meant for short formulas; long ones stay legible, not typeset."""
    s = re.sub(r"\\(?:left|right|big|Big|bigl|bigr|Bigl|Bigr|displaystyle|limits|nolimits)(?![A-Za-z])", "", s)
    s = _until_stable(
        r"\\(?:math(?:bf|rm|cal|bb|sf|tt|it|frak|scr|ds|normal)|boldsymbol|bm|pmb|operatorname\*?"
        r"|text(?:bf|it|tt|rm|sc|sf|normal)?|mbox|hat|widehat|tilde|widetilde|bar|overline|underline"
        r"|vec|dot|ddot|emph)\s*\{([^{}]*)\}", r"\1", s)
    s = _until_stable(r"\\[dt]?frac\s*\{([^{}]*)\}\s*\{([^{}]*)\}", r"\1/\2", s)
    s = re.sub(r"\\math(?:bf|rm|cal|bb|sf|tt)\s*(\w)", r"\1", s)
    s = re.sub(r"\\([A-Za-z]+)(?![A-Za-z])", lambda m: SYMBOLS.get(m.group(1), m.group(1)), s)
    s = re.sub(r"\\[,;:!> ]", " ", s)
    s = re.sub(r"\\([%&_#$\{\}|])", r"\1", s)
    s = re.sub(r"\^\s*(?:\{([^{}]*)\}|(\S))", lambda m: _script(m.group(1) or m.group(2) or "", SUPER, "^"), s)
    s = re.sub(r"_\s*(?:\{([^{}]*)\}|(\S))", lambda m: _script(m.group(1) or m.group(2) or "", SUB, "_"), s)
    return re.sub(r"[{}\\]", "", s)


def _render(text, formula):
    """Clean the text and put formula(source) back in place of each formula."""
    found = []

    def mark(m):
        found.append(next(g for g in m.groups() if g is not None))
        return f"{OPEN}{len(found) - 1}{CLOSE}"
    out = _text(MATH.sub(mark, text))
    out = re.sub(f"{OPEN}(\\d+){CLOSE}", lambda m: formula(found[int(m.group(1))]), out)
    return re.sub(r"\s+", " ", out).strip()


def _typeset(formula):
    """Keep a formula for the browser, unless it is a bare number."""
    formula = formula.strip()
    number = formula.replace("{,}", ",").replace(r"\%", "%")
    return number if re.fullmatch(r"[\d\s.,+×%-]*", number) else rf"\({formula}\)"


def clean(text):
    return _render(text, _typeset)


def plain(text):
    return _render(text, _math)


def prose(text):
    return _render(text, lambda formula: " ")
