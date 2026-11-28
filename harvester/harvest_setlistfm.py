#!/usr/bin/env python3
"""Harvest candidate extreme-metal performances in Italy for one year from the Setlist.fm API.

Output is DISCOVERY ONLY: every row is a candidate (`candidate_unverified`). Nothing here
is published or written to the Events master. Genre signal comes from MusicBrainz tags
(cached); the editorial genre authority remains Metal Archives during verification.

Usage:  SETLISTFM_API_KEY=... python3 harvester/harvest_setlistfm.py --year 2023
Writes: harvester/out/IT-<year>.json  (candidates + artists without a genre signal)
        harvester/cache/artist_genres.json (MusicBrainz tag cache, reused across runs)
"""
import argparse
import json
import os
import pathlib
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent
OUT_DIR, CACHE_FILE, STATE_FILE = ROOT / "out", ROOT / "cache" / "artist_genres.json", ROOT / "out" / "_state.json"
SETLIST_API = "https://api.setlist.fm/rest/1.0/search/setlists"
MB_API = "https://musicbrainz.org/ws/2/artist/{mbid}?inc=tags+genres&fmt=json"
USER_AGENT = "IEMLM-harvester/1.0 (https://map.nuclearabominations.com)"

# Tag keywords -> map genre bucket. Order matters: first match wins.
GENRE_RULES = [
    ("grindcore", ("grind", "goregrind", "deathgrind", "powerviolence")),
    ("death metal", ("death metal", "deathcore", "brutal death", "technical death", "melodic death")),
    ("black metal", ("black metal", "war metal", "blackened")),
    ("thrash metal", ("thrash", "speed metal", "crossover thrash")),
    ("noise/experimental", ("noise", "harsh noise", "power electronics", "industrial noise")),
]


def http_json(url, headers, retries=4):
    for attempt in range(retries):
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **headers})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if e.code in (429, 500, 502, 503) and attempt < retries - 1:
                time.sleep(10 * (attempt + 1))
                continue
            raise
        except urllib.error.URLError:
            if attempt < retries - 1:
                time.sleep(5 * (attempt + 1))
                continue
            raise
    return None


def classify(tags):
    low = [t.lower() for t in tags]
    for bucket, keys in GENRE_RULES:
        if any(k in t for t in low for k in keys):
            return bucket
    return None


def mb_tags(mbid, cache):
    if not mbid:
        return []
    if mbid in cache:
        return cache[mbid]
    time.sleep(1.1)  # MusicBrainz: max 1 request/second
    try:
        data = http_json(MB_API.format(mbid=mbid), {"Accept": "application/json"}) or {}
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, ValueError):
        return None  # temporary failure: not cached, retried on a later run
    tags = sorted({t["name"] for t in data.get("tags", []) + data.get("genres", []) if t.get("count", 1) > 0})
    cache[mbid] = tags
    return tags


def iso_date(ddmmyyyy):
    d, m, y = ddmmyyyy.split("-")
    return f"{y}-{m}-{d}"


def parse_setlist(s):
    venue, city = s.get("venue") or {}, (s.get("venue") or {}).get("city") or {}
    artist = s.get("artist") or {}
    return {
        "date": iso_date(s["eventDate"]),
        "artist": artist.get("name", "").strip(),
        "artist_mbid": artist.get("mbid", ""),
        "venue": venue.get("name", "").strip(),
        "city": city.get("name", "").strip(),
        "region_hint": city.get("state", ""),
        "city_lat": (city.get("coords") or {}).get("lat"),
        "city_lon": (city.get("coords") or {}).get("long"),
        "tour": (s.get("tour") or {}).get("name", ""),
        "discovery_source": "Setlist.fm API",
        "discovery_url": s.get("url", ""),
        "setlistfm_id": s.get("id", ""),
    }


