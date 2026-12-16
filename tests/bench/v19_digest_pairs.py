"""Export only the plain verdicts used by audit_digest_pairs.jl from sealed graph pages."""
import argparse
import json
from pathlib import Path

from scripts.v14_public_prefix import public_blob
from scripts.v18_numeric_dispatch import DispatchGraph, require


def export(public, journal, output):
    manifest = json.loads(journal.read_bytes())["manifest"]
    raw = json.loads(public_blob(public, manifest))
    view = DispatchGraph(raw["graph"], lambda ref: public_blob(public, ref))
    run = view.named(view.named(view.root)["run"])
    state = view.named(run["state"])
    _, kind, fields = view.node(state["knowledge"], "struct")
    require(view.type_name(kind) == "OnlineKnowledge", "Unknown knowledge schema")
    table = fields[16]
    count = 0
    with output.open("x") as stream:
        for (a, b), value in view.digest_pairs(table):
            item = view.named(value)
            require(set(item) == {"status", "event"} and item["status"][0] == "symbol" and
                    isinstance(item["event"], str), "Richer feedback cannot be reduced to a verdict")
            print(json.dumps([a, b, item["status"][1], item["event"]]), file=stream)
            count += 1
    return dict(manifest=manifest, layout=view.node(table)[0], rows=count)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("public", "journal", "output"):
        parser.add_argument(name, type=Path)
    print(json.dumps(export(**vars(parser.parse_args()))))
