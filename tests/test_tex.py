import pytest

import tex


@pytest.mark.parametrize(("raw", "expected"), [
    (r"under a \emph{matched} protocol", "under a matched protocol"),
    (r"\textbf{A \emph{nested} name}", "A nested name"),
    (r"{\bf Bold} and {\it italic}", "Bold and italic"),
    ("the input--label distribution", "the input–label distribution"),
    (r"saves 30\% of R\&D", "saves 30% of R&D"),
    (r"see \href{https://a.org}{our code}", "see our code"),
    (r"code at \url{https://a.org/x_y}", "code at https://a.org/x_y"),
    (r"shown before~\cite{a,b}.", "shown before."),
    (r"Schr\"{o}dinger and Poincar\'e", "Schrödinger and Poincaré"),
    (r"\$OneMillion-Bench", "$OneMillion-Bench"),
    ("costs $5 and $10 per run", "costs $5 and $10 per run"),
    (r"costs \$5 or \$10", "costs $5 or $10"),
    ("across $8$ models", "across 8 models"),
    ("run --verbose twice", "run --verbose twice"),
    ("no markup at all", "no markup at all"),
    (r"\textbf{4{,}670 items} and $150{,}000$ tiles", "4,670 items and 150,000 tiles"),
    (r"We propose \method, which", "We propose our method, which"),
    (r"called \PVFormer{} here", "called PVFormer here"),
    (r"follow \seq{aab}, \eg here", "follow aab, e.g. here"),
    (r"only \~50\% of O\*NET", "only ~50% of O*NET"),
])
def test_text_commands_are_resolved_in_both_forms(raw, expected):
    assert tex.clean(raw) == expected
    assert tex.plain(raw) == expected


def test_formulas_get_one_delimiter_for_the_browser():
    assert tex.clean(r"a $x^2$ b \(y\) c $$z_1$$") == r"a \(x^2\) b \(y\) c \(z_1\)"


@pytest.mark.parametrize(("raw", "expected"), [
    ("A$^3$Bench", "A³Bench"),
    (r"Apple-$\pi$: Thinking", "Apple-π: Thinking"),
    (r"$\mathbf{\mathtt{MAD\text{-}Bench}}$: How", "MAD-Bench: How"),
    (r"$\mathrm{Bounded\mbox{-}RS}$", "Bounded-RS"),
    ("beyond $k$-Clustering", "beyond k-Clustering"),
    (r"$\ell_0$ and $O(\sqrt{T})$", "ℓ₀ and O(√T)"),
    (r"rate $\frac{1}{n}$", "rate 1/n"),
    (r"$x_{\max}$ over $D_{\text{KL}}$", "xₘₐₓ over D_(KL)"),
])
def test_plain_titles_are_unicode(raw, expected):
    assert tex.plain(raw) == expected


def test_emphasis_around_a_formula_is_resolved():
    assert tex.clean(r"asks: \emph{are $q^\pi$ enough}?") == r"asks: are \(q^\pi\) enough?"
    assert tex.plain(r"$\approx$150 tiles, Tight~$L_2$ in 360$^\circ$") == "≈150 tiles, Tight L₂ in 360°"


def test_topic_names_ignore_formulas():
    assert tex.prose(r"an $\varepsilon$-optimal \emph{policy}") == "an -optimal policy"