def harvest(year, key, max_pages):
    rows, page, total = [], 1, None
    headers = {"x-api-key": key, "Accept": "application/json"}
    while page <= max_pages:
        q = urllib.parse.urlencode({"countryCode": "IT", "year": year, "p": page})
        data = http_json(f"{SETLIST_API}?{q}", headers)
        if not data or not data.get("setlist"):
            break
        total = data.get("total", total)
        rows.extend(parse_setlist(s) for s in data["setlist"] if s.get("eventDate"))
        if page % 25 == 0:
            print(f"setlist.fm page {page} / ~{(total or 0) // data.get('itemsPerPage', 20) + 1}", flush=True)
        if page * data.get("itemsPerPage", 20) >= (total or 0):
            break
        page += 1
        time.sleep(0.6)  # Setlist.fm: stay well under 2 requests/second
    return rows, total, page


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--year", type=int, required=True)
    ap.add_argument("--max-pages", type=int, default=600)
    ap.add_argument("--max-mb-lookups", type=int, default=1500, help="cap new MusicBrainz lookups per run")
    ap.add_argument("--time-budget-min", type=float, default=60, help="stop lookups and save partial output after this many minutes")
    args = ap.parse_args()
    key = os.environ.get("SETLISTFM_API_KEY")
    if not key:
        sys.exit("SETLISTFM_API_KEY is not set")
    if not 1976 <= args.year <= 2026:
        sys.exit("year out of scope (1976-2026)")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
    cache = json.loads(CACHE_FILE.read_text()) if CACHE_FILE.exists() else {}

    started = time.monotonic()
    over_budget = lambda: (time.monotonic() - started) / 60 > args.time_budget_min
    rows, total, pages = harvest(args.year, key, args.max_pages)
    print(f"setlist.fm: total={total} pages={pages} rows={len(rows)} ({(time.monotonic()-started)/60:.1f} min)", flush=True)
    seen, deduped = set(), []
    for r in rows:
        k = (r["date"], r["artist"].lower(), r["venue"].lower(), r["city"].lower())
        if k not in seen:
            seen.add(k)
            deduped.append(r)

    lookups, mb_failures, candidates, unknown = 0, 0, [], []
    for r in deduped:
        if r["artist_mbid"] not in cache and (lookups >= args.max_mb_lookups or over_budget()):
            r["genre_signal"], r["tags"] = "pending_lookup", []
            unknown.append(r)
            continue
        if r["artist_mbid"] and r["artist_mbid"] not in cache:
            lookups += 1
        tags = mb_tags(r["artist_mbid"], cache)
        if tags is None:
            mb_failures += 1
            r["genre_signal"], r["tags"] = "pending_lookup", []
            unknown.append(r)
            if mb_failures >= 25:
                print("MusicBrainz unavailable: remaining artists left as pending_lookup", flush=True)
                args.max_mb_lookups = lookups  # stop new lookups, keep classifying cached artists
            continue
        bucket = classify(tags)
        r["tags"] = tags[:12]
        if bucket:
            r["genre_signal"], r["proposed_genre"] = "musicbrainz", bucket
            candidates.append(r)
        elif not tags:
            r["genre_signal"] = "none"
            unknown.append(r)
        if lookups and lookups % 200 == 0:
            print(f"musicbrainz lookups={lookups} candidates={len(candidates)} ({(time.monotonic()-started)/60:.1f} min)", flush=True)
            CACHE_FILE.write_text(json.dumps(cache, ensure_ascii=False, indent=0, sort_keys=True))

    CACHE_FILE.write_text(json.dumps(cache, ensure_ascii=False, indent=0, sort_keys=True))
    out = {
        "schema": 1, "year": args.year, "country": "IT",
        "harvested_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "status": "candidate_unverified",
        "setlistfm_total": total, "pages_read": pages, "setlists_deduped": len(deduped),
        "candidates": sorted(candidates, key=lambda r: (r["date"], r["venue"], r["artist"])),
        "no_genre_signal": sorted(unknown, key=lambda r: (r["date"], r["venue"], r["artist"])),
    }
    (OUT_DIR / f"IT-{args.year}.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
    state = json.loads(STATE_FILE.read_text()) if STATE_FILE.exists() else {}
    state[str(args.year)] = {k: out[k] for k in ("harvested_at_utc", "setlistfm_total", "setlists_deduped")}
    state[str(args.year)].update(candidates=len(candidates), no_genre_signal=len(unknown), mb_lookups=lookups)
    STATE_FILE.write_text(json.dumps(state, indent=1, sort_keys=True))
    print(json.dumps(state[str(args.year)], indent=1))


if __name__ == "__main__":
    main()
