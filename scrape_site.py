"""Read the accepted NeurIPS 2026 papers from the neurips.cc virtual site.

Writes data/neurips_2026_papers.json in the same format as scrape.py (OpenReview). The site's
listing pages are rendered by JavaScript from two JSON files (papers and abstracts), which this
script downloads directly. Fields the site does not provide (keywords, TL;DR) stay empty. The JSON layout was not known when this was written, so field names are
looked up from lists of likely candidates and the structure is printed on every run.

    python scrape_site.py           # full scrape
    python scrape_site.py --probe   # print the structure of the JSON files and one paper page
"""
import argparse
import html
import json
import os
import re
import sys
import time
import unicodedata
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import parse_qs, urljoin, urlparse

import requests
from bs4 import BeautifulSoup

import config

MAX_WORKERS = 8
MAX_RETRIES = 4
USER_AGENT = "neurips-explorer (+https://github.com/flecomet/neurips-explorer)"
# Presentation types in increasing rank; a paper listed twice keeps the highest.
RANK = {"poster": 0, "spotlight": 1, "oral": 2}
MAX_MISSING_ABSTRACTS = 0.02
MIN_ABSTRACT_CHARS = 150
# Largest id jump still treated as one run of paper ids (ids between runs belong to other events).
ID_RUN_GAP = 500

ID_KEYS = ["id", "eventmedia_id", "event_id", "uid"]
TITLE_KEYS = ["name", "title"]
AUTHOR_KEYS = ["authors", "author", "speakers"]
ABSTRACT_KEYS = ["abstract", "description"]
TYPE_KEYS = ["eventtype", "event_type", "type"]
DECISION_KEYS = ["decision"]
URL_KEYS = ["virtualsite_url", "url", "paper_url", "sourceurl"]
# Fields that may name the location, tried in this order (titles are not searched: a paper
# can mention Paris without being presented there).
MERGED_FIELDS = ("site", "authors", "abstract", "track", "area", "forum", "code", "slides", "poster")
LOCATION_KEYS = ["location", "loc", "site", "session", "session_name", "room_name", "room", "venue"]


def clean(text):
    return " ".join(html.unescape(str(text)).split())


def first(rec, keys):
    for k in keys:
        v = rec.get(k)
        if v not in (None, "", [], {}):
            return v
    return ""


def find_records(data):
    """The list of paper-like dicts in a JSON document of unknown shape."""
    if isinstance(data, list):
        return [r for r in data if isinstance(r, dict)]
    if isinstance(data, dict):
        for key in ("results", "papers", "events", "items", "data"):
            if isinstance(data.get(key), list):
                return find_records(data[key])
        lists = [v for v in data.values() if isinstance(v, list) and v and isinstance(v[0], dict)]
        if lists:
            return max(lists, key=len)
        vals = list(data.values())
        if vals and all(isinstance(v, dict) for v in vals):
            return [dict(v, id=v.get("id", k)) for k, v in data.items()]
    return []


def abstract_map(data):
    """id -> abstract, from a file that is either {id: text} or a list of records."""
    if isinstance(data, dict) and data and all(isinstance(v, str) for v in data.values()):
        return {str(k): v for k, v in data.items()}
    out = {}
    for rec in find_records(data):
        text, rid = first(rec, ABSTRACT_KEYS), first(rec, ID_KEYS)
        if text and rid != "":
            out[str(rid)] = clean(text)
    return out


def author_names(value):
    if isinstance(value, str):
        return clean(value)
    names = []
    for a in value or []:
        if isinstance(a, dict):
            a = first(a, ["fullname", "full_name", "name", "author"])
        if a:
            names.append(clean(a))
    return ", ".join(names)


def identity_text(value):
    text = html.unescape(html.unescape(str(value or "")))
    return unicodedata.normalize("NFC", clean(text))


