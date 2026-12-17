#!/usr/bin/env python3
"""Rebuild index.html from template.html, data/news.json and the paper list.

Papers come from the NASA ADS API when ADS_TOKEN is set (the GitHub Action
sets it from a repository secret). Without a token the last saved list in
data/pubs.json is used, so the site still builds.

Usage:
  python3 build.py                 # fetch from ADS if ADS_TOKEN is set
  python3 build.py --pubs FILE     # use a saved list instead (for testing)
"""
import datetime as dt
import html
import json
import os
import re
import sys
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
ADS_URL = "https://api.adsabs.harvard.edu/v1/search/query"
FIELDS = ("bibcode,title,author,year,pubdate,pub,volume,page,doi,identifier,"
          "doctype,author_count,citation_count,orcid_pub,orcid_user,orcid_other")
DOCTYPES = {"article", "eprint"}


def load(name, default=None):
    path = os.path.join(DATA, name)
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def fetch_ads(cfg, token):
    params = {"q": cfg["ads_query"], "fl": FIELDS, "rows": 2000,
              "sort": "date desc"}
    req = urllib.request.Request(ADS_URL + "?" + urllib.parse.urlencode(params),
                                 headers={"Authorization": "Bearer " + token})
    with urllib.request.urlopen(req, timeout=60) as r:
        docs = json.load(r)["response"]["docs"]
    return [d for d in docs if d.get("doctype", "article") in DOCTYPES]


def my_position(doc, orcid):
    """1-based position of the site owner in the author list, or None."""
    authors = doc.get("author", [])
    for key in ("orcid_pub", "orcid_user", "orcid_other"):
        for i, o in enumerate(doc.get(key, []) or []):
            if o == orcid:
                return i + 1
    for i, a in enumerate(authors):
        if re.match(r"^Kim,\s*A(lex|\.|\s|$)", a):
            return i + 1
    return None


def arxiv_id(doc):
    for ident in doc.get("identifier", []) or []:
        m = re.match(r"^arXiv:(\S+)$", ident)
        if m:
            return m.group(1)
    return None


def link(doc):
    if doc.get("bibcode"):
        return "https://ui.adsabs.harvard.edu/abs/" + urllib.parse.quote(doc["bibcode"])
    if doc.get("doi"):
        return "https://doi.org/" + doc["doi"][0]
    if arxiv_id(doc):
        return "https://arxiv.org/abs/" + arxiv_id(doc)
    return None


def short_authors(doc, pos):
    authors = doc.get("author", [])
    n = doc.get("author_count") or len(authors)
    shown = []
    for i, a in enumerate(authors[:3]):
        last = a.split(",")[0]
        shown.append(f"<b>{html.escape(last)}</b>" if i + 1 == pos else html.escape(last))
    text = ", ".join(shown)
    if n > 3:
        text += " et al."
        if pos and pos > 3:
            text += f" (incl. <b>Kim</b>)"
    return text


def venue(doc):
    pub = doc.get("pub", "")
    if pub == "arXiv e-prints" and arxiv_id(doc):
        return "arXiv:" + arxiv_id(doc)
    bits = [pub]
    if doc.get("volume"):
        bits.append(doc["volume"])
    if doc.get("page"):
        bits.append(str(doc["page"][0]))
    return " ".join(b for b in bits if b)


def paper_li(doc, pos):
    title = html.escape((doc.get("title") or ["(untitled)"])[0])
    url = link(doc)
    t = f'<a href="{html.escape(url)}">{title}</a>' if url else title
    extra = ""
    if arxiv_id(doc) and doc.get("pub") != "arXiv e-prints":
        a = html.escape(arxiv_id(doc))
        extra = f' · <a href="https://arxiv.org/abs/{a}">arXiv</a>'
    return (f'<li><span class="pt">{t}</span>'
            f'<span class="pm">{short_authors(doc, pos)} · {html.escape(venue(doc))}'
            f' · {html.escape(str(doc.get("year", "")))}{extra}</span></li>')


