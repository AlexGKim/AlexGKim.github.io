#!/usr/bin/env python3
"""Build the site: index.html, publications.html and software.html.

Hand-edited content lives in data/profile.json and data/config.json.
Papers come from NASA ADS and repositories from GitHub. When a fetch fails,
the last saved data (data/pubs.json, data/repos.json) is used, so the site
always builds, and the failure is recorded in data/status.json for the
workflow to report.

Usage:
  python3 build.py                 # fetch (ADS needs ADS_TOKEN or ADS_API_TOKEN)
  python3 build.py --offline       # use saved data only
  python3 build.py --pubs FILE     # use a saved paper list (for testing)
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
          "doctype,author_count,citation_count,orcid_pub,orcid_user,orcid_other,database")
DOCTYPES = {"article", "eprint"}
E = html.escape


# ---------- data ----------

def load(name, default=None):
    path = os.path.join(DATA, name)
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save(name, obj):
    with open(os.path.join(DATA, name), "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=1, ensure_ascii=False)
        f.write("\n")


def get_json(url, headers):
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def fetch_ads(cfg, token):
    params = {"q": cfg["ads_query"], "fl": FIELDS, "rows": 2000, "sort": "date desc"}
    docs = get_json(ADS_URL + "?" + urllib.parse.urlencode(params),
                    {"Authorization": "Bearer " + token})["response"]["docs"]
    # Name matches outside astronomy are mostly other A. Kims; ORCID-claimed
    # papers are kept whatever their database.
    return [d for d in docs if d.get("doctype", "article") in DOCTYPES
            and (has_orcid(d, cfg["orcid"]) or "astronomy" in (d.get("database") or []))]


def has_orcid(doc, orcid):
    return any(orcid in (doc.get(k) or []) for k in ("orcid_pub", "orcid_user", "orcid_other"))


def fetch_repos(cfg):
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "site-build"}
    if os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
    url = (f"https://api.github.com/users/{cfg['github_user']}/repos"
           "?per_page=100&sort=pushed&type=owner")
    repos = get_json(url, headers)
    keep = ("name", "description", "html_url", "language", "stargazers_count",
            "pushed_at", "fork", "archived", "homepage")
    return [{k: r.get(k) for k in keep} for r in repos]


# ---------- papers ----------

def my_position(doc, orcid):
    for key in ("orcid_pub", "orcid_user", "orcid_other"):
        for i, o in enumerate(doc.get(key) or []):
            if o == orcid:
                return i + 1
    for i, a in enumerate(doc.get("author", [])):
        if re.match(r"^Kim,\s*(Alex|A\.\s*G\.)", a):
            return i + 1
    return None


def arxiv_id(doc):
    for ident in doc.get("identifier") or []:
        m = re.match(r"^arXiv:(\S+)$", ident)
        if m:
            return m.group(1)
    return None


def title_html(doc):
    """ADS titles carry markup: keep sub/sup/i, flatten MathML, drop the rest."""
    t = (doc.get("title") or ["(untitled)"])[0]
    t = re.sub(r"<mml:math.*?</mml:math>",
               lambda m: re.sub(r"<[^>]+>", "", m.group(0)), t, flags=re.S | re.I)
    keep = {}
    def stash(m):
        keep[f"\x00{len(keep)}\x00"] = "<" + m.group(1).lower() + ">"
        return list(keep)[-1]
    t = re.sub(r"<(/?(?:sub|sup|i))>", stash, t, flags=re.I)
    t = E(re.sub(r"<[^>]+>", "", t))
    for k, v in keep.items():
        t = t.replace(k, v)
    return t


def short_authors(doc, pos):
    authors = doc.get("author", [])
    n = doc.get("author_count") or len(authors)
    shown = []
    for i, a in enumerate(authors[:3]):
        last = E(a.split(",")[0])
        shown.append(f"<b>{last}</b>" if i + 1 == pos else last)
    text = ", ".join(shown)
    if n > 3:
        text += " et al."
        if pos and pos > 3:
            text += " (incl. <b>Kim</b>)"
    return text


def venue(doc):
    pub = doc.get("pub", "")
    if pub == "arXiv e-prints":
        return "arXiv preprint"
    return " ".join(b for b in (pub, doc.get("volume") or "") if b)


def paper_links(doc):
    out = []
    if doc.get("bibcode"):
        out.append(("ADS", "https://ui.adsabs.harvard.edu/abs/" + urllib.parse.quote(doc["bibcode"])))
    if arxiv_id(doc):
        out.append(("arXiv", "https://arxiv.org/abs/" + arxiv_id(doc)))
    if doc.get("doi"):
        out.append(("DOI", "https://doi.org/" + doc["doi"][0]))
    return out


def chips(links):
    return "".join(f'<a class="chip" href="{E(u)}">{E(t)}</a>' for t, u in links)


def paper_card(doc, pos):
    title = title_html(doc)
    return (f'<article class="card paper"><h3>{title}</h3>'
            f'<p class="meta">{short_authors(doc, pos)} · {E(venue(doc))}, {E(str(doc.get("year", "")))}</p>'
            f'<div class="chips">{chips(paper_links(doc))}</div></article>')


def paper_row(doc, pos, lead_max):
    title = title_html(doc)
    lead = "1" if pos and pos <= lead_max else "0"
    first = paper_links(doc)
    t = f'<a href="{E(first[0][1])}">{title}</a>' if first else title
    return (f'<li data-lead="{lead}"><span class="pt">{t}</span>'
            f'<span class="meta">{short_authors(doc, pos)} · {E(venue(doc))}'
            f'{" · " + chips(first[1:]) if len(first) > 1 else ""}</span></li>')


# ---------- layout ----------

FONTS = ('<link rel="preconnect" href="https://fonts.googleapis.com">'
         '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
         '<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600'
         '&family=Space+Grotesk:wght@500;700&display=swap" rel="stylesheet">')


def page(p, active, title, main, status):
    nav = "".join(
        f'<a href="{href}"{" aria-current=page" if key == active else ""}>{label}</a>'
        for key, label, href in (("home", "Home", "index.html"),
                                 ("research", "Research", "index.html#research"),
                                 ("pubs", "Publications", "publications.html"),
                                 ("software", "Software", "software.html"),
                                 ("cv", "CV", p["links"]["CV"])))
    portrait = (f'<img class="portrait" src="{E(p["portrait"])}" alt="Portrait of {E(p["name"])}">'
                if p.get("portrait") else
                '<div class="portrait initials" aria-hidden="true">'
                + "".join(w[0] for w in p["name"].split() if w[0].isalpha())[::2] + "</div>")
    links = [("Email", "mailto:" + p["email"])] + list(p["links"].items())
    side = (f'<aside class="card profile">{portrait}<h1>{E(p["name"])}</h1>'
            f'<p class="role">{E(p["title"])}<br>{E(p["unit"])}<br>{E(p["institution"])}</p>'
            f'<nav class="icons" aria-label="Profiles">{"".join(f"<a href={chr(34)}{E(u)}{chr(34)}>{E(t)}</a>" for t, u in links)}</nav>'
            + "".join(f'<h2 class="label">{lab}</h2><ul class="facts">{"".join(f"<li>{E(x)}</li>" for x in p[key])}</ul>'
                      for lab, key in (("Positions", "positions"), ("Education", "education"), ("Honors", "honors")))
            + "</aside>")
    updated = status.get("pubs_updated")
    foot = (f"Publications updated {E(updated)} from NASA ADS" if updated
            else "Publications from NASA ADS")
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{E(title)}</title>
<meta name="description" content="{E(p['name'])}, {E(p['title'])}, {E(p['institution'])}">
{FONTS}
<link rel="stylesheet" href="assets/site.css">
</head>
<body>
<header class="top"><div class="wrap bar">
<a class="brand" href="index.html">{E(p['name'])}</a>
<nav class="menu">{nav}</nav>
</div></header>
<div class="wrap layout">
{side}
<main>
{main}
</main>
</div>
<footer class="foot">{foot}</footer>
</body>
</html>
"""


