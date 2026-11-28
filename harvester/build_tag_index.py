#!/usr/bin/env python3
"""Build (incrementally) an index of artists whose MusicBrainz tags place them in the map's genres.

Each run pages through the MusicBrainz artist search for every tag below, 100 artists per
request at 1 request/second, and stops cleanly at the time budget. Progress is checkpointed,
so the next run continues where this one stopped. Output: harvester/cache/extreme_index.json
mapping MusicBrainz artist id -> genre bucket.

The index is a DISCOVERY FILTER, not a genre authority. Harsh noise / power electronics are
deliberately included even though Metal Archives does not cover them.
"""
import argparse
import json
import pathlib
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent
INDEX_FILE = ROOT / "cache" / "extreme_index.json"
STATE_FILE = ROOT / "cache" / "extreme_index_state.json"
SEARCH = "https://musicbrainz.org/ws/2/artist?query={q}&limit=100&offset={o}&fmt=json"
USER_AGENT = "IEMLM-harvester/2.0 (https://map.nuclearabominations.com)"

# Search tag -> bucket. Only artists carrying one of these EXACT tags are kept.
TAGS = {
    "death metal": "death metal", "brutal death metal": "death metal", "technical death metal": "death metal",
    "melodic death metal": "death metal", "old school death metal": "death metal", "deathcore": "death metal",
    "black metal": "black metal", "war metal": "black metal", "blackened death metal": "black metal",
    "atmospheric black metal": "black metal", "raw black metal": "black metal",
    "thrash metal": "thrash metal", "speed metal": "thrash metal", "crossover thrash": "thrash metal",
    "grindcore": "grindcore", "goregrind": "grindcore", "deathgrind": "grindcore", "pornogrind": "grindcore",
    "noisegrind": "grindcore",
    "harsh noise": "noise/experimental", "harsh noise wall": "noise/experimental", "noise": "noise/experimental",
    "power electronics": "noise/experimental", "death industrial": "noise/experimental",
}
PRIORITY = ["grindcore", "black metal", "death metal", "thrash metal", "noise/experimental"]


def fetch(url):
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError):
            time.sleep(10 * (attempt + 1))
    return None


def bucket_for(tag_names):
    found = {TAGS[t] for t in tag_names if t in TAGS}
    for b in PRIORITY:  # a band tagged both grindcore and death metal goes to grindcore
        if b in found:
            return b
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--time-budget-min", type=float, default=55)
    args = ap.parse_args()
    INDEX_FILE.parent.mkdir(parents=True, exist_ok=True)
    index = json.loads(INDEX_FILE.read_text()) if INDEX_FILE.exists() else {}
    state = json.loads(STATE_FILE.read_text()) if STATE_FILE.exists() else {}
    started, requests = time.monotonic(), 0

    for tag in TAGS:
        st = state.setdefault(tag, {"offset": 0, "done": False, "count": None})
        while not st["done"]:
            if (time.monotonic() - started) / 60 > args.time_budget_min:
                break
            q = urllib.parse.quote(f'tag:"{tag}"')
            data = fetch(SEARCH.format(q=q, o=st["offset"]))
            requests += 1
            time.sleep(1.1)
            if data is None:
                print(f"{tag}: MusicBrainz unavailable at offset {st['offset']}, will retry next run", flush=True)
                break
            st["count"] = data.get("count", st["count"])
            artists = data.get("artists", [])
            for a in artists:
                names = {t["name"].lower() for t in a.get("tags", []) if t.get("count", 1) > 0}
                b = bucket_for(names)
                if b:
                    prev = index.get(a["id"])
                    index[a["id"]] = b if prev is None else min(prev, b, key=PRIORITY.index)
            st["offset"] += len(artists) or 100
            if not artists or st["offset"] >= (st["count"] or 0):
                st["done"] = True
            if requests % 50 == 0:
                print(f"{requests} requests, index={len(index)}, {tag} {st['offset']}/{st['count']}", flush=True)
                INDEX_FILE.write_text(json.dumps(index, sort_keys=True))
                STATE_FILE.write_text(json.dumps(state, indent=1, sort_keys=True))
        if (time.monotonic() - started) / 60 > args.time_budget_min:
            break

    INDEX_FILE.write_text(json.dumps(index, sort_keys=True))
    STATE_FILE.write_text(json.dumps(state, indent=1, sort_keys=True))
    done = sum(1 for s in state.values() if s["done"])
    print(f"index size {len(index)}; tags complete {done}/{len(TAGS)}; requests this run {requests}", flush=True)


if __name__ == "__main__":
    main()
