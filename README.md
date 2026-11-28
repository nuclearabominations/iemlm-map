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

Two manual workflows. Working files (genre index, raw Setlist.fm cache, candidates) live in the Drive folder IEMLM / Population / Harvest, reached through the Apps Script bridge `harvester/drive_bridge.gs` (secrets `DRIVE_BRIDGE_URL`, `DRIVE_BRIDGE_TOKEN`). Nothing is committed to this repository by the workflows:

1. **Build MusicBrainz genre index** (`harvester/build_tag_index.py`): pages the MusicBrainz artist search for the map's genre tags (death, black, thrash, grind and their subgenres, plus harsh noise / power electronics / death industrial) and stores `extreme_index.json`. Resumable; run until all tags are complete, then occasionally to refresh.
2. **Harvest Setlist.fm candidates** (`harvester/harvest_setlistfm.py --year`): downloads every Italian setlist of the year day by day (resumable raw cache), keeps artists in the index or with extreme MusicBrainz tags, plus untagged artists at venues that host extreme artists or are already in the archive (`known_venues.json`). Output `out__IT-<year>.json` on Drive.

Every row is `candidate_unverified`. Verification against direct sources happens afterwards; only verified rows reach the Events sheet on Drive. Genre authority: Metal Archives for metal; for harsh noise / power electronics (not covered by Metal Archives) label, Discogs or Bandcamp pages.

Requires the repository secret `SETLISTFM_API_KEY`. Limits respected: Setlist.fm < 2 req/s, MusicBrainz 1 req/s.

### Pre-verification

`harvester/known_events.json` lists the artists already in Events (with their canonical genre) and the date/artist pairs already recorded. Each candidate gets a `precheck` value:
`already_in_events` (skip), `known_artist` (genre pre-filled from Events, only date and venue to confirm) or `new_artist` (full check).
Refresh the file from the Events sheet after each batch of promotions.
