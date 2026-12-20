# Alex Kim's research website

A small static site on GitHub Pages: Home, Publications and Software.
It keeps itself current. Every Monday a GitHub Action pulls the paper list
from NASA ADS and the repository list from GitHub, rebuilds the pages and
commits them.

## What updates by itself
- **Publications**: everything ADS finds for the ORCID iD and name in
  `data/config.json`, grouped by year, with a lead-author filter.
- **Software**: public, non-fork, non-archived repositories, most recently
  active first.
- **Footer date**: shows when ADS was last fetched successfully.

## What to edit by hand (GitHub's web editor is fine)
- `data/profile.json`: bio, positions, education, honors, research themes,
  portrait, and the home page's top banner (`hero`: eyebrow, tagline,
  summary, and `images`: the pictures that fade into one another every 6
  seconds, each with `src`, `alt` and a `name` caption. The four drawings are
  `assets/hero-*.svg`. Use a single `image` instead for one fixed picture, or
  delete both to show the portrait there). `research_intro` is the line beside "Research". After reading it over, set `"reviewed"` to today's date.
- `data/config.json`:
  - `featured_bibcodes`: papers to feature on Home, as ADS bibcodes or arXiv ids
    (`arXiv:2512.03227`). Use the arXiv id for preprints: it keeps working
    after the journal version appears. Until you
    pick some, the three newest lead-author papers are shown.
  - `exclude_bibcodes`: papers ADS wrongly matched to you.
  - `software_hidden_repos`: repositories to leave off the Software page.
- Each research theme in `profile.json` has a `papers` list of bibcodes to
  show under that theme.

Saving either file rebuilds the site within a couple of minutes.

## When something goes wrong
The workflow opens a GitHub issue, so you get a notification:
- **Website update failed**: ADS or GitHub could not be reached, or the token
  is missing. The site keeps showing the last good data. The issue closes
  itself after the next good run.
- **Yearly review of website text**: `data/profile.json` has not been marked
  reviewed in over a year.

## One-time setup
1. Save your ADS API token as a repository secret named `ADS_TOKEN`
   (Settings > Secrets and variables > Actions).
2. GitHub Pages: Settings > Pages > Deploy from branch `master`, folder `/`.
3. Run "Refresh papers and rebuild site" once from the Actions tab.

## Test locally
    python3 build.py --pubs sample/pubs_sample.json   # sample papers, no network
    python3 build.py --offline                        # last saved data
    ADS_TOKEN=... python3 build.py                    # real data
