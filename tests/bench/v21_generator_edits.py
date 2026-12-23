"""Replay already-audited phase-rule examples, without using the held-out games."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

from scripts.v21_effect_invention import PORTS, digest, require
from scripts.v21_generator_edits import verify_derivation


def phase_question(cuts):
    names = {}
    prices = {}
    resources = []
    for entry in PORTS:
        row = []
        for label, price in entry["inputs"]:
            require(prices.setdefault(label, price) == price, "Changed index price")
            row.append(names.setdefault(label, len(names)+1))
        resources.append(sorted(set(row)))
    return dict(rows=cuts, costs=[x["cost"] for x in PORTS], resources=resources, prices=list(prices.values()))


def verify(data, report):
    rows = report["data"]
    inputs = iter(zip(rows["rows"], rows["sources"], strict=True))
    seen = set()
    offered = 0
    for i, section in enumerate(data, 1):
        for j, row in enumerate(section["rows"], 1):
            for k, image in enumerate(row["judgment"]["generation"]["accepted"], 1):
                offered += 1
                route = image["path"]["route"]
                q = phase_question([w["cut"] for w in route["conflict"]])
                key = section["game"], digest(q)
                if key in seen:
                    continue
                seen.add(key)
                sample, source = next(inputs)
                require(source == dict(i=i, j=j, k=k, image=image["definition"]) and sample["q"] == q
                        and sample["trace"]["selected"] == route["selected"] and sample["order"] == len(seen)
                        and sample["root"] == "archive-"+digest(section["game"]), "Unbound phase question")
    require(next(inputs, None) is None and rows["offered"] == offered, "Changed opportunity set")
    verify_derivation(report["old"], report["observed"], rows["rows"])
    stats = report["observed"].get("comparison", {}).get("summary", {})
    return dict(offered=offered, unique_inputs=len(seen), roots=len({r["root"] for r in rows["rows"]}),
                status=report["observed"]["status"], work=report["observed"]["work"],
                states_avoided=sum(g["states"] for g in stats.values()),
                extensions_avoided=sum(g["extensions"] for g in stats.values()), ns=report["ns"], bytes=report["bytes"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    raw = args.source.read_bytes()
    report = json.loads(args.report.read_bytes())
    require(sha256(raw).hexdigest() == report["source"], "Changed development archive")
    print(json.dumps(verify(json.loads(raw), report), sort_keys=True))
