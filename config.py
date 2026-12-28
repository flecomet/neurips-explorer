"""Settings shared by every pipeline script."""

NAME = "NeurIPS 2026"
SLUG = "neurips_2026"
YEAR = 2026

PAPERS_PATH = f"data/{SLUG}_papers.json"
EMBEDDINGS_PATH = f"data/{SLUG}_specter2.npy"
LAYOUT_PATH = f"data/{SLUG}_layout.json"
SITE_DIR = "site"
# Readable names for the generated topic labels, read by build_site.py.
TOPIC_NAMES_PATH = f"data/{SLUG}_topic_names.json"

# Values substituted into templates/index.html by build_site.py.
REPO_URL = "https://github.com/flecomet/neurips-explorer"
SOURCE_NAME = "neurips.cc"
SOURCE_URL = "https://neurips.cc/virtual/2026/papers.html"
STORAGE_PREFIX = "neurips-explorer"
CSV_NAME = "neurips2026-saved.csv"

# Track labels and venue ids verified against the virtual listing's sourceurl.
# Accepted OpenReview papers carry their venue id in `content.venueid`. Override with
# `python scrape.py --venue "Label=venue/id"` if needed.
VENUES = {
    "Main": "NeurIPS.cc/2026/Conference",
    "E&D": "NeurIPS.cc/2026/Evaluations_and_Datasets_Track",
    "Position": "NeurIPS.cc/2026/Position_Paper_Track",
}

# Listing sources outside the main tracks, and the label each one gets on the site.
OTHER_PROGRAMMES = {
    "mlrc-2026": "Reproducibility",
    "neurips2026-bridging-the-future": "Outreach",
}

OPENREVIEW_API = "https://api2.openreview.net"
OPENREVIEW_URL = "https://openreview.net"

# neurips.cc virtual site, the source of the published data. Its listing
# pages build their cards with JavaScript from two JSON files, which are read directly.
SITE_URL = "https://neurips.cc"
SITE_YEAR = 2026
SITE_PAPERS_JSON = f"{SITE_URL}/static/virtual/data/neurips-{SITE_YEAR}-orals-posters.json"
SITE_ABSTRACTS_JSON = f"{SITE_URL}/static/virtual/data/neurips-{SITE_YEAR}-abstracts.json"
SITE_LOCATIONS = ["Sydney", "Atlanta", "Paris"]
