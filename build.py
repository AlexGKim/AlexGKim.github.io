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


def md_links(text):
    """Escape text, then turn [label](https://url) into links."""
    return re.sub(r"\[([^\]]+)\]\((https://[^\s)]+)\)",
                  lambda m: f'<a href="{m.group(2)}">{m.group(1)}</a>', E(text))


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


def paper_row(doc, pos, lead_max):
    title = title_html(doc)
    lead = "1" if pos and pos <= lead_max else "0"
    first = paper_links(doc)
    t = f'<a href="{E(first[0][1])}">{title}</a>' if first else title
    return (f'<li data-lead="{lead}"><span class="pt">{t}</span>'
            f'<span class="meta">{short_authors(doc, pos)} · {E(venue(doc))}'
            f'{" · " + chips(first[1:]) if len(first) > 1 else ""}</span></li>')


# ---------- layout ----------

def portrait_img(p, cls):
    if not p.get("portrait"):
        return ""
    return f'<img class="{cls}" src="{E(p["portrait"])}" alt="Portrait of {E(p["name"])}">'


def hero_figure(p):
    """The framed picture in the home hero: a fading slideshow of the configured
    images, a single configured image, else the portrait."""
    h = p.get("hero", {})
    imgs = h.get("images") or []
    if imgs:
        slides = "".join(
            f'<figure class="slide"{" aria-hidden=true" if i else ""}>'
            f'<img src="{E(im["src"])}" alt="{E(im.get("alt", ""))}"'
            + (' fetchpriority="high"' if i == 0 else ' loading="lazy"') + '>'
            + (f'<figcaption>{E(im["name"])}</figcaption>' if im.get("name") else "")
            + '</figure>'
            for i, im in enumerate(imgs))
        # Each slide fades in over 1.2 s, holds, then fades out as the next fades in.
        n, step, fade = len(imgs), 6, 1.2
        total = n * step
        pct = lambda t: f"{100 * t / total:.2f}%"
        keys = (f'<style>@keyframes hero-fade {{0% {{opacity:0}} {pct(fade)} {{opacity:1}} '
                f'{pct(step)} {{opacity:1}} {pct(step + fade)} {{opacity:0}} 100% {{opacity:0}}}}'
                + "".join(f'.hero-slides .slide:nth-child({i + 1}){{animation-delay:{i * step - fade:g}s}}'
                          for i in range(n))
                + '</style>') if n > 1 else ""
        return (keys + f'<div class="hero-figure hero-slides photo" style="--n:{n}" '
                f'role="group" aria-label="Research topics">{slides}</div>')
    img = h.get("image")
    if img:
        pic = (f'<img src="{E(img["src"])}" alt="{E(img.get("alt", ""))}" fetchpriority="high">')
        if img.get("href"):
            pic = f'<a class="photo" href="{E(img["href"])}">{pic}</a>'
        else:
            pic = f'<div class="photo">{pic}</div>'
        cap = (f'<figcaption><div class="photo-label"><span>{E(img.get("name", ""))}</span>'
               f'<span>{E(img.get("source", ""))}</span></div>'
               + (f'<div class="photo-credit">{E(img["credit"])}</div>' if img.get("credit") else "")
               + "</figcaption>")
        return f'<figure class="hero-figure">{pic}{cap}</figure>'
    if p.get("portrait"):
        return f'<figure class="hero-figure"><div class="photo portrait-photo">{portrait_img(p, "")}</div></figure>'
    return ""