def render(cfg, docs, news, today):
    orcid = cfg["orcid"]
    excl = set(cfg.get("exclude_bibcodes", []))
    pins = set(cfg.get("pinned_bibcodes", []))
    min_year = today.year - cfg.get("years_shown", 6) + 1
    lead_max = cfg.get("lead_author_max_position", 3)

    rows = []
    for d in docs:
        if d.get("bibcode") in excl:
            continue
        rows.append((d, my_position(d, orcid)))

    lead = [(d, p) for d, p in rows
            if d.get("bibcode") in pins or
            (p and p <= lead_max and int(d.get("year", 0)) >= min_year)]
    by_year = {}
    for d, p in rows:
        y = int(d.get("year", 0))
        if y >= min_year:
            by_year.setdefault(y, []).append((d, p))

    lead_html = "\n".join(paper_li(d, p) for d, p in lead) or (
        '<li>My papers are listed on <a href="https://ui.adsabs.harvard.edu/search/'
        'q=orcid%3A' + orcid + '&amp;sort=date%20desc">NASA ADS</a>.</li>')
    years_html = "\n".join(
        f'<details{" open" if i == 0 else ""}><summary>{y} '
        f'<span class="n">{len(v)} paper{"s" if len(v) != 1 else ""}</span></summary>'
        f'<ul class="pubs">{"".join(paper_li(d, p) for d, p in v)}</ul></details>'
        for i, (y, v) in enumerate(sorted(by_year.items(), reverse=True)))

    # News: hand-written items plus, optionally, new lead-author papers.
    items = list(news)
    if cfg.get("auto_news_for_lead_papers"):
        seen = " ".join(n.get("link", "") for n in items)
        cutoff = today - dt.timedelta(days=365)
        for d, p in lead:
            date = (d.get("pubdate") or "")[:7] + "-01"
            try:
                when = dt.date.fromisoformat(date)
            except ValueError:
                continue
            a = arxiv_id(d) or ""
            if when < cutoff or (a and a in seen):
                continue
            items.append({"date": when.isoformat(),
                          "text": "New paper: " + (d.get("title") or [""])[0],
                          "link": link(d) or ""})
    items.sort(key=lambda n: n["date"], reverse=True)
    news_html = "\n".join(
        f'<li><time>{html.escape(dt.date.fromisoformat(n["date"]).strftime("%b %Y"))}</time>'
        f'<span>{html.escape(n["text"])}'
        + (f' <a href="{html.escape(n["link"])}">Read</a>' if n.get("link") else "")
        + "</span></li>" for n in items[:8])

    return {"LEAD": lead_html, "YEARS": years_html, "NEWS": news_html,
            "UPDATED": today.strftime("%B %-d, %Y"),
            "COUNT": str(sum(len(v) for v in by_year.values())),
            "COUNTLINE": (f"{sum(len(v) for v in by_year.values())} papers, including collaboration papers. "
                          if by_year else ""),
            "SINCE": str(min_year)}


def main():
    cfg = load("config.json")
    news = load("news.json", [])
    today = dt.date.today()
    if "--pubs" in sys.argv:
        with open(sys.argv[sys.argv.index("--pubs") + 1], encoding="utf-8") as f:
            docs = json.load(f)
    elif os.environ.get("ADS_TOKEN"):
        docs = fetch_ads(cfg, os.environ["ADS_TOKEN"])
        with open(os.path.join(DATA, "pubs.json"), "w", encoding="utf-8") as f:
            json.dump(docs, f, indent=1, ensure_ascii=False)
    else:
        docs = load("pubs.json", [])
    parts = render(cfg, docs, news, today)
    parts["DRAFT"] = ('<p class="draft">Draft for review. The paper list below is a sample '
                      'taken from your April 2026 biosketch and arXiv; the live site fills '
                      'it in from NASA ADS.</p>') if "--pubs" in sys.argv else ""
    with open(os.path.join(HERE, "template.html"), encoding="utf-8") as f:
        page = f.read()
    for k, v in parts.items():
        page = page.replace("{{" + k + "}}", v)
    with open(os.path.join(HERE, "index.html"), "w", encoding="utf-8") as f:
        f.write(page)
    print(f"Built index.html with {parts['COUNT']} papers since {parts['SINCE']}.")


if __name__ == "__main__":
    main()