def author_details(value):
    if not isinstance(value, list):
        return []
    out = []
    for author in value:
        if not isinstance(author, dict):
            return []
        name = identity_text(first(author, ["fullname", "full_name", "name", "author"]))
        if not name:
            continue
        rid = author.get("id")
        aid = f"neurips:{int(rid)}" if not isinstance(rid, bool) and str(rid).isdigit() and int(rid) > 0 else None
        out.append({"id": aid, "name": name, "institution": identity_text(author.get("institution"))})
    return out if any(a["id"] for a in out) else []


def enrich_authors(papers, records):
    """Attach identities only when the title and complete ordered author list agree."""
    by_title = defaultdict(list)
    for record in records:
        details = author_details(first(record, AUTHOR_KEYS))
        if details:
            by_title[identity_text(first(record, TITLE_KEYS)).lower()].append(details)
    out = []
    for paper in papers:
        enriched = dict(paper)
        candidates = by_title.get(identity_text(paper["title"]).lower(), [])
        signatures = {tuple((a["id"], a["name"].lower()) for a in authors) for authors in candidates}
        names = [identity_text(n).lower() for n in paper["authors"].split(",") if n.strip()]
        if len(signatures) == 1 and names == [a["name"].lower() for a in candidates[0]]:
            enriched["author_details"] = candidates[0]
        out.append(enriched)
    return out


def web_url(value):
    """A usable http(s) address from an author-supplied field, or ""."""
    url = re.sub(r"\s*([/:.?=&])\s*", r"\1", str(value or "").strip())
    if re.match(r"[\w-]+(\.[\w-]+)+/", url) or re.fullmatch(r"[\w-]+(\.[\w-]+)+", url):
        url = "https://" + url
    return url if re.fullmatch(r"https?://[\w-]+(\.[\w-]+)+(:\d+)?([/?#]\S*)?", url) else ""


def links(rec):
    """Released material of a paper: OpenReview page, code or project page, slides and poster."""
    def openreview(url):
        found = re.match(r"https?://openreview\.net/(?:forum|pdf)\?id=([\w-]+)", url)
        return f"{config.OPENREVIEW_URL}/forum?id={found.group(1)}" if found else ""

    def media(kind):
        for m in rec.get("eventmedia") or []:
            path = m.get("uri") or m.get("file")
            if m.get("type") == kind and m.get("visible") and path:
                return urljoin(config.SITE_URL, path)
        return ""

    own = web_url(rec.get("url"))
    return {
        "forum": openreview(web_url(rec.get("paper_url"))) or openreview(own),
        "code": "" if openreview(own) or "neurips.cc/" in own else own,
        "slides": media("PDF"),
        "poster": media("Poster"),
    }


def track(rec):
    source = str(rec.get("sourceurl") or "")
    if source in config.OTHER_PROGRAMMES:
        return config.OTHER_PROGRAMMES[source]
    if re.fullmatch(rf"journal-track/NeurIPS_{config.SITE_YEAR}-Posters_(TMLR|JMLR|AoS)\.xlsx", source):
        return "Journal"
    url = urlparse(source)
    if url.hostname == "openreview.net" and url.path == "/group":
        venues = parse_qs(url.query).get("id", [])
        for label, venue in config.VENUES.items():
            if venues == [venue]:
                return label
    return ""


def enrich_tracks(papers, records):
    """Match a title plus its event identifier or complete author list; reject conflicting tracks."""
    by_title = defaultdict(list)
    for record in records:
        label = track(record)
        if label:
            by_title[identity_text(first(record, TITLE_KEYS)).lower()].append((record, label))
    out = []
    for paper in papers:
        enriched = dict(paper)
        ids = {paper["id"], *paper.get("aliases", [])}
        authors = identity_text(paper.get("authors")).lower()
        labels = {
            label for record, label in by_title.get(identity_text(paper["title"]).lower(), [])
            if (f"nc{first(record, ID_KEYS)}" in ids
                or (authors and authors == identity_text(author_names(first(record, AUTHOR_KEYS))).lower()))
        }
        if labels:
            enriched["track"] = next(iter(labels)) if len(labels) == 1 else ""
        out.append(enriched)
    return out