def asset_version(path):
    """Short hash of an asset, so browsers fetch it again whenever it changes."""
    import hashlib
    with open(os.path.join(HERE, path), "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()[:10]


def page(p, active, title, main, status, hero):
    nav = "".join(
        f'<a href="{href}"{" aria-current=page" if key == active else ""}>{label}</a>'
        for key, label, href in (("research", "Research", "index.html#research"),
                                 ("pubs", "Publications", "publications.html"),
                                 ("software", "Software", "software.html"),
                                 ("about", "About", "index.html#about")))
    initials = "".join(w[0] for w in p["name"].split() if w[0].isalpha())
    initials = initials[0] + initials[-1] if len(initials) > 1 else initials
    links = [(p["email"], "mailto:" + p["email"])] + [
        (t, u) for t, u in p["links"].items()]
    updated = status.get("pubs_updated")
    stamp = (f"Publications updated {E(updated)} from NASA ADS" if updated
             else "Publications from NASA ADS")
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="theme-color" content="#10151f">
<title>{E(title)}</title>
<meta name="description" content="{E(p['name'])}, {E(p['title'])}, {E(p['institution'])}">
<link rel="stylesheet" href="assets/site.css?v={asset_version("assets/site.css")}">
</head>
<body>
<a class="skip" href="#main">Skip to content</a>
<header class="site-header" id="top">
<div class="wrap header-inner">
<a class="wordmark" href="index.html"><span class="monogram" aria-hidden="true">{E(initials)}</span> {E(p['name'])}</a>
<nav aria-label="Main navigation">{nav}<a class="nav-contact" href="#contact">Contact</a></nav>
</div>
</header>
<main id="main">
{hero}
{main}
<section id="contact" class="section contact">
<div class="wrap split">
<h2>Get in touch</h2>
<div class="contact-links">{"".join(f'<a href="{E(u)}">{E(t)}</a>' for t, u in links)}</div>
</div>
</section>
</main>
<footer>
<div class="wrap footer-inner"><span>{E(p['name'])} · {stamp}</span><a href="#top">Back to top</a></div>
</footer>
</body>
</html>
"""


def page_hero(eyebrow, heading, lede_html):
    return (f'<section class="hero page-hero"><div class="wrap">'
            f'<p class="eyebrow">{eyebrow}</p><h1>{E(heading)}</h1>'
            f'<p class="hero-description">{lede_html}</p></div></section>')


def year_list(rows):
    """Rows of the mockup's paper list: year, linked title, authors and venue."""
    out = []
    for d, pos in rows:
        links = paper_links(d)
        t = title_html(d)
        t = f'<a href="{E(links[0][1])}">{t}</a>' if links else t
        out.append(f'<li><span class="year">{E(str(d.get("year", "")))}</span><div>'
                   f'<h3>{t}</h3><p>{short_authors(d, pos)} · {E(venue(d))}</p>'
                   f'<div class="chips">{chips(links)}</div></div></li>')
    return "".join(out)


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
    n_lead = sum(1 for _, pos in rows if pos and pos <= lead_max)

    h = p.get("hero", {})
    cv = p["links"]["CV"]
    hero = (f'<section class="hero" aria-labelledby="intro-title"><div class="wrap hero-inner">'
            f'<div class="hero-copy">'
            f'<p class="eyebrow">{" <span aria-hidden=true>/</span> ".join(E(x) for x in h.get("eyebrow", [p["title"]]))}</p>'
            f'<h1 id="intro-title">{E(p["name"])}</h1>'
            + (f'<p class="hero-lede">{E(h["lede"])}</p>' if h.get("lede") else "")
            + (f'<p class="hero-description">{E(h["summary"])}</p>' if h.get("summary") else "")
            + f'<div class="actions"><a class="button primary" href="#research">Explore my research</a>'
              f'<a class="button secondary" href="{E(cv)}">View CV <span class="filetype">PDF</span></a></div>'
              f'</div>{hero_figure(p)}</div></section>')

    research = ""
    for i, t in enumerate(p["research"], 1):
        picked = [by_bib[b] for b in t.get("papers", []) if b in by_bib]
        plist = "".join(
            f'<li><a href="{E(paper_links(d)[0][1])}">{title_html(d)}</a></li>'
            for d, _ in picked if paper_links(d))
        research += (f'<article><p class="eyebrow">{i:02d}</p>'
                     f'<h3>{E(t["name"])}</h3><p>{E(t["blurb"])}</p>'
                     + (f'<ul class="mini">{plist}</ul>' if plist else "") + "</article>")
    intro = p.get("research_intro", "")

    facts = "".join(
        f'<div><h3 class="label">{lab}</h3><ul class="facts">{"".join(f"<li>{E(x)}</li>" for x in p[key])}</ul></div>'
        for lab, key in (("Positions", "positions"), ("Education", "education"), ("Honors", "honors"))
        if p.get(key))
    about_pic = ""  # Alex asked for no portrait on the page (2026-12-20)

    home = (f'<section id="research" class="section research"><div class="wrap">'
            f'<div class="section-heading"><h2>Research</h2>'
            + (f'<p>{E(intro)}</p>' if intro else "<p></p>")
            + f'</div><div class="research-grid">{research}</div></div></section>'
            f'<section id="publications" class="section papers"><div class="wrap">'
            f'<div class="section-heading"><h2>Selected publications</h2>'
            f'<p><a class="text-link" href="publications.html">All {len(rows)} publications, updated weekly from NASA ADS</a></p></div>'
            f'<ul class="paper-list paper-cols">'
            + (year_list(featured) or '<li><div><p>The paper list fills in after the first ADS update.</p></div></li>')
            + '</ul></div></section>'
            f'<section id="about" class="section about"><div class="wrap">'
            f'<h2 class="about-title">About</h2>{about_pic}<div class="about-body"><div>'
            + "".join(f'<p class="bio">{md_links(x)}</p>' for x in p["bio"])
            + f'</div><aside class="about-facts"><div class="facts-grid">{facts}</div>'
            f'<a class="text-link" href="{E(cv)}">Curriculum vitae (PDF)</a></aside></div></div></section>')

    by_year = {}
    for d, pos in rows:
        by_year.setdefault(str(d.get("year", "")), []).append((d, pos))
    years = "".join(
        f'<details class="year"{" open" if i < 2 else ""}><summary>{E(y)} <span>{len(v)}</span></summary>'
        f'<ol class="plist">{"".join(paper_row(d, pos, lead_max) for d, pos in v)}</ol></details>'
        for i, (y, v) in enumerate(sorted(by_year.items(), reverse=True)))
    pubs = (page_hero("Publications",
                      "Publications",
                      f'{len(rows)} papers, {n_lead} as one of the first {lead_max} authors. '
                      f'Updated weekly from <a href="{E(p["links"]["ADS"])}">NASA ADS</a>.')
            + '<section class="section papers-all"><div class="wrap">'
            '<label class="toggle"><input type="checkbox" id="leadonly"> Lead-author papers only</label>'
            f'<div id="years">{years or "<p>The paper list fills in after the first ADS update.</p>"}</div>'
            '<script>document.getElementById("leadonly").addEventListener("change",function(e){'
            'document.getElementById("years").classList.toggle("leadonly",e.target.checked)})</script>'
            '</div></section>')

    hidden = {x.lower() for x in cfg.get("software_hidden_repos", [])}
    shown = [r for r in repos if not r.get("fork") and not r.get("archived") and r["name"].lower() not in hidden]
    soft = "".join(
        f'<article><p class="eyebrow">{E(r.get("language") or "Code")}</p>'
        f'<h3><a href="{E(r["html_url"])}">{E(r["name"])}</a></h3>'
        + (f'<p>{E(r["description"])}</p>' if r.get("description") else "")
        + f'<p class="meta">{"★ " + str(r["stargazers_count"]) + " · " if r.get("stargazers_count") else ""}'
        f'updated {E(r["pushed_at"][:10])}</p></article>' for r in shown)
    software = (page_hero("Software", "Software",
                          f'Public repositories on <a href="{E(p["links"]["GitHub"])}">GitHub</a>, '
                          'most recently active first. Updated weekly.')
                + '<section class="section soft-all"><div class="wrap">'
                f'<div class="research-grid repo-grid">{soft or "<p>The list fills in after the first GitHub update.</p>"}</div>'
                '</div></section>')

    out = {"index.html": page(p, "home", p["name"], home, status, hero),
           "publications.html": page(p, "pubs", "Publications · " + p["name"], pubs, status, ""),
           "software.html": page(p, "software", "Software · " + p["name"], software, status, "")}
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
