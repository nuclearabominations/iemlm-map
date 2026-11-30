#!/usr/bin/env python3
"""Harvest candidate extreme-music performances in Italy for one year from the Setlist.fm API (v2).

DISCOVERY ONLY: every row is `candidate_unverified`. Nothing is published or written to Events.

v2 changes
- Day-by-day queries (the year search is capped at 10,000 setlists). Raw days are cached in
  harvester/cache/raw/IT-<year>.json.gz, so an interrupted year resumes without re-downloading.
- Genre signal from the prebuilt MusicBrainz tag index (build_tag_index.py), no per-artist calls
  for indexed artists.
- Venue signal: at venues that host indexed artists that year, or that are already in the IEMLM
  archive (known_venues.json), artists WITHOUT any MusicBrainz tags become candidates too
  (underground bands are often untagged). Artists with non-extreme tags are dropped.

Usage:  SETLISTFM_API_KEY=... python3 -u harvester/harvest_setlistfm.py --year 2024
"""
import argparse
import collections
import datetime as dt
import gzip
import json
import os
import pathlib
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent
OUT_DIR, CACHE = ROOT / "out", ROOT / "cache"
INDEX_FILE, TAGS_FILE = CACHE / "extreme_index.json", CACHE / "artist_genres.json"
KNOWN_VENUES = ROOT / "known_venues.json"
VENUE_SHARE = 0.5
KNOWN_EVENTS = ROOT / "known_events.json"  # artists and date/artist keys already in Events (refresh after promotions)
SETLIST_API = "https://api.setlist.fm/rest/1.0/search/setlists"
MB_API = "https://musicbrainz.org/ws/2/artist/{mbid}?inc=tags+genres&fmt=json"
USER_AGENT = "IEMLM-harvester/2.0 (https://map.nuclearabominations.com)"

GENRE_RULES = [
    ("grindcore", ("grind", "powerviolence")),
    ("black metal", ("black metal", "war metal", "blackened")),
    ("death metal", ("death metal", "deathcore")),
    ("thrash metal", ("thrash", "speed metal")),
    ("noise/experimental", ("harsh noise", "power electronics", "death industrial")),
]
NOT_NOISE = ("noise rock", "noise pop", "shoegaze")


def norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def classify(tags):
    low = [t.lower() for t in tags]
    for bucket, keys in GENRE_RULES:
        if any(k in t for t in low for k in keys):
            return bucket
    if "noise" in low and not any(n in t for t in low for n in NOT_NOISE):
        return "noise/experimental"
    return None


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
        except (urllib.error.URLError, TimeoutError):
            if attempt < retries - 1:
                time.sleep(10 * (attempt + 1))
                continue
            raise
    return None


def parse_setlist(s):
    venue = s.get("venue") or {}
    city = venue.get("city") or {}
    artist = s.get("artist") or {}
    d, m, y = s["eventDate"].split("-")
    return {
        "date": f"{y}-{m}-{d}", "artist": artist.get("name", "").strip(), "artist_mbid": artist.get("mbid", ""),
        "venue": venue.get("name", "").strip(), "city": city.get("name", "").strip(),
        "region_hint": city.get("state", ""), "tour": (s.get("tour") or {}).get("name", ""),
        "discovery_source": "Setlist.fm API", "discovery_url": s.get("url", ""), "setlistfm_id": s.get("id", ""),
    }


def fetch_day(day, key):
    rows, page = [], 1
    headers = {"x-api-key": key, "Accept": "application/json"}
    while True:
        q = urllib.parse.urlencode({"countryCode": "IT", "date": day.strftime("%d-%m-%Y"), "p": page})
        data = http_json(f"{SETLIST_API}?{q}", headers)
        time.sleep(0.6)  # Setlist.fm: stay under 2 requests/second
        if not data or not data.get("setlist"):
            return rows
        rows.extend(parse_setlist(s) for s in data["setlist"] if s.get("eventDate"))
        if page * data.get("itemsPerPage", 20) >= data.get("total", 0):
            return rows
        page += 1


def mb_tags(mbid, cache):
    if mbid in cache:
        return cache[mbid]
    time.sleep(1.1)
    try:
        data = http_json(MB_API.format(mbid=mbid), {"Accept": "application/json"}) or {}
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, ValueError):
        return None
    tags = sorted({t["name"] for t in data.get("tags", []) + data.get("genres", []) if t.get("count", 1) > 0})
    cache[mbid] = tags
    return tags


def load_json(path, default):
    return json.loads(path.read_text()) if path.exists() else default


def precheck(r, events):
    """Pre-verification against Events: duplicate, known artist (genre pre-filled) or new artist."""
    n = norm(r["artist"])
    a = events["artists"].get(n)
    if f'{r["date"]}|{n}' in events["keys"]:
        r.update(precheck="already_in_events")
    elif a:
        r.update(precheck="known_artist", events_genre_primary=a["genre_primary"],
                 events_genre_secondary=a["genre_secondary"], events_count=a["events"])
    else:
        r.update(precheck="new_artist")
    return r


