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