def presentation(rec):
    """'oral' | 'spotlight' | 'poster' | 'other' from the event type and decision text."""
    text = f"{first(rec, TYPE_KEYS)} {first(rec, DECISION_KEYS)}".lower()
    for kind in ("oral", "spotlight", "poster"):
        if kind in text:
            return kind
    return "other"


def location(rec):
    for key in LOCATION_KEYS:
        value = str(rec.get(key) or "")
        for name in config.SITE_LOCATIONS:
            if re.search(rf"\b{name}\b", value, re.I):
                return name
    return ""


def event_url(rec, kind):
    url = str(first(rec, URL_KEYS))
    if url.startswith("/virtual/") or "neurips.cc" in url:
        return urljoin(config.SITE_URL, url)
    return f"{config.SITE_URL}/virtual/{config.SITE_YEAR}/{kind if kind in RANK else 'poster'}/{first(rec, ID_KEYS)}"


def parse_events(records, abstracts):
    """Papers JSON records -> [{id, title, authors, abstract, kind, site, url}], one per paper.
    Non-paper events (talks, workshops) are dropped; a paper listed as both an oral and a poster
    keeps the highest presentation."""
    best = {}
    for rec in records:
        title, rid = clean(first(rec, TITLE_KEYS)), first(rec, ID_KEYS)
        kind = presentation(rec)
        has_type = first(rec, TYPE_KEYS) or first(rec, DECISION_KEYS)
        if not title or rid == "" or (has_type and kind == "other"):
            continue
        cand = {
            "id": str(rid),
            "title": title,
            "authors": author_names(first(rec, AUTHOR_KEYS)),
            "abstract": clean(first(rec, ABSTRACT_KEYS) or abstracts.get(str(rid), "")),
            "kind": kind if has_type else "poster",
            "site": location(rec),
            "url": event_url(rec, kind),
            "track": track(rec),
            "area": clean(rec.get("topic") or "").replace("->", " > "),
            **links(rec),
        }
        details = author_details(first(rec, AUTHOR_KEYS))
        if details:
            cand["author_details"] = details
        key = title_key(title)
        old = best.get(key)
        if old is None or RANK.get(cand["kind"], -1) > RANK.get(old["kind"], -1):
            for field in MERGED_FIELDS:  # keep what the other event knew
                cand[field] = cand[field] or (old or {}).get(field, "")
            if old and not cand.get("author_details") and cand["authors"] == old["authors"] and old.get("author_details"):
                cand["author_details"] = old["author_details"]
            best[key] = cand
        else:
            for field in MERGED_FIELDS:
                old[field] = old[field] or cand[field]
            if not old.get("author_details") and old["authors"] == cand["authors"] and details:
                old["author_details"] = details
    return list(best.values())


# Room names on paper pages that carry no city, mapped as the listing JSON maps them.
ROOM_SITES = {"Hall 1-4": "Sydney", "Hall C1": "Atlanta", "Paris Poster Hall": "Paris"}

ABSTRACT_SELECTORS = [
    ".abstract-text-inner", "#abstractExample", ".abstract-text", ".abstract-content", ".abstract",
]


def extract_abstract(html):
    """Abstract text from a paper page, or "" ('.abstract-text-inner' on the real site)."""
    soup = BeautifulSoup(html, "html.parser")
    for sel in ABSTRACT_SELECTORS:
        node = soup.select_one(sel)
        if node is not None:
            text = re.sub(r"^abstract\s*:?\s*", "", clean(node.get_text(" ")), flags=re.I)
            if len(text) >= MIN_ABSTRACT_CHARS:
                return text
    return ""


