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
MAX_OFFSET = 500
ALPHABET = "abcdefghijklmnopqrstuvwxyz0123456789"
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

    # MusicBrainz search does not page past offset 500, so big tags are split by the first
    # letters of the artist sort name ("a*", then "aa*"...) until every slice fits.
    over = lambda: (time.monotonic() - started) / 60 > args.time_budget_min
    for tag in TAGS:
        st = state.get(tag)
        if not isinstance(st, dict) or "slices" not in st:
            st = state[tag] = {"slices": {"": {"offset": 0, "count": None, "done": False}}}
        while not over():
            todo = [k for k, v in st["slices"].items() if not v["done"]]
            if not todo:
                break
            prefix = todo[0]
            sl = st["slices"][prefix]
            query = f'tag:"{tag}"' + (f" AND sortname:{prefix}*" if prefix else "")
            data = fetch(SEARCH.format(q=urllib.parse.quote(query), o=sl["offset"]))
            requests += 1
            time.sleep(1.1)
            if data is None:
                print(f"{tag} [{prefix}]: MusicBrainz unavailable at offset {sl['offset']}, retry next run", flush=True)
                break
            sl["count"] = data.get("count", 0)
            if sl["count"] > MAX_OFFSET and sl["offset"] == 0 and len(prefix) < 3:
                del st["slices"][prefix]  # too big: split into longer prefixes
                for ch in ALPHABET:
                    st["slices"][prefix + ch] = {"offset": 0, "count": None, "done": False}
                continue
            artists = data.get("artists", [])
            for a in artists:
                names = {t["name"].lower() for t in a.get("tags", []) if t.get("count", 1) > 0}
                b = bucket_for(names)
                if b:
                    prev = index.get(a["id"])
                    index[a["id"]] = b if prev is None else min(prev, b, key=PRIORITY.index)
            sl["offset"] += len(artists) or 100
            if not artists or sl["offset"] >= min(sl["count"], MAX_OFFSET):
                sl["done"] = True
            if requests % 50 == 0:
                print(f"{requests} requests, index={len(index)}, {tag} [{prefix}] {sl['offset']}/{sl['count']}", flush=True)
                INDEX_FILE.write_text(json.dumps(index, sort_keys=True))
                STATE_FILE.write_text(json.dumps(state, indent=1, sort_keys=True))
        if over():
            break

    INDEX_FILE.write_text(json.dumps(index, sort_keys=True))
    STATE_FILE.write_text(json.dumps(state, indent=1, sort_keys=True))
    done = sum(1 for s in state.values() if isinstance(s, dict) and "slices" in s and all(v["done"] for v in s["slices"].values()))
    print(f"index size {len(index)}; tags complete {done}/{len(TAGS)}; requests this run {requests}", flush=True)


if __name__ == "__main__":
    main()
