"""Locate archived same-screen same-command observations with differing endpoints."""
from collections import Counter, defaultdict
from pathlib import Path
import gzip
import json
import sys


def group(capture):
    counts = Counter()
    disagreements = []
    for source in sorted(capture.glob("*.jsonl.gz")):
        prefix = None
        frame = None
        history = defaultdict(list)
        with gzip.open(source, "rb") as stream:
            for line in stream:
                record = json.loads(line)
                kind = record["kind"]
                value = record["value"]
                if kind == "dispatch":
                    action = tuple(value["action"])
                    key = frame, action
                    before_menu = menu
                elif kind == "receipt":
                    frame = tuple(map(bytes, value["frame"][-1]))
                    menu = tuple(sorted(value["available_actions"]))
                elif kind == "settlement":
                    if not value.get("continuous"):
                        prefix = None
                        history.clear()
                        continue
                    position = dict(step=record["number"], prior=prefix, menu=before_menu,
                                    changed=value["changed"], windows=value["windows"])
                    for endpoint, earlier in history[key]:
                        counts["pairs"] += 1
                        if frame == endpoint:
                            continue
                        counts["different"] += 1
                        counts["same_menu"] += int(before_menu == earlier["menu"])
                        if prefix and earlier["prior"]:
                            counts["both_have_previous"] += 1
                            for field in ("command","changed","windows"):
                                if earlier["prior"][field] != prefix[field]:
                                    counts["different_prior_" + field] += 1
                        disagreements.append(dict(capture=source.name,command=action,
                                                  earlier=earlier,later=position))
                    history[key].append((frame, position))
                    prefix = dict(command=action,changed=value["changed"],windows=value["windows"])
    return dict(counts=counts,disagreements=disagreements)


print(json.dumps(group(Path(sys.argv[1])), indent=2))