def parse_paper_page(html):
    """{title, authors, kind, site} from a paper page's hero card, or {} if the page is not a paper.
    The listing JSON omits some accepted papers that still have an abstract and a page, so these
    pages are the only source for them."""
    card = BeautifulSoup(html, "html.parser").select_one(".hero-card")
    h1 = card.find("h1") if card else None
    if h1 is None or not clean(h1.get_text(" ")):
        return {}
    names = h1.find_next_sibling()
    authors = [clean(a) for a in (names.get_text(" ") if names else "").split("⋅") if clean(a)]
    kind = next((k for k in ("oral", "spotlight", "poster") if k in card.get("class", [])), "")
    if not kind:  # talks, workshops and other events have no presentation type
        return {}
    text = clean(card.get_text(" "))
    after = re.search(r"presentation:\s*(.*)", text, re.I)
    return {
        "title": clean(h1.get_text(" ")),
        "authors": ", ".join(authors),
        "kind": kind,
        "site": (location({"session": after.group(1)[:80]}) if after else "")
        or next((site for room, site in ROOM_SITES.items() if room in text), ""),
    }


def fetch_unlisted(session, rids, listed_titles, abstracts):
    """Papers that have an abstract but no listing record, read from their paper pages.
    A page whose title is already listed is skipped (the same paper under another id)."""
    def work(rid):
        try:
            html = get(session, f"{config.SITE_URL}/virtual/{config.SITE_YEAR}/poster/{rid}")
        except requests.RequestException:
            return None
        info = parse_paper_page(html)
        if not info or title_key(info["title"]) in listed_titles:
            return None
        info.update(id=rid, url=f"{config.SITE_URL}/virtual/{config.SITE_YEAR}/poster/{rid}",
                    abstract=clean(abstracts.get(rid, "")) or extract_abstract(html))
        return info

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        return [p for p in pool.map(work, rids) if p]


def id_gaps(ids, max_jump=ID_RUN_GAP):
    """Unused integer ids between consecutive known ids that are at most max_jump apart. Accepted
    papers come in runs of nearby ids, so a hole inside a run may hold a paper the listings omit."""
    known = sorted(int(i) for i in ids)
    return [str(i) for a, b in zip(known, known[1:]) if 1 < b - a <= max_jump for i in range(a + 1, b)]


def title_key(title):
    return re.sub(r"\W+", " ", title).strip().lower()


def get(session, url, as_json=False):
    delay = 2.0
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            resp = session.get(url, timeout=120)
            if resp.status_code == 429 or resp.status_code >= 500:
                raise requests.HTTPError(f"HTTP {resp.status_code}")
            resp.raise_for_status()
            return resp.json() if as_json else resp.text
        except requests.RequestException as exc:
            # A 4xx other than 429 is a real answer (e.g. no page for this id): do not retry it.
            status = getattr(exc.response, "status_code", None)
            is_client_error = status is not None and 400 <= status < 500 and status != 429
            if attempt == MAX_RETRIES or is_client_error:
                raise
            print(f"  {url}: {exc}; retry {attempt}/{MAX_RETRIES - 1} in {delay:.0f}s")
            time.sleep(delay)
            delay *= 2


def describe(name, data):
    """Print the layout of a JSON document, so a mismatch with the parser is visible."""
    recs = find_records(data)
    print(f"{name}: {type(data).__name__}"
          + (f", top-level keys {list(data)[:12]}" if isinstance(data, dict) else "")
          + f", {len(recs)} records")
    if recs:
        print("  fields (records having each):", dict(Counter(k for r in recs for k in r).most_common(30)))
        print("  first record:", json.dumps(recs[0], ensure_ascii=False)[:900])
    elif isinstance(data, dict):
        k = next(iter(data), None)
        print("  first entry:", json.dumps({k: data.get(k)}, ensure_ascii=False)[:500])


def probe(session):
    """Print what the site returns, to adapt the parser without guessing."""
    papers = get(session, config.SITE_PAPERS_JSON, as_json=True)
    describe("papers json", papers)
    try:
        describe("abstracts json", get(session, config.SITE_ABSTRACTS_JSON, as_json=True))
    except requests.RequestException as exc:
        print("abstracts json:", exc)
    parsed = parse_events(find_records(papers), {})
    print(f"parse_events: {len(parsed)} papers;",
          "kinds", dict(Counter(p["kind"] for p in parsed)),
          "| sites", dict(Counter(p["site"] for p in parsed)),
          "| with abstract", sum(bool(p["abstract"]) for p in parsed),
          "| with authors", sum(bool(p["authors"]) for p in parsed))
    if parsed:
        print("  sample:", json.dumps(parsed[0], ensure_ascii=False)[:500])
        page = get(session, parsed[0]["url"])
        print(f"paper page {parsed[0]['url']}: abstract found: {bool(extract_abstract(page))}")