# ---------- pages ----------

def build(p, cfg, docs, repos, status, today):
    orcid = cfg["orcid"]
    lead_max = cfg.get("lead_author_max_position", 3)
    excl = set(cfg.get("exclude_bibcodes", []))
    # Journal details for papers ADS still lists as preprints. Ignored once
    # ADS has the journal record.
    over = cfg.get("journal_overrides", {})
    for d in docs:
        if d.get("pub") != "arXiv e-prints":
            continue
        for key in ("arXiv:" + (arxiv_id(d) or ""), d.get("bibcode")):
            if key in over:
                d.update(over[key])
                d["doi"] = [over[key]["doi"]] if "doi" in over[key] else d.get("doi")
    rows = [(d, my_position(d, orcid)) for d in docs if d.get("bibcode") not in excl]
    # Featured and theme papers can be named by bibcode, arXiv id or DOI. An
    # arXiv id keeps matching after ADS merges the preprint into its journal
    # record, when the bibcode changes.
    by_bib = {}
    for d, pos in rows:
        for key in [d.get("bibcode")] + list(d.get("identifier") or []) + list(d.get("doi") or []):
            if key:
                by_bib.setdefault(key, (d, pos))
                by_bib.setdefault(re.sub(r"^arXiv:", "", key), (d, pos))

    featured = [by_bib[b] for b in cfg.get("featured_bibcodes", []) if b in by_bib]
    if not featured:  # until papers are picked, show the newest lead-author ones
        featured = [(d, pos) for d, pos in rows if pos and pos <= lead_max][:3]

    research = ""
    for t in p["research"]:
        picked = [by_bib[b] for b in t.get("papers", []) if b in by_bib]
        plist = "".join(
            f'<li><a href="{E(paper_links(d)[0][1])}">{title_html(d)}</a></li>'
            for d, _ in picked if paper_links(d))
        research += (f'<article class="card theme"><span class="bar-accent"></span>'
                     f'<h3>{E(t["name"])}</h3><p>{E(t["blurb"])}</p>'
                     + (f'<ul class="mini">{plist}</ul>' if plist else "") + "</article>")

    home = (f'<section><h2>About</h2>{"".join(f"<p>{E(x)}</p>" for x in p["bio"])}</section>'
            f'<section id="research"><h2>Research</h2><div class="grid">{research}</div></section>'
            f'<section><h2>Featured publications</h2><div class="stack">'
            + ("".join(paper_card(d, pos) for d, pos in featured)
               or '<p>The paper list fills in after the first ADS update.</p>')
            + '</div><p class="more"><a href="publications.html">See all publications</a></p></section>')

    by_year = {}
    for d, pos in rows:
        by_year.setdefault(str(d.get("year", "")), []).append((d, pos))
    n_lead = sum(1 for _, pos in rows if pos and pos <= lead_max)
    years = "".join(
        f'<details class="year"{" open" if i < 2 else ""}><summary>{E(y)} <span>{len(v)}</span></summary>'
        f'<ol class="plist">{"".join(paper_row(d, pos, lead_max) for d, pos in v)}</ol></details>'
        for i, (y, v) in enumerate(sorted(by_year.items(), reverse=True)))
    pubs = (f'<section><h2>Publications</h2>'
            f'<p class="lede">{len(rows)} papers, {n_lead} as one of the first {lead_max} authors. '
            f'Updated weekly from <a href="{E(p["links"]["ADS"])}">NASA ADS</a>.</p>'
            f'<label class="toggle"><input type="checkbox" id="leadonly"> Lead-author papers only</label>'
            f'<div id="years">{years or "<p>The paper list fills in after the first ADS update.</p>"}</div>'
            '<script>document.getElementById("leadonly").addEventListener("change",function(e){'
            'document.getElementById("years").classList.toggle("leadonly",e.target.checked)})</script>'
            '</section>')

    hidden = {h.lower() for h in cfg.get("software_hidden_repos", [])}
    shown = [r for r in repos if not r.get("fork") and not r.get("archived") and r["name"].lower() not in hidden]
    soft = "".join(
        f'<article class="card repo"><h3><a href="{E(r["html_url"])}">{E(r["name"])}</a></h3>'
        f'<p>{E(r.get("description") or "")}</p>'
        f'<p class="meta">{E(r.get("language") or "")}'
        f'{" · ★ " + str(r["stargazers_count"]) if r.get("stargazers_count") else ""}'
        f' · updated {E(r["pushed_at"][:10])}</p></article>' for r in shown)
    software = (f'<section><h2>Software</h2><p class="lede">Public repositories on '
                f'<a href="{E(p["links"]["GitHub"])}">GitHub</a>, most recently active first.</p>'
                f'<div class="grid">{soft or "<p>The list fills in after the first GitHub update.</p>"}</div></section>')

    out = {"index.html": page(p, "home", p["name"], home, status),
           "publications.html": page(p, "pubs", "Publications · " + p["name"], pubs, status),
           "software.html": page(p, "software", "Software · " + p["name"], software, status)}
    for name, text in out.items():
        with open(os.path.join(HERE, name), "w", encoding="utf-8") as f:
            f.write(text)
    return len(rows), len(shown)


