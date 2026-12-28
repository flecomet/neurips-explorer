"""Build the static site payload.

Merges the papers and layout files into two column-oriented JSON files in site/:
  data.json     what the map needs to draw and navigate (loads first)
  details.json  abstracts, authors, keywords, links (loaded afterwards, used by
                search and the paper panel)
and renders templates/index.html into site/index.html with values from config.py.
Run after the pipeline (scrape.py, embed.py, layout.py).
"""
import json
import os
import re
import shutil
import statistics

import config
import tex

# Presentation levels in display order; anything else is "other".
DECISION_ORDER = ["oral", "spotlight", "poster", "other"]
TEMPLATE_PATH = "templates/index.html"
# config attributes substituted for @@KEY@@ markers in the page template.
PLACEHOLDERS = ("NAME", "YEAR", "REPO_URL", "SOURCE_NAME", "SOURCE_URL", "STORAGE_PREFIX", "CSV_NAME")
# Still of the map, published as the image shown when a link to the site is shared.
PREVIEW_PATH = "docs/img/map.png"


def intern(values):
    """Replace repeated strings by indices into a table, to keep the payload small."""
    table = sorted(set(values))
    index = {v: i for i, v in enumerate(table)}
    return table, [index[v] for v in values]


def pages_url(repo_url):
    """GitHub Pages address of a repository, used for the canonical and preview links."""
    owner, repo = repo_url.rstrip("/").split("/")[-2:]
    return f"https://{owner}.github.io/{repo}/"


def topic_names(path):
    """Readable topic names keyed by the generated label. A regenerated map whose label changed
    falls back to that label, so a name never sticks to the wrong topic."""
    if not path or not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def render_index(template):
    if "@@PAGES_URL@@" in template:
        template = template.replace("@@PAGES_URL@@", pages_url(config.REPO_URL))
    for key in PLACEHOLDERS:
        template = template.replace(f"@@{key}@@", str(getattr(config, key)))
    left = sorted(set(re.findall(r"@@\w+@@", template)))
    assert not left, f"unfilled placeholders in {TEMPLATE_PATH}: {left}"
    return template


def build(papers, layout, names=None):
    names = names or {}
    ids = {p["id"] for p in papers}
    assert len(ids) == len(papers), "duplicate paper ids"
    titles = {re.sub(r"\W+", " ", p["title"]).strip().lower() for p in papers}
    assert len(titles) == len(papers), "duplicate paper titles"
    aliases = {}
    for p in papers:
        for alias in p.get("aliases", []):
            if alias == p["id"]:
                continue
            assert alias not in ids, f"alias {alias} conflicts with a current paper id"
            assert alias not in aliases or aliases[alias] == p["id"], f"ambiguous alias {alias}"
            aliases[alias] = p["id"]

    points = layout["points"]
    assert len(points) == len(papers), f"{len(points)} points != {len(papers)} papers"
    assert len(layout["neighbors"]) == len(papers), "neighbor count != paper count"

    x = [round(p["x"], 3) for p in points]
    y = [round(p["y"], 3) for p in points]
    c = [p["cluster"] for p in points]

    clusters = {}
    for cid, name in layout["clusters"].items():
        idx = [i for i, ci in enumerate(c) if ci == int(cid)]
        if not idx:
            continue
        clusters[cid] = {
            "name": names.get(name, name),
            "n": len(idx),
            # Median, not mean: robust to the stray points UMAP leaves around a cluster.
            "cx": round(statistics.median(x[i] for i in idx), 3),
            "cy": round(statistics.median(y[i] for i in idx), 3),
        }
        if name in names:
            clusters[cid]["terms"] = name

    dec = [p["decision"] if p["decision"] in DECISION_ORDER else "other" for p in papers]
    decisions = [d for d in DECISION_ORDER if d in dec]
    decision_idx = [decisions.index(d) for d in dec]
    areas, area_idx = intern([p["area"] for p in papers])
    tracks, track_idx = intern([p["track"] for p in papers])
    sites, site_idx = intern([p.get("site", "") for p in papers])

    core = {
        "meta": {"name": config.NAME, "n": len(papers)},
        "clusters": clusters,
        "decisions": decisions,
        "areas": areas,
        "tracks": tracks,
        "sites": sites,
        "id": [p["id"] for p in papers],
        "aliases": aliases,
        "x": x,
        "y": y,
        "c": c,
        "dec": decision_idx,
        "area": area_idx,
        "track": track_idx,
        "site": site_idx,
        "title": [tex.plain(p["title"]) for p in papers],
        "nn": layout["neighbors"],
    }
    details = {
        "authors": [p["authors"] for p in papers],
        "author_details": [p.get("author_details", []) for p in papers],
        # Titles with formulas, typeset in the paper panel; every other view uses the plain title.
        "title_tex": {i: t for i, t in enumerate(tex.clean(p["title"]) for p in papers) if r"\(" in t},
        "abstract": [tex.clean(p["abstract"]) for p in papers],
        "tldr": [tex.clean(p["tldr"]) for p in papers],
        "kw": [p["keywords"] for p in papers],
        "pdf": [p["pdf_link"] for p in papers],
        "forum": [p["forum_link"] for p in papers],
    }
    for key in ("page", "code", "slides", "poster"):  # not every conference publishes these
        values = [p.get(f"{key}_link", "") for p in papers]
        if any(values):
            details[key] = values
    return core, details


def main():
    with open(config.PAPERS_PATH) as f:
        papers = json.load(f)
    with open(config.LAYOUT_PATH) as f:
        layout = json.load(f)
    core, details = build(papers, layout, topic_names(getattr(config, "TOPIC_NAMES_PATH", "")))

    os.makedirs(config.SITE_DIR, exist_ok=True)
    for name, payload in (("data.json", core), ("details.json", details)):
        path = os.path.join(config.SITE_DIR, name)
        with open(path, "w") as f:
            json.dump(payload, f, separators=(",", ":"), ensure_ascii=False)
        print(f"wrote {path}: {os.path.getsize(path) / 1e6:.1f} MB")
    with open(TEMPLATE_PATH, encoding="utf-8") as f:
        page = render_index(f.read())
    path = os.path.join(config.SITE_DIR, "index.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(page)
    print(f"wrote {path}")
    if os.path.exists(PREVIEW_PATH):
        shutil.copyfile(PREVIEW_PATH, os.path.join(config.SITE_DIR, "preview.png"))


if __name__ == "__main__":
    main()