def to_paper(p, abstract):
    paper = {
        "id": f"nc{p['id']}",
        "title": p["title"],
        "authors": p["authors"],
        "abstract": abstract,
        "pdf_link": p.get("forum", "").replace("/forum?", "/pdf?"),
        "forum_link": p.get("forum") or p["url"],
        "page_link": p["url"],
        "code_link": p.get("code", ""),
        "slides_link": p.get("slides", ""),
        "poster_link": p.get("poster", ""),
        "keywords": [],
        "tldr": "",
        "area": p.get("area", ""),
        "decision": p["kind"],
        "track": p.get("track", ""),
        "site": p["site"],
    }
    if p.get("author_details"):
        paper["author_details"] = p["author_details"]
    return paper


def keep_previous(papers, path, session=None):
    """Keep old identifiers as aliases and recover missing titles only from verified pages."""
    try:
        with open(path) as f:
            previous = json.load(f)
    except (OSError, ValueError):
        return papers
    out = list(papers)
    by_title = {title_key(p["title"]): p for p in out}
    by_id = {p["id"]: p for p in out}
    missing = []
    merged = 0

    def merge_aliases(target, old):
        aliases = set(target.get("aliases", [])) | set(old.get("aliases", [])) | {old["id"]}
        aliases.discard(target["id"])
        if aliases:
            target["aliases"] = sorted(aliases)
        if (old.get("track") and not target.get("track")
                and identity_text(target["title"]).lower() == identity_text(old["title"]).lower()):
            target["track"] = old["track"]
        if (old.get("author_details") and not target.get("author_details")
                and identity_text(target.get("authors")).lower() == identity_text(old.get("authors")).lower()):
            target["author_details"] = old["author_details"]

    for old in previous:
        target = by_title.get(title_key(old["title"]))
        if target is not None:
            merge_aliases(target, old)
            merged += 1
            continue
        # A camera-ready version can change the title but keeps the event identifier.
        target = next((by_id[i] for i in [old["id"], *old.get("aliases", [])] if i in by_id), None)
        if target is not None:
            merge_aliases(target, old)
            merged += 1
        else:
            missing.append(old)

    kept = 0
    if session is not None and missing:
        candidates = {p["id"][2:]: p for p in missing
                      if p["id"].startswith("nc") and p["id"][2:].isdigit()}
        print(f"verifying {len(candidates)} previous paper pages missing from this scrape...")
        found = fetch_unlisted(session, sorted(candidates), set(by_title), {})
        for info in found:
            old = candidates[info["id"]]
            key = title_key(info["title"])
            if key != title_key(old["title"]) or not info["abstract"]:
                continue
            target = by_title.get(key)
            if target is not None:
                merge_aliases(target, old)
                merged += 1
                continue
            target = to_paper(info, info["abstract"])
            merge_aliases(target, old)
            by_title[key] = target
            out.append(target)
            kept += 1

    print(f"matched {merged} previous records to current titles; verified {kept} additional papers; "
          f"excluded {len(previous) - merged - kept} unverified previous records")
    return sorted(out, key=lambda p: p["id"])


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--probe", action="store_true", help="inspect the site and exit")
    mode.add_argument("--enrich-authors", metavar="SNAPSHOT", help="add author identities from a local listing JSON without fetching pages")
    mode.add_argument("--enrich-tracks", action="append", metavar="SNAPSHOT", help="add tracks from local listing JSON; repeat for multiple snapshots, without fetching pages")
    args = ap.parse_args()

    if args.enrich_tracks:
        with open(config.PAPERS_PATH) as f:
            papers = json.load(f)
        records = []
        for path in args.enrich_tracks:
            with open(path) as f:
                records.extend(find_records(json.load(f)))
        enriched = enrich_tracks(papers, records)
        with open(config.PAPERS_PATH, "w") as f:
            json.dump(enriched, f, ensure_ascii=False)
        print("tracks:", dict(Counter(p.get("track") or "Unknown" for p in enriched)))
        return

    if args.enrich_authors:
        with open(config.PAPERS_PATH) as f:
            papers = json.load(f)
        with open(args.enrich_authors) as f:
            records = find_records(json.load(f))
        enriched = enrich_authors(papers, records)
        with open(config.PAPERS_PATH, "w") as f:
            json.dump(enriched, f, ensure_ascii=False)
        print(f"author identities available for {sum(bool(p.get('author_details')) for p in enriched)}/{len(enriched)} papers")
        return

    session = requests.Session()
    session.headers["User-Agent"] = USER_AGENT
    if args.probe:
        probe(session)
        return

    raw = get(session, config.SITE_PAPERS_JSON, as_json=True)
    describe("papers json", raw)
    try:
        abstracts = abstract_map(get(session, config.SITE_ABSTRACTS_JSON, as_json=True))
    except requests.RequestException as exc:
        print("abstracts json unavailable:", exc)
        abstracts = {}
    print(f"{len(abstracts)} abstracts in the abstracts file")

    papers = parse_events(find_records(raw), abstracts)
    if not papers:
        sys.exit("No papers recognised in the papers JSON. The structure printed above shows why.")
    print(f"{len(papers)} papers;", dict(Counter(p["kind"] for p in papers)),
          "| sites", dict(Counter(p["site"] for p in papers)))

    # Papers missing from the listing JSON: those with an abstract, plus unused ids inside runs of
    # paper ids (the listing and abstracts files both omit some papers).
    listed_ids = {p["id"] for p in papers}
    listed_titles = {title_key(p["title"]) for p in papers}
    unlisted = sorted(set(rid for rid in abstracts if rid not in listed_ids) | set(id_gaps(listed_ids | set(abstracts))))
    if unlisted:
        print(f"checking {len(unlisted)} ids missing from the listing JSON...")
        found = fetch_unlisted(session, unlisted, listed_titles, abstracts)
        before = len(papers)
        for p in found:
            if title_key(p["title"]) not in listed_titles:
                listed_titles.add(title_key(p["title"]))
                papers.append(p)
        print(f"  {len(found)} paper pages; added {len(papers) - before} unique titles; now {len(papers)} papers;",
              dict(Counter(p["kind"] for p in papers)))

    # Abstracts missing from both JSON files come from the paper page.
    todo = [p for p in papers if not p["abstract"]]
    if todo:
        print(f"fetching {len(todo)} abstracts from paper pages...")

        def work(p):
            try:
                return extract_abstract(get(session, p["url"]))
            except requests.RequestException:
                return ""

        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
            for p, text in zip(todo, pool.map(work, todo)):
                p["abstract"] = text

    missing = [p["url"] for p in papers if not p["abstract"]]
    if len(missing) > MAX_MISSING_ABSTRACTS * len(papers):
        sys.exit(f"{len(missing)}/{len(papers)} papers have no abstract, e.g. {missing[:3]}")
    if missing:
        print(f"skipped {len(missing)} papers without an abstract: {missing[:5]}")

    out = sorted((to_paper(p, p["abstract"]) for p in papers if p["abstract"]), key=lambda p: p["id"])
    os.makedirs(os.path.dirname(config.PAPERS_PATH), exist_ok=True)
    out = keep_previous(out, config.PAPERS_PATH, session=session)
    with open(config.PAPERS_PATH, "w") as f:
        json.dump(out, f, ensure_ascii=False)
    print(f"Wrote {len(out)} papers to {config.PAPERS_PATH}")


if __name__ == "__main__":
    main()
