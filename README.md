# Alex Kim's research website

A one-page static site for GitHub Pages. The paper list rebuilds itself every
Monday from NASA ADS, so the only regular upkeep is an occasional news item.

## What updates by itself
- **Papers**: `build.py` asks ADS for everything matching the ORCID iD and name
  in `data/config.json`, keeps the last 6 years, and splits out papers where
  Alex is among the first 3 authors.
- **News**: a new lead-author paper shows up in News automatically for a year.

## What to edit by hand (in GitHub's web editor is fine)
- `data/news.json`: talks, awards, new students. One line each:
  `{"date": "2027-03-10", "text": "Talk at the spring DESI collaboration meeting.", "link": ""}`
- `data/config.json`:
  - `exclude_bibcodes`: papers ADS wrongly matched to you.
  - `pinned_bibcodes`: papers to feature even if you aren't a lead author.
- `template.html`: bio and research text (rarely).

Any change to these files rebuilds the site within a couple of minutes.

## One-time setup
1. Create a repository, for example `<username>.github.io`, and add these files.
2. Get an ADS API token (ADS account > Settings > API Token) and save it as a
   repository secret named `ADS_TOKEN` (Settings > Secrets and variables > Actions).
3. Turn on GitHub Pages (Settings > Pages > Deploy from branch `main`, folder `/`).
4. Run the "Refresh papers and rebuild site" workflow once from the Actions tab.
5. Optional: link your ADS papers to ORCID (ADS ORCID claiming) so the
   ORCID part of the query catches everything.

## Test locally
    python3 build.py --pubs sample/pubs_sample.json   # draft with sample papers
    ADS_TOKEN=... python3 build.py                     # real data