def classify_rows(rows, index, tag_cache, known, lookup=None, events=None):
    """Split deduplicated setlist rows into candidates. `lookup(mbid)` may fetch missing tags."""
    events = events or {"artists": {}, "keys": set()}
    candidates, venue_pool = [], []
    for r in rows:
        if norm(r["artist"]) in events["artists"]:  # already judged extreme in Events: strongest signal
            r.update(genre_signal="events_artist", proposed_genre=events["artists"][norm(r["artist"])]["genre_primary"])
            candidates.append(r)
            continue
        bucket = index.get(r["artist_mbid"]) or classify(tag_cache.get(r["artist_mbid"]) or [])
        if bucket:
            r.update(genre_signal="musicbrainz_tags", proposed_genre=bucket)
            candidates.append(r)
        else:
            venue_pool.append(r)
    # Venue signal only where extreme bands are at least half of that year's shows (2024 test: 2,088 -> ~280 rows).
    vkey = lambda r: (norm(r["venue"]), norm(r["city"]))
    total = collections.Counter(vkey(r) for r in rows)
    extreme = collections.Counter(vkey(r) for r in candidates)
    extreme_venues = {v for v, n in extreme.items() if n >= 2 and n / total[v] >= VENUE_SHARE}
    stats = {"lookups": 0, "pending": 0}
    for r in venue_pool:
        if (norm(r["venue"]), norm(r["city"])) not in extreme_venues:
            continue
        tags = tag_cache.get(r["artist_mbid"]) if r["artist_mbid"] else []
        if tags is None and lookup:
            tags = lookup(r["artist_mbid"])
            stats["lookups"] += 1
        if tags is None:
            stats["pending"] += 1
        if tags:  # tagged, but not with an extreme genre: not a candidate
            continue
        r.update(genre_signal="venue_context" if tags == [] else "venue_context_pending", proposed_genre="")
        candidates.append(r)
    for r in candidates:
        precheck(r, events)
    stats["precheck"] = dict(collections.Counter(r["precheck"] for r in candidates))
    return candidates, stats


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--year", type=int, help="omit (or 0) to pick the next unfinished year, 2024 backwards")
    ap.add_argument("--time-budget-min", type=float, default=60)
    args = ap.parse_args()
    key = os.environ.get("SETLISTFM_API_KEY")
    if not key:
        sys.exit("SETLISTFM_API_KEY is not set")
    if not args.year:
        state = load_json(OUT_DIR / "_state.json", {})
        args.year = next((y for y in range(2024, 1975, -1)
                          if not state.get(str(y), {}).get("download_complete")), 0)
        if not args.year:
            sys.exit("all years 1976-2024 downloaded")
        print(f"auto-selected year {args.year}", flush=True)
    if not 1976 <= args.year <= 2026:
        sys.exit("year out of scope (1976-2026)")
    started = time.monotonic()
    elapsed = lambda: (time.monotonic() - started) / 60
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (CACHE / "raw").mkdir(parents=True, exist_ok=True)
    raw_file = CACHE / "raw" / f"IT-{args.year}.json.gz"
    raw = json.loads(gzip.decompress(raw_file.read_bytes())) if raw_file.exists() else {"days": {}}

    # 1. Day-by-day download (resumable). Stop at 75% of the budget to leave time for the rest.
    first, last = dt.date(args.year, 1, 1), min(dt.date(args.year, 12, 31), dt.date.today())
    day = first
    try:
        while day <= last and elapsed() < args.time_budget_min * 0.75:
            k = day.isoformat()
            if k not in raw["days"]:
                try:
                    raw["days"][k] = fetch_day(day, key)
                except urllib.error.HTTPError as e:
                    if e.code != 429:
                        raise
                    print(f"Setlist.fm daily quota reached at {k}: download resumes on the next run", flush=True)
                    break
                if len(raw["days"]) % 30 == 0:
                    print(f"days {len(raw['days'])}, setlists {sum(map(len, raw['days'].values()))} ({elapsed():.1f} min)", flush=True)
                    raw_file.write_bytes(gzip.compress(json.dumps(raw).encode()))
            day += dt.timedelta(days=1)
    finally:
        raw_file.write_bytes(gzip.compress(json.dumps(raw).encode()))
    days_total = (last - first).days + 1

    # 2. Classification.
    index, tag_cache = load_json(INDEX_FILE, {}), load_json(TAGS_FILE, {})
    known = {tuple(v) for v in load_json(KNOWN_VENUES, [])}
    ev = load_json(KNOWN_EVENTS, {"artists": {}, "events": []})
    events = {"artists": ev["artists"], "keys": set(ev["events"])}
    seen, rows = set(), []
    for day_rows in raw["days"].values():
        for r in day_rows:
            k = (r["date"], norm(r["artist"]), norm(r["venue"]), norm(r["city"]))
            if k not in seen:
                seen.add(k)
                rows.append(r)
    lookup = lambda mbid: mb_tags(mbid, tag_cache) if elapsed() < args.time_budget_min else None
    candidates, stats = classify_rows(rows, index, tag_cache, known, lookup, events)
    TAGS_FILE.write_text(json.dumps(tag_cache, ensure_ascii=False, sort_keys=True))

    out = {
        "schema": 2, "year": args.year, "country": "IT", "status": "candidate_unverified",
        "harvested_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "days_downloaded": len(raw["days"]), "days_in_year": days_total,
        "download_complete": len(raw["days"]) >= days_total, "setlists": len(rows),
        "index_size": len(index), "precheck": stats["precheck"], "mb_lookups": stats["lookups"], "pending_lookups": stats["pending"],
        "candidates": sorted(candidates, key=lambda r: (r["date"], r["venue"], r["artist"])),
    }
    (OUT_DIR / f"IT-{args.year}.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
    summary = {k: v for k, v in out.items() if k != "candidates"}
    summary["candidates"] = len(candidates)
    summary["by_signal"] = {s: sum(1 for c in candidates if c["genre_signal"] == s)
                            for s in ("musicbrainz_tags", "venue_context", "venue_context_pending")}
    state = load_json(OUT_DIR / "_state.json", {})
    state[str(args.year)] = summary
    (OUT_DIR / "_state.json").write_text(json.dumps(state, indent=1, sort_keys=True))
    print(json.dumps(summary, indent=1), flush=True)


if __name__ == "__main__":
    main()
