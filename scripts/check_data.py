#!/usr/bin/env python3
"""Validate the data bundle in data/ before publishing. Exit code 1 on failure."""
import hashlib
import json
import pathlib
import sys

DATA = pathlib.Path(__file__).resolve().parent.parent / "data"
errors = []

manifest = json.loads((DATA / "manifest.json").read_text(encoding="utf-8"))
for name, digest in manifest.get("files", {}).items():
    actual = hashlib.sha256((DATA / name).read_bytes()).hexdigest()
    if actual != digest:
        errors.append(f"{name}: sha256 {actual} != manifest {digest}")

doc = json.loads((DATA / "concerts.json").read_text(encoding="utf-8"))
concerts = doc.get("concerts", [])
perfs = [p for c in concerts for p in c["performances"]]
counts = manifest.get("counts", {})
if len(concerts) != counts.get("concerts"):
    errors.append(f"concerts {len(concerts)} != manifest {counts.get('concerts')}")
if len(perfs) != counts.get("performances"):
    errors.append(f"performances {len(perfs)} != manifest {counts.get('performances')}")

ids = [p["event_id"] for p in perfs]
if len(ids) != len(set(ids)):
    errors.append("duplicate event_id values")
for c in concerts:
    if str(c["year"]) != c["date"][:4]:
        errors.append(f"{c['id']}: year/date mismatch")
    if (c["lat"] is None) != (c["lon"] is None):
        errors.append(f"{c['id']}: incomplete coordinates")
    for p in c["performances"]:
        if not str(p.get("source_url", "")).startswith(("http://", "https://")):
            errors.append(f"{p['event_id']}: missing source URL")

mapped = sum(1 for c in concerts if c["lat"] is not None)
print(f"{len(concerts)} concerts, {len(perfs)} performances, {mapped} mapped, {len(concerts) - mapped} unmapped")
if errors:
    print("\n".join(errors))
    sys.exit(1)
print("OK")
