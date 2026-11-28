# Italian Extreme Metal Live Map — Beta

Public site: https://map.nuclearabominations.com (alpha on ChatGPT Sites until the domain switch).

Static site: plain HTML, CSS and JavaScript, no build step, no server code, no secrets. Map with Leaflet 1.9.4 (vendored in `vendor/leaflet`) and OpenStreetMap tiles. Fonts Special Elite and Rubik Distressed (SIL OFL, from Fontsource) in `fonts/`.

## Structure

| Path | Content |
|---|---|
| `index.html`, `styles.css`, `app.js` | Interface (graphic identity of the alpha: fanzine header, red/ink palette, control deck, map, venue file) |
| `config.js` | Public settings: feedback link, data path |
| `data/concerts.json`, `data/manifest.json`, `data/report.json` | Data bundle produced by the Google Apps Script builder from the Events/Venues sheets on Drive |
| `vercel.json` | Security and cache headers for hosting |

## Data rules

- Editorial master: Events and Venues sheets on Google Drive (IEMLM folder). This repository only publishes the bundle.
- Only `verified` performances are in the bundle. One concert = date + canonical venue + city; one performance = one band.
- Concerts at venues without verified coordinates stay in the list ("Venue not yet on the map").

## Updating the data

1. Run `buildToDrive` in Apps Script (or wait for the daily trigger). If the output is `UNCHANGED`, nothing to do.
2. Download the new `IEMLM_DATA_<version>_<hash>.zip` from Drive → Builds and check it matches `CURRENT_RELEASE.json`.
3. Replace the three files in `data/`, then run `python3 scripts/check_data.py`.
4. Commit and push: the hosting publishes automatically. To roll back, revert the commit.

## Local preview

`python3 -m http.server 8765` in this folder, then open http://localhost:8765.

## Backfill harvester (discovery only)

`harvester/harvest_setlistfm.py` lists every Setlist.fm setlist in Italy for one year, keeps artists whose MusicBrainz tags match the five genres and writes `harvester/out/IT-<year>.json` on the `harvest` branch (no site deploy). Every row is `candidate_unverified`: verification against direct sources and Metal Archives happens afterwards, and only verified rows reach the Events sheet on Drive.

Run it from GitHub → Actions → "Harvest Setlist.fm candidates" → Run workflow (year). Requires the repository secret `SETLISTFM_API_KEY`. Limits respected: Setlist.fm < 2 req/s, MusicBrainz 1 req/s with cached tags.
