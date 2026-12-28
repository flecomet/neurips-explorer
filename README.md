# NeurIPS 2026 Explorer

A 2D semantic map of the accepted NeurIPS 2026 papers, built from
[SPECTER2](https://huggingface.co/allenai/specter2) embeddings of titles and abstracts.
Nearby points are semantically similar papers, so a cluster is a topic.

**Live site: https://flecomet.github.io/neurips-explorer/**

Derived from [flecomet/cvpr-explorer](https://github.com/flecomet/cvpr-explorer). See
[Credits](#credits).

[![NeurIPS 2026 Explorer showing the full map with topic names and the topic list](docs/img/map.png)](https://flecomet.github.io/neurips-explorer/)

![Typing "diffusion" dims nonmatching papers while matching papers remain highlighted](docs/img/demo.gif)

## Data

The site covers 9,110 distinct paper titles from the NeurIPS 2026 virtual site, with their camera-ready
titles and abstracts. This is source coverage, not an independently verified acceptance total.

| Field | Papers |
|-------|-------:|
| Author accounts and institutions | 9,110 |
| OpenReview page and PDF link | 9,068 |
| Research area | 8,523 |
| Poster image | 4,734 |
| Code or project page | 3,441 |
| Slides | 1,415 |

`scrape_site.py` reads the two JSON files behind the neurips.cc listing pages
(`/static/virtual/data/neurips-2026-orals-posters.json` and `...-abstracts.json`). Papers absent from
the listing are looked up on their own pages. A paper renamed for its camera-ready version keeps its
identifier, and earlier identifiers become aliases, so saved papers and shared links still open. Nine
papers of the October dataset are no longer listed and were removed.
[The refresh provenance](docs/data-refresh-2026-12-28.json) records the source hashes, the coverage and
the removed papers.

OpenReview answers scripts with a human-verification page, so its links come from the neurips.cc listing
and were not opened automatically. `scrape.py` reads OpenReview directly where that check does not apply.

## Features

- Map of all papers with topic names drawn on it; more names appear as you zoom in.
- Filter papers by location, presentation type, track, and research area. Choose one or more options in
  each filter to refine a search or an open topic; lists and counts follow the filters.
  Track choices are Main, E&D (Evaluations & Datasets), Position, Journal, Reproducibility (the
  Machine Learning Reproducibility Challenge) and Outreach (the Bridging the Future posters).
  Main has five submission contribution types: General, Theory, Use-Inspired,
  Concept & Feasibility, and Negative Results, as described in the
  [2026 Main Track Handbook](https://neurips.cc/Conferences/2026/MainTrackHandbook#contribution-type).
  The public listing does not provide each paper's contribution type, so filtering by these types is
  not available.
- Topics list: click a topic to zoom to it and list its papers.
- Search over titles, authors, institutions, keywords, TL;DR and abstracts. Every word must appear at the
  start of a word, in any order; quotes keep words together, and accents do not matter. Results are
  listed with title matches first, then orals and spotlights. On the map, matches grow and the rest dim.
- Author search: choose Authors to preview papers by partial name, then select suggestions to build a manual group.
  Suggestions distinguish NeurIPS accounts using their institution and account identifier.
  Rounded author buttons in paper details select that account when an identifier is available. Results count shared papers once, show topic counts,
  and offer Fit matching papers without changing the viewport automatically.
- Paper panel: abstract with typeset formulas, links to the PDF, OpenReview, code, slides, poster and
  conference page, and the six most similar papers.
- Save papers to a list kept in the browser (localStorage), export as CSV or Markdown.
- Shareable URLs: `?p=<paper id>`, `?q=<search>`, `?c=<topic>`, `?location=Atlanta&location=Paris&presentation=oral`,
  `?track=Position&area=Theory`,
  and `?scope=authors&author-id=neurips:149508`. Name-only selections use `author-id=name:<normalized name>`.
  Legacy `author=<name>` links select every account and unverified name group with that full name.
  Author selections persist when opening or saving papers.
- The browser's Back button steps through the papers, topics and authors you opened.
- Light and dark themes, keyboard shortcuts (`/` search, `Esc` clear). On a phone the map and the panel
  share the screen.
- Fast start: the map (`data.json`, a few hundred KB gzipped) loads first, abstracts
  (`details.json`) load afterwards.

## Reading the map

Each point is one paper. Position comes from the title and abstract: papers with similar text
land close together. Colours mark topics, and topic names are drawn on the map. Papers that fit
no topic share one neutral colour and are listed as "Between topics".

Clicking a point opens the paper panel, shown here.

<img src="docs/img/panel.png" alt="Paper panel with the title, presentation type, location, authors, action buttons and abstract of a selected paper" width="300">

Author groups are assembled manually. Author identities and institutions come from the public NeurIPS
listing, and publications are grouped by NeurIPS account identifier, so accounts sharing a name stay
separate. An account identifier identifies a NeurIPS account; one person may have several accounts.

Track labels come from the listing's `sourceurl`, which identifies the OpenReview submission venue, a
journal track spreadsheet or a smaller programme. Of the 9,110 papers, 7,894 are Main, 970 E&D,
137 Position, 87 Journal, 16 Reproducibility and 6 Outreach.

Distances are approximate. UMAP, the 2D projection method, preserves local neighbourhoods
better than global distances. Read "these two papers are close" as meaningful, and "this topic
is twice as far away as that one" as unreliable.

## Largest topics

The pipeline finds 54 topics. A further 3,421 of the 9,110 papers (38%) belong to none of them.

| Papers | Topic | Generated label |
|-------:|-------|-----------------|
| 408 | Reinforcement learning | marl · multi agent · critic |
| 395 | 3D scenes & rendering | 3d · scene · camera |
| 331 | Molecules, proteins & genes | protein · molecular · gene |
| 242 | Statistics & optimization theory | conformal · convex · bilevel |
| 241 | LLM reasoning | thinking · cot · math |
| 227 | Image generation | image generation · pixel · text image |
| 186 | Robot learning | vla · robot · language action |
| 183 | Graph neural networks | node · gnns · graph neural |

Labels are generated from the paper text. The readable names in `data/neurips_2026_topic_names.json`
were written by a language model from each topic's label, its research areas and five of its titles.
Each name is tied to one label, so after a new layout a topic without a matching name shows its label.
A test fails until the names file covers the new topics.

## How it works

The pipeline is offline and the site is static (no backend, no API keys at serve time).

| Step | Script | Output |
|------|--------|--------|
| Fetch accepted papers from neurips.cc (or OpenReview) | `scrape_site.py` (`scrape.py`) | `data/neurips_2026_papers.json` |
| Embed title + abstract with SPECTER2 | `embed.py` | `data/neurips_2026_specter2.npy` (float16) |
| UMAP to 2D, HDBSCAN clusters, TF-IDF topic names, nearest neighbours | `layout.py` | `data/neurips_2026_layout.json` |
| Merge into the site payload | `build_site.py` | `site/data.json`, `site/details.json` |

`layout.py` runs UMAP on the cosine-normalised embeddings, then HDBSCAN, a density-based
clustering method, on the 2D coordinates. Topic names use TF-IDF: terms score high when they
are frequent in one topic and rare in the others.

`tex.py` turns the LaTeX of titles and abstracts into readable text and leaves formulas for the browser.

`templates/index.html` is the page template. `build_site.py` writes it to `site/index.html`,
which renders the payload client-side with plotly.js and typesets formulas with KaTeX.

## Setup

1. Create the GitHub repository (public: GitHub Pages is free only for public repositories),
   push this code to `main`.
2. Settings, Pages, Source: **GitHub Actions**.
3. When `data/neurips_2026_layout.json` is present, run **Deploy site to GitHub Pages** in the
   Actions tab. To generate or refresh the data, run **Refresh data** with source `neurips.cc`.
   It runs the whole pipeline on a GitHub runner, commits `data/`, and starts the Pages
   deployment. Embedding on a CPU takes tens of minutes. The **Probe neurips.cc** step prints
   what the site returned; if scraping fails, that output shows what the parser needs to change.
4. Other sources: `committed` uses `data/neurips_2026_papers.json` as it is in the repository.
   `openreview` does not work from GitHub runners (human-verification challenge). The venue ids are in
   [`config.py`](config.py).

## Run locally

When paper metadata, text vectors, and layout are already regenerated together, merging them
to `main` starts the Pages deployment. No new scrape or Refresh data run is required.

To view the committed paper data and map layout, build the browser payloads and serve them:

```shell
python build_site.py
python -m http.server --directory site 8000
```

Open http://localhost:8000/. Opening `site/index.html` directly as a local file prevents the
browser from fetching the paper data. `site/data.json` and `site/details.json` are generated
files and are rebuilt after cloning or updating the repository.

To add author identifiers to existing paper metadata, download the public NeurIPS listing JSON and use it as a
local snapshot. This updates author metadata while preserving paper order, titles, abstracts, embeddings, and map
layout. Rebuild the site afterwards; the embedding and layout stages do not need to run.

```shell
python scrape_site.py --enrich-authors /path/to/neurips-2026-orals-posters.json
python build_site.py
```

Track enrichment also works from downloaded listing JSON files. Multiple snapshots improve coverage when the
live listing omits previously published papers. Only track metadata changes; paper order and map layout remain
unchanged. A repeated `--enrich-tracks` combines snapshots before checking for conflicting assignments.

```shell
python scrape_site.py --enrich-tracks /path/to/listing.json --enrich-tracks /path/to/earlier-listing.json
python build_site.py
```

To regenerate the paper data, embeddings, and layout:

```shell
pip install -r requirements-pipeline.txt
python scrape_site.py   # neurips.cc; for OpenReview: python scrape.py
python embed.py         # GPU recommended, CPU works
python layout.py        # --min-cluster-size 25 --n-neighbors 15
python build_site.py
python -m http.server -d site 8000   # http://localhost:8000
```

Tests:

```shell
pip install -r requirements-dev.txt
python -m playwright install chromium
python -m pytest
```

`tests/test_browser.py` opens the built site in Chromium at five screen sizes and in both themes. It checks
the layout, text contrast, overlapping topic names, leftover LaTeX, search, filters, navigation, shared
links and saved papers. Without Chromium these tests are skipped locally and fail in CI.

## Notes

- `layout.py` is deterministic for fixed inputs (UMAP `random_state=42`) so reruns keep the map
  stable. Changing the embeddings or paper set changes the map.
- Papers can end up between topics at `--min-cluster-size 25`. Lower it for
  more, smaller topics.
- Saved papers never leave the browser.

## Shared template

This repository is the template source for the sister explorers, currently
[cvpr-explorer](https://github.com/flecomet/cvpr-explorer). The files listed in `SHARED` in
`sync_template.py` read every conference-specific value from `config.py`, and
`build_site.py` renders `templates/index.html` into `site/index.html`. Edit shared files
here, then copy them across:

    python sync_template.py ../cvpr-explorer --test    # run its tests with these files
    python sync_template.py ../cvpr-explorer --check   # list differing files
    python sync_template.py ../cvpr-explorer           # copy them
    python sync_template.py ../cvpr-explorer --commit  # copy and commit in a clean checkout

The "Sister explorers" workflow tests both repositories on pushes and pull requests.
After successful checks on `main`, it copies the shared files to the sister repository,
commits changes, and pushes its `main` branch. Manual workflow runs on `main` also sync.
Conference data, configuration, and README files remain specific to each repository.
The commit uses the source commit's author identity, and creates no commit when files match.

Automatic synchronization requires a repository Actions secret named `SISTER_SYNC_TOKEN`
in this repository. Use a fine-grained GitHub personal access token restricted to
`flecomet/cvpr-explorer`, with Contents and Workflows read and write permissions.
Workflows permission is required because the shared files include workflow definitions.
The token also lets the sister push trigger its tests and Pages deployment.
Without this secret, the sync job fails with a setup message; compatibility tests still run.
Sister branch protection must permit the token owner to push to `main`.

## Credits

Derived from [flecomet/cvpr-explorer](https://github.com/flecomet/cvpr-explorer), itself a fork
of [dataplayer12/cvpr-explorer](https://github.com/dataplayer12/cvpr-explorer). The original
idea and design are by [@dataplayer12](https://github.com/dataplayer12). Same licence as
upstream, see [LICENSE](LICENSE).
