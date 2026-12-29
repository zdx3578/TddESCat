"""Independently re-open all cursor receipts against the committed public ancestry."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys

from scripts.v14_public_prefix import public_blob, read_public_file
from scripts.v19_cognitive_pages import decoded_construction_release


def wire(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()


def review_game(source, packed):
    previous = None
    previous_owner = None
    total = Counter()
    index = sha256()
    with (packed / "observations.jsonl").open("rb") as observations:
        for line in observations:
            row = json.loads(line)
            raw = public_blob(source, row["digest"])
            original = json.loads(raw)
            if original["parent"] != previous or len(raw) != row["committed_bytes"]:
                raise ValueError("Changed public checkpoint ancestry")
            previous = row["digest"]
            release = original["knowledge_release"]
            pending = release["pending"]
            work = pending["open_construction"]
            rows = wire(work["cursors"])
            if b'"cursors":' + rows not in raw or row["sha256"] != sha256(rows).hexdigest():
                raise ValueError("Cursor bytes differ from the original checkpoint")
            marker = row["owner"]
            physical = dict(release, pending=dict(pending, open_construction=dict(work, cursors=marker)))
            logical = decoded_construction_release(physical, lambda name: public_blob(packed, name))
            if wire(logical) != wire(release) or len(rows) != row["prior_bytes"] or len(work["cursors"]) != row["rows"]:
                raise ValueError("A cursor, owner or uncommitted execution changed")
            if len(wire(marker)) != row["marker_bytes"]:
                raise ValueError("Incorrect construction owner accounting")
            if isinstance(marker, dict):
                if marker["source"]["sha256"] != row["sha256"] or marker["source"]["bytes"] != len(rows):
                    raise ValueError("Changed construction queue digest")
                if previous_owner is not None and previous_owner["source"]["sha256"] == row["sha256"]:
                    if marker != previous_owner:
                        raise ValueError("A reused queue changed its physical owner")
                    total["reuses"] += 1
                total["external"] += 1
            previous_owner = marker if isinstance(marker, dict) else None
            total["manifests"] += 1
            for key in ("committed_bytes", "rows", "prior_bytes", "marker_bytes"):
                total[key] += row[key]
            index.update(bytes.fromhex(previous))
            index.update(bytes.fromhex(row["sha256"]))
    current = json.loads(read_public_file(source, "learning/cognitive-current.json")[0])
    if previous is None or current["manifest"] != previous:
        raise ValueError("Review does not end at the published head")
    summary = json.loads((packed / "summary.json").read_bytes())
    for key in ("committed_bytes", "manifests", "rows", "prior_bytes", "marker_bytes", "reuses"):
        if total[key] != summary[key]:
            raise ValueError("Changed construction review totals")
    for name in ("blobs", "learning"):
        total[name] = sum(p.stat().st_size for p in (packed / name).rglob("*") if p.is_file())
        if total[name] != summary[name]:
            raise ValueError("Changed physical artifact cost")
    total["after_bytes"] = (total["committed_bytes"] - total["prior_bytes"] + total["marker_bytes"]
                            + total["blobs"] + total["learning"])
    return dict(totals=dict(total), ordered_sha256=index.hexdigest())


def review(base, directory, selected=()):
    games = json.loads((base / "manifest.json").read_bytes())["launch"]["games"]
    if not set(selected).issubset(games):
        raise ValueError("Unknown public game")
    results = {}
    counts = Counter()
    for name in games:
        if selected and name not in selected:
            continue
        result = review_game(base / "captures" / name / name / "public", directory / name)
        results[name] = result
        counts.update(result["totals"])
    if not results:
        raise ValueError("No committed roots verified")
    return dict(games=results, totals=dict(counts))


if __name__ == "__main__":
    print(json.dumps(review(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3:]), indent=2))
