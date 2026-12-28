"""Open the built site in a browser and check what a visitor sees and does.

Needs Chromium: python -m playwright install chromium. Without it these tests are skipped on a
workstation and fail in CI, where a skip would go unnoticed.
"""
import base64
import functools
import http.server
import os
import re
import threading

import pytest

import build_site
import config

if not os.environ.get("CI"):
    pytest.importorskip("playwright.sync_api")
from playwright.sync_api import Error, expect, sync_playwright  # noqa: E402

pytestmark = pytest.mark.skipif(
    not (os.path.exists(config.PAPERS_PATH) and os.path.exists(config.LAYOUT_PATH)),
    reason="pipeline output not present",
)
DESKTOP, PHONE = {"width": 1440, "height": 900}, {"width": 390, "height": 844}
SCREENS = {
    "desktop": DESKTOP, "laptop": {"width": 1100, "height": 700}, "tablet": {"width": 820, "height": 1100},
    "phone": PHONE, "small-phone": {"width": 320, "height": 640},
}
LOADED = "typeof X !== 'undefined' && X !== null && !document.getElementById('search').disabled"


@pytest.fixture(scope="module")
def site_url(tmp_path_factory):
    folder = tmp_path_factory.mktemp("site")
    before = config.SITE_DIR
    config.SITE_DIR = str(folder)
    try:
        build_site.main()
    finally:
        config.SITE_DIR = before

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(folder)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/"
    server.shutdown()


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as p:
        try:
            # Software WebGL, so that the map also draws on machines without a graphics card.
            b = p.chromium.launch(args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
        except Error as exc:
            if os.environ.get("CI"):
                raise
            pytest.skip(f"Chromium is not installed: {str(exc).splitlines()[0]}")
        yield b
        b.close()


@pytest.fixture
def visit(browser, site_url):
    contexts = []

    def go(query="", size=DESKTOP, scheme="dark", wait=True, **options):
        ctx = browser.new_context(viewport=size, color_scheme=scheme, **options)
        contexts.append(ctx)
        page = ctx.new_page()
        page.problems = []
        page.on("pageerror", lambda e: page.problems.append(f"exception: {e}"))
        page.on("console", lambda m: page.problems.append(f"console: {m.text}") if m.type == "error" else None)
        page.on("response", lambda r: page.problems.append(f"{r.status} {r.url}") if r.status >= 400 else None)
        page.goto(site_url + query)
        if wait:
            page.wait_for_function(LOADED, timeout=60000)
        return page

    yield go
    for ctx in contexts:
        ctx.close()


def box(page, selector):
    return page.locator(selector).first.bounding_box()


def params(page):
    return page.evaluate("Object.fromEntries(new URLSearchParams(location.search))")


def common_word(page):
    """A word found in many titles, whatever the conference."""
    return page.evaluate("""() => {
      const n = new Map();
      D.title.forEach(t => new Set(t.toLowerCase().match(/[a-z]{6,}/g) || []).forEach(w => n.set(w, (n.get(w) || 0) + 1)));
      return [...n].sort((a, b) => b[1] - a[1])[5][0];
    }""")


# ---------- appearance ----------

@pytest.mark.parametrize("scheme", ["dark", "light"])
@pytest.mark.parametrize("screen", SCREENS)
def test_page_fits_the_screen_without_errors(visit, screen, scheme):
    size = SCREENS[screen]
    page = visit(size=size, scheme=scheme)
    page.wait_for_timeout(400)
    assert page.problems == []
    assert page.evaluate("document.documentElement.scrollWidth") <= size["width"], "sideways scrolling"
    plot, panel = box(page, "#plot"), box(page, "#panel")
    for part in (plot, panel):
        assert part["y"] + part["height"] <= size["height"] + 1, "map or panel runs off the screen"
    assert plot["height"] >= 0.3 * size["height"], "the map is squeezed"
    assert plot["y"] <= 0.25 * size["height"], "controls push the map down"
    cut = page.evaluate("""() => [...document.querySelectorAll('header *, #filters *, #panel *')].filter(e => {
      const r = e.getBoundingClientRect();
      return r.width > 1 && (r.right > innerWidth + 1 || r.left < -1);
    }).map(e => e.outerHTML.slice(0, 80))""")
    assert cut == [], "elements cut off at the side"


@pytest.mark.parametrize("screen", SCREENS)
def test_topic_names_on_the_map_do_not_overlap(visit, screen):
    page = visit(size=SCREENS[screen])
    page.wait_for_timeout(400)
    names, overlaps = page.evaluate("""() => {
      const e = [...document.querySelectorAll('#plot .annotation')].map(a => [a.textContent, a.getBoundingClientRect()]);
      const hits = [];
      e.forEach(([ta, a], i) => e.slice(i + 1).forEach(([tb, b]) => {
        if (Math.min(a.right, b.right) - Math.max(a.left, b.left) > 2 && Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 3) hits.push(ta + ' / ' + tb);
      }));
      return [e.length, hits];
    }""")
    assert names >= 6, "the map shows too few topic names"
    assert overlaps == []


@pytest.mark.parametrize("scheme", ["dark", "light"])
def test_topics_have_the_same_colour_on_the_map_and_in_the_list(visit, scheme):
    page = visit(scheme=scheme)
    page.wait_for_timeout(500)
    # For each topic, a spot on the map where every nearby point belongs to it and no name is drawn.
    spots = page.evaluate("""() => {
      const f = plotEl._fullLayout, b = plotEl.getBoundingClientRect();
      const names = [...document.querySelectorAll('#plot .annotation, #plot .modebar')].map(e => e.getBoundingClientRect());
      const at = D.x.map((x, i) => [b.left + f.xaxis._offset + f.xaxis.l2p(x), b.top + f.yaxis._offset + f.yaxis.l2p(D.y[i])]);
      return Object.keys(D.clusters).filter(c => c !== '-1').flatMap(c => {
        const i = at.findIndex(([x, y], i) => D.c[i] === +c
          && names.every(r => x < r.left - 6 || x > r.right + 6 || y < r.top - 6 || y > r.bottom + 6)
          && at.every(([u, v], j) => D.c[j] === +c || Math.hypot(u - x, v - y) > 7));
        return i < 0 ? [] : [[D.clusters[c].name, Math.round(at[i][0]), Math.round(at[i][1]), hue(+c)]];
      });
    }""")
    assert len(spots) > 0.5 * page.evaluate("Object.keys(D.clusters).length")
    shot = base64.b64encode(page.screenshot()).decode()
    wrong = page.evaluate("""async ([shot, spots]) => {
      const img = new Image();
      img.src = 'data:image/png;base64,' + shot;
      await img.decode();
      const ctx = Object.assign(document.createElement('canvas'), {width: img.width, height: img.height}).getContext('2d');
      ctx.drawImage(img, 0, 0);
      return spots.filter(([, x, y, hex]) => {
        const drawn = ctx.getImageData(x, y, 1, 1).data, listed = hex.match(/[0-9a-f]{2}/g).map(v => parseInt(v, 16));
        return listed.some((v, k) => Math.abs(v - drawn[k]) > 24);
      }).map(s => s[0]);
    }""", [shot, spots])
    assert wrong == []


@pytest.mark.parametrize("canvas", ["readable", "protected"])
@pytest.mark.parametrize("scheme", ["dark", "light"])
def test_selected_paper_is_marked_with_a_ring(visit, scheme, canvas):
    page = visit(scheme=scheme)
    if canvas == "protected":
        # Firefox's resistFingerprinting returns noise when a page reads a canvas back.
        page.add_init_script("""const read = CanvasRenderingContext2D.prototype.getImageData;
          CanvasRenderingContext2D.prototype.getImageData = function (...a) {
            const image = read.apply(this, a);
            image.data.forEach((_, k) => { image.data[k] = Math.random() * 256; });
            return image;
          };""")
        page.reload()
        page.wait_for_function(LOADED)
    page.add_style_tag(content="#plot .annotation, #plot .hoverlayer { visibility: hidden }")
    # Switch the theme and back, so that the ring's colour has to follow it.
    page.click("#btn-theme")
    page.click("#btn-theme")
    page.wait_for_timeout(400)
    x, y = page.evaluate("""() => {
      selectPaper(12);
      const f = plotEl._fullLayout, b = plotEl.getBoundingClientRect();
      return [b.left + f.xaxis._offset + f.xaxis.l2p(D.x[12]), b.top + f.yaxis._offset + f.yaxis.l2p(D.y[12])];
    }""")
    page.wait_for_timeout(300)
    left, top = round(x) - 20, round(y) - 20
    shot = base64.b64encode(page.screenshot(clip={"x": left, "y": top, "width": 40, "height": 40})).decode()
    # A second page reads the screenshot, because the first one may scramble what it reads.
    ring, elsewhere = visit(wait=False).evaluate("""async ([shot, cx, cy, text]) => {
      const img = new Image();
      img.src = 'data:image/png;base64,' + shot;
      await img.decode();
      const ctx = Object.assign(document.createElement('canvas'), {width: 40, height: 40}).getContext('2d');
      ctx.drawImage(img, 0, 0);
      const { data } = ctx.getImageData(0, 0, 40, 40);
      ctx.fillStyle = text;   // reads back as six digits, also for "#eee"
      const want = ctx.fillStyle.match(/[0-9a-f]{2}/g).map(v => parseInt(v, 16));
      const angles = new Set();
      let elsewhere = 0;
      for (let v = 0; v < 40; v++) for (let u = 0; u < 40; u++) {
        if (want.some((w, k) => Math.abs(w - data[4 * (40 * v + u) + k]) > 40)) continue;
        const dx = u + .5 - cx, dy = v + .5 - cy, r = Math.hypot(dx, dy);
        if (r > 6 && r < 13) angles.add(Math.floor((Math.atan2(dy, dx) + Math.PI) / (2 * Math.PI) * 24) % 24);
        else elsewhere++;
      }
      return [angles.size, elsewhere];
    }""", [shot, x - left, y - top, page.evaluate("cssVar('--text')")])
    assert ring == 24, "the ring has gaps"
    assert elsewhere == 0, "the marker covers the points around the paper"


@pytest.mark.parametrize("scheme", ["dark", "light"])
def test_text_colours_have_readable_contrast(visit, scheme):
    page = visit(scheme=scheme)
    ratios = page.evaluate("""() => {
      const luminance = hex => {
        const h = hex.length === 4 ? [...hex.slice(1)].map(c => c + c) : hex.slice(1).match(/../g);
        const [r, g, b] = h.map(x => parseInt(x, 16) / 255).map(v => v <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4);
        return .2126 * r + .7152 * g + .0722 * b;
      };
      const out = {};
      for (const fg of ['--text', '--muted', '--faint', '--accent']) for (const bg of ['--bg', '--bg2']) {
        const [a, b] = [luminance(cssVar(fg)), luminance(cssVar(bg))].sort((x, y) => y - x);
        out[fg + ' on ' + bg] = (a + .05) / (b + .05);
      }
      return out;
    }""")
    # 4.5 is the WCAG AA minimum for normal text.
    assert {k: round(v, 2) for k, v in ratios.items() if v < 4.5} == {}


def test_no_latex_commands_left_in_the_text(visit):
    page = visit()
    left = page.evaluate(r"""() => {
      const formula = /\\\(.+?\\\)/g, command = /\\(emph|text\w*|cite\w*|url|href|item|begin|%|&)|\$\\/;
      return {
        titles: D.title.filter(t => /\\[a-zA-Z(]|\$\S*[\\^_]/.test(t)),
        abstracts: X.abstract.map(a => a.replace(formula, '')).filter(a => command.test(a)).map(a => a.match(command)[0] + ' in ' + a.slice(0, 60)),
        entities: [...D.title, ...X.authors].filter(s => /&(#\w+|amp|lt|gt|quot);/.test(s)),
      };
    }""")
    assert left["titles"] == [] and left["entities"] == []
    assert len(left["abstracts"]) <= 0.002 * page.evaluate("D.title.length"), left["abstracts"][:10]


def test_formulas_are_typeset(visit):
    page = visit()
    with_formula = page.evaluate(r"X.abstract.map((a, i) => /\\\(.+?\\\)/.test(a) ? i : -1).filter(i => i >= 0).slice(0, 40)")
    if not with_formula:
        pytest.skip("no formula in this collection")
    failed = page.evaluate("""list => list.filter(i => {
      selectPaper(i);
      return !panel.querySelector('.abstract .katex') || panel.querySelector('.katex-error');
    }).map(i => D.title[i])""", with_formula)
    assert len(failed) <= 2, failed


# ---------- behaviour ----------

def test_search_lists_the_papers_it_counts(visit):
    page = visit()
    word = common_word(page)
    page.fill("#search", word)
    expect(page.locator("#panel h2")).to_have_text(f"Results for “{word}”")
    size = page.evaluate("matchSet.size")
    assert page.locator("#hits").inner_text() == f"{size:,} matches"
    assert page.locator("#panel .item").count() == min(size, 200)
    assert word in page.locator("#panel .item").first.inner_text().lower()


def test_search_without_result_says_so(visit):
    page = visit()
    page.fill("#search", "zzqqxx")
    expect(page.locator("#panel")).to_contain_text("No paper matches")


def test_search_needs_every_word_in_any_order_and_ignores_word_middles(visit):
    page = visit()
    title = page.evaluate("D.title.find(t => /^[A-Za-z]{5,} [A-Za-z]{5,} [A-Za-z]{5,}/.test(t))")
    a, _, b = title.split()[:3]
    sizes = page.evaluate("qs => qs.map(q => { applySearch(q); return matchSet.size; })", [f"{a} {b}", f"{b} {a}", a[1:] + "zz"])
    assert sizes[0] == sizes[1] >= 1 and sizes[2] == 0
    assert page.evaluate("[hasTerm('fragment', 'rag'), hasTerm('a rag-based', 'rag'), hasTerm('llms', 'llm')]") == [False, True, True]


def test_filters_narrow_the_open_list(visit):
    page = visit()
    if page.locator("#filters").is_hidden():
        pytest.skip("this conference has no filters")
    page.locator("#panel .item").first.click()
    before = page.evaluate("visiblePapers().length")
    # A row with a single value stays hidden, so which rows show depends on the conference.
    page.locator(".filter-row:not([hidden]) button").nth(1).click()
    after = page.evaluate("visiblePapers().length")
    assert after < before
    expect(page.locator("#panel .hint").first).to_contain_text(f"{after:,} of {before:,}")
    assert page.locator("#panel .item").count() == min(after, 200)


def test_clicking_a_point_opens_that_paper(visit):
    page = visit()
    page.wait_for_timeout(400)
    # A point with no neighbour within a few pixels, so the click cannot hit another one.
    x, y, title = page.evaluate("""() => {
      const f = plotEl._fullLayout, b = plotEl.getBoundingClientRect();
      const px = D.x.map(v => f.xaxis._offset + f.xaxis.l2p(v)), py = D.y.map(v => f.yaxis._offset + f.yaxis.l2p(v));
      const i = px.findIndex((_, i) => px.every((_, j) => i === j || Math.hypot(px[i] - px[j], py[i] - py[j]) > 14));
      return [b.left + px[i], b.top + py[i], D.title[i]];
    }""")
    page.mouse.move(x, y)
    page.wait_for_timeout(200)
    page.mouse.click(x, y)
    expect(page.locator("#panel h2")).to_be_visible()
    assert page.evaluate("D.title[selectedPaper]") == title


@pytest.mark.parametrize("screen", ["phone", "small-phone"])
def test_opened_paper_is_on_screen_on_a_phone(visit, screen):
    page = visit(size=SCREENS[screen], is_mobile=True, has_touch=True)
    page.evaluate("selectPaper(7)")
    title = box(page, "#panel h2")
    assert 0 <= title["y"] < SCREENS[screen]["height"] - 40


def test_filters_open_and_close_on_a_phone(visit):
    page = visit(size=PHONE, is_mobile=True, has_touch=True)
    if page.locator("#btn-filters").is_hidden():
        pytest.skip("this conference has no filters")
    expect(page.locator("#filters")).to_be_hidden()
    page.tap("#btn-filters")
    expect(page.locator("#filters")).to_be_visible()
    page.wait_for_timeout(400)
    plot, drawn = box(page, "#plot"), box(page, "#plot .main-svg")
    assert abs(plot["height"] - drawn["height"]) <= 2, "the map did not follow its new size"
    page.tap("#btn-filters")
    expect(page.locator("#filters")).to_be_hidden()


def test_browser_back_steps_through_opened_papers(visit):
    page = visit()
    page.locator("#panel .item").first.click()
    topic = params(page)["c"]
    page.locator("#panel .item").nth(0).click()
    first = params(page)["p"]
    page.locator("#panel .item").nth(0).click()
    assert params(page)["p"] != first
    page.go_back()
    assert params(page)["p"] == first and page.evaluate("D.id[selectedPaper]") == first
    page.go_back()
    assert params(page) == {"c": topic} and page.evaluate("String(activeCluster)") == topic
    page.go_back()
    assert params(page) == {}
    expect(page.locator("#panel h3")).to_contain_text("topics")


def test_paper_returns_to_the_search_it_came_from(visit):
    page = visit()
    word = common_word(page)
    page.fill("#search", word)
    expect(page.locator("#panel h2")).to_have_text(f"Results for “{word}”")
    page.locator("#panel .item").nth(2).click()
    page.get_by_text("← Back to results").click()
    expect(page.locator("#panel h2")).to_have_text(f"Results for “{word}”")
    page.get_by_text("← All topics").click()
    assert params(page) == {} and page.input_value("#search") == ""


def test_shared_links_open_the_same_view(visit):
    page = visit()
    word = common_word(page)
    paper = page.evaluate("D.id[12]")
    assert visit(f"?p={paper}").evaluate("D.id[selectedPaper]") == paper
    shared = visit(f"?q={word}")
    expect(shared.locator("#panel h2")).to_have_text(f"Results for “{word}”")
    expect(visit("?p=not-a-paper").locator("#panel .notice")).to_contain_text("not in this collection")


def test_topics_open_from_the_keyboard(visit):
    page = visit()
    page.locator("#panel .item").first.focus()
    page.keyboard.press("Space")
    assert page.evaluate("panelView") == "cluster"
    assert page.evaluate("panel.contains(document.activeElement)"), "keyboard focus was lost"
    page.keyboard.press("Escape")
    assert page.evaluate("panelView") == "home"


def test_saved_papers_and_theme_survive_a_reload(visit):
    page = visit()
    page.evaluate("selectPaper(3)")
    page.get_by_text("☆ Save").click()
    page.click("#btn-theme")
    page.reload()
    page.wait_for_function(LOADED)
    assert page.locator("#saved-n").inner_text() == "1"
    assert page.evaluate("currentTheme()") == "light"
    page.click("#btn-saved")
    with page.expect_download() as download:
        page.get_by_text("Download CSV").click()
    with open(download.value.path(), encoding="utf-8-sig") as f:
        header, row = f.read().split("\n")
    assert header.startswith("title,authors") and page.evaluate("D.title[3]").split('"')[0] in row


def test_links_to_other_sites_are_web_addresses(visit):
    page = visit()
    bad = page.evaluate("""() => ['pdf', 'forum', 'page', 'code', 'slides', 'poster'].flatMap(k => X[k] || [])
      .filter(u => u && !/^https?:\\/\\/[^\\s/]+\\.[^\\s]+$/.test(u))""")
    assert bad == []


def test_blocked_map_library_is_explained(browser, site_url):
    page = browser.new_page()
    page.route("**/cdn.plot.ly/**", lambda route: route.abort())
    page.goto(site_url)
    expect(page.locator("#panel")).to_contain_text(re.compile("map library did not load"))
    page.close()


def test_opening_a_visible_paper_from_a_list_keeps_the_map_still(visit):
    page = visit()
    page.fill("#search", common_word(page))
    expect(page.locator("#panel h2")).to_contain_text("Results for")
    view = "JSON.stringify([plotEl._fullLayout.xaxis.range, plotEl._fullLayout.yaxis.range])"
    before = page.evaluate(view)
    page.locator("#panel .item").first.click()
    page.wait_for_timeout(200)
    assert page.evaluate(view) == before


@pytest.mark.parametrize("screen", ["phone", "small-phone"])
def test_phone_header_uses_two_rows(visit, screen):
    page = visit(size=SCREENS[screen])
    assert box(page, "header")["height"] <= 100
    assert abs(box(page, "#btn-theme")["y"] - box(page, "h1")["y"]) < 15


def test_typing_stays_responsive(visit):
    page = visit()
    slowest = page.evaluate("""() => Math.max(...['learning', 'a', 'graph neural network', '"optimal transport"'].map(q => {
      const t = performance.now(); applySearch(q); return performance.now() - t;
    }))""")
    assert slowest < 1000, f"a search takes {slowest:.0f} ms"
