"""Reconcile every changed row and every skipped page against the original chain."""
from collections import Counter
import json
from pathlib import Path
import sys
from time import perf_counter_ns

from scripts.v14_public_prefix import public_blob
from scripts.v19_cognitive_pages import decoded_page, require
from tests.bench.v18_checkpoint_costs import checked_pages


def reconcile(public, directory):
    comparison = json.loads((directory / "repack.json").read_bytes())
    packed = directory / "packed"
    previous = parent = None
    pages = {}
    counts = Counter()
    costs = {"legacy": Counter(), "packed": Counter()}
    for row in comparison["rows"]:
        ref = row["ref"]
        record = json.loads(public_blob(public, ref))
        graph = record["graph"]
        require(record["parent"] == parent and record["sequence"] == row["sequence"] and
                row["phase"] == record["changes"]["phase"], "Changed checkpoint prefix")
        checked_pages(graph, record["changes"], previous)
        parent, previous = ref, graph
        changed = record["changes"]["changed_pages"]
        delta = {int(i): value for i, value in row["descriptors"].items()}
        require(delta.keys() <= set(changed), "Unreported page substitution")
        pages.update(delta)
        require(len(pages) == len(graph["pages"]), "Incomplete page directory")
        blocks = {"legacy": {}, "packed": {}}
        observed = 0
        for i in changed:
            def read(arm):
                page, folder = (pages[i], packed) if arm == "packed" else (graph["pages"][i - 1], public)
                start = perf_counter_ns()
                result = decoded_page(page, lambda key: public_blob(folder, key), blocks[arm])
                costs[arm]["reread_ns"] += perf_counter_ns() - start
                return result

            source, restored = read("legacy"), read("packed")
            # Dict order is immaterial. Retain every tuple position, type and
            # ordered dictionary entry including unreachable physical slots.
            require(json.dumps(source, sort_keys=True) == json.dumps(restored, sort_keys=True),
                    f"Page changed at {ref} / {i}")
            observed += len(source)
        require(row["observed"] == observed, "Original row count changed")
        counts.update(roots=1, compared_pages=len(changed), compared_rows=observed)
        counts.update(row["storage"])
        for arm, cost in costs.items():
            cost.update(row[arm])
            descriptors = graph["pages"] if arm == "legacy" else [pages[i] for i in range(1, len(pages) + 1)]
            cost["page_directory_bytes"] += len(json.dumps(descriptors, separators=(",", ":")).encode())
    require(parent == json.loads((public / "learning/cognitive-current.json").read_bytes())["manifest"],
            "Probe stopped before the latest committed root")
    for arm in costs:
        blobs = list((directory / arm / "blobs").iterdir())
        require(comparison[arm] == dict(count=len(blobs), bytes=sum(f.stat().st_size for f in blobs)),
                "Blob accounting changed")
    return dict(root=parent, counts=counts, costs=costs,
                blobs={arm: comparison[arm] for arm in costs})


if __name__ == "__main__":
    print(json.dumps(reconcile(*map(Path, sys.argv[1:])), indent=2))
