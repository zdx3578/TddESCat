"""Check the decisions from the frozen policy-input replay, without writing to its source."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys

from scripts.v21_policy_sources import check_policy_source_result
from tests.bench.v14_construction_process import checked_policy_determinacy
from tests.bench.v14_policy_evidence import nodes


def audit(public, result):
    sequence = {f.stem: json.loads(f.read_bytes())["sequence"] for f in (public / "events").glob("*.json")}
    files = sorted((public / "learning/policy-inputs").glob("*.json"))
    if not files or [f.name for f in files] != sorted(f.name for f in result.glob("*.json")):
        raise ValueError("Missing or unregistered synthesis prefix")
    counts = Counter()
    snapshots = {f.stem for f in files}
    partitions = set()
    for f in files:
        report = json.loads((result / f.name).read_bytes())
        if report["snapshot"] != f.stem or [d["solver"] for d in report["details"]] != [True, False]:
            raise ValueError("Inconsistent solver and fallback scope")
        counts["snapshots"] += 1
        for detail in report["details"]:
            counts["typed_episodes" if detail["solver"] else "shape_episodes"] += detail["episodes"]
            for answer in detail["guards"]:
                guards = [node["layout"] for node in nodes(answer["body"]) if node["kind"] == "RelationTest"]
                if not guards:
                    raise ValueError("A conditional episode lacked a condition")
                for layout in guards:
                    if detail["solver"]:
                        if layout["determinacy"]["version"] != 4:
                            raise ValueError("Legacy guard without confirmation partition")
                        checked_policy_determinacy(public, sequence, f.stem, layout, training=answer["events"])
                    else:
                        check_policy_source_result(public, sequence, f.stem, layout, training=answer["events"])
                    counts["verified_guards"] += 1
    for f in sorted((result / "learning/operations").glob("*.json")):
        raw = f.read_bytes()
        message = json.loads(raw)
        family = message["family"]
        if family not in ("policy_sources", "policy_determinacy"):
            continue
        cutoff, body, op = message["cutoff"], message["body"], message["operation"]
        proof = body.get("determinacy", body)
        if (f.stem != sha256(raw).hexdigest() or cutoff not in snapshots or cutoff != proof["partition"]["snapshot"]):
            raise ValueError("Changed refusal scope")
        check = checked_policy_determinacy if family == "policy_determinacy" else check_policy_source_result
        check(public, sequence, cutoff, body, rejected=op)
        partitions.add(json.dumps(proof["partition"], sort_keys=True))
        counts[family + "/" + op] += 1
    return dict(counts, unique_refused_partitions=len(partitions))


if __name__ == "__main__":
    print(json.dumps(audit(*map(Path, sys.argv[1:])), sort_keys=True))