def main():
    p, cfg = load("profile.json"), load("config.json")
    status = load("status.json", {})
    today = dt.date.today()
    offline = "--offline" in sys.argv or "--pubs" in sys.argv
    errors = []

    token = os.environ.get("ADS_TOKEN") or os.environ.get("ADS_API_TOKEN")
    if "--pubs" in sys.argv:
        with open(sys.argv[sys.argv.index("--pubs") + 1], encoding="utf-8") as f:
            docs = json.load(f)
    elif token and not offline:
        try:
            docs = fetch_ads(cfg, token)
            save("pubs.json", docs)
            status["pubs_updated"] = today.strftime("%B %-d, %Y")
        except Exception as e:  # keep the last good list
            errors.append(f"ADS fetch failed: {e}")
            docs = load("pubs.json", [])
    else:
        if not offline:
            errors.append("No ADS token: add the ADS_TOKEN repository secret.")
        docs = load("pubs.json", [])

    repos = load("repos.json", [])
    if not offline:
        try:
            repos = fetch_repos(cfg)
            save("repos.json", repos)
        except Exception as e:
            errors.append(f"GitHub fetch failed: {e}")

    # Hand-written text older than a year gets flagged for review.
    reviewed = dt.date.fromisoformat(p.get("reviewed", "2000-01-01"))
    stale = (today - reviewed).days > 365

    n_papers, n_repos = build(p, cfg, docs, repos, status, today)
    if not offline:
        status["errors"] = errors
        status["profile_review_due"] = stale
        save("status.json", status)
    print(f"Built 3 pages: {n_papers} papers, {n_repos} repositories.")
    for e in errors:
        print("WARNING:", e)
    if stale:
        print("WARNING: data/profile.json was last reviewed", reviewed)


if __name__ == "__main__":
    main()
