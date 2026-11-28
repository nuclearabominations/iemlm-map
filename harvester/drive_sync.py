#!/usr/bin/env python3
"""Pull/push the harvester working files from/to the Drive folder via the Apps Script bridge.

    python3 harvester/drive_sync.py pull [--year 2024]
    python3 harvester/drive_sync.py push [--year 2024]

Needs DRIVE_BRIDGE_URL and DRIVE_BRIDGE_TOKEN. Local paths map to flat Drive names:
harvester/cache/raw/IT-2024.json.gz <-> raw__IT-2024.json.gz
"""
import argparse
import base64
import json
import os
import pathlib
import sys
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent
SHARED = ["cache/extreme_index.json", "cache/extreme_index_state.json", "cache/artist_genres.json", "out/_state.json"]


def files_for(year):
    files = list(SHARED)
    if year:
        files += [f"cache/raw/IT-{year}.json.gz", f"out/IT-{year}.json"]
    return files


def drive_name(rel):
    return rel.replace("cache/raw/", "raw__").replace("cache/", "").replace("out/", "out__")


def call(url, data=None):
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"} if data else {})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["pull", "push"])
    ap.add_argument("--year", type=int)
    args = ap.parse_args()
    url, token = os.environ.get("DRIVE_BRIDGE_URL"), os.environ.get("DRIVE_BRIDGE_TOKEN")
    if not url or not token:
        sys.exit("DRIVE_BRIDGE_URL / DRIVE_BRIDGE_TOKEN not set")
    failures = 0
    for rel in files_for(args.year):
        path, name = ROOT / rel, drive_name(rel)
        try:
            if args.action == "pull":
                res = call(f"{url}?{urllib.parse.urlencode({'token': token, 'name': name})}")
                if res.get("ok"):
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(base64.b64decode(res["b64"]))
                    print(f"pulled {name} ({path.stat().st_size} bytes)")
                elif res.get("error") == "not found":
                    print(f"skip {name}: not on Drive yet")
                else:
                    failures += 1
                    print(f"error pull {name}: {res.get('error')}")
            elif path.exists():
                body = json.dumps({"token": token, "name": name, "b64": base64.b64encode(path.read_bytes()).decode()})
                res = call(url, body.encode())
                print(f"pushed {name}: {res}")
                failures += 0 if res.get("ok") else 1
        except Exception as e:  # keep going: one failed file must not lose the others
            failures += 1
            print(f"error {args.action} {name}: {e}")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
