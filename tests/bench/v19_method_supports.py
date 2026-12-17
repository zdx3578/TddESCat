"""Cross-check a Julia-generated construction publication and negative variants."""
from copy import deepcopy
from pathlib import Path
import json
import sys

from scripts.v14_public_validation import output_observation_proofs
from tests.bench.v14_numeric_process import verify_construction_methods


def check(record):
    definitions = {row["stable_id"]: row["definition"] for row in record["entries"]}
    verify_construction_methods(record, definitions)
    frozen = output_observation_proofs(None, evidence=record["evidence"], methods=record["methods"])
    proof = record["evidence"][-1]["typed_evidence"]
    method = next(m for m in record["methods"] if m.get("support_paths"))
    [path] = method["support_paths"]
    recovered = frozen.method_reads(proof)
    if recovered != set(path["reads"]) or not recovered.isdisjoint(method["reads"]):
        raise ValueError("Selected construction proof did not survive reload")


def audit(path):
    record = json.loads(path.read_bytes())
    check(record)
    cases = ("reads", "method", "missing", "duplicate", "application", "future", "training", "extra")
    for damage in cases:
        changed = deepcopy(record)
        original = next(m for m in changed["methods"] if m.get("support_paths"))
        [branch] = original["support_paths"]
        if damage == "reads":
            branch["reads"] = original["reads"]
        elif damage == "method":
            branch["id"] = original["id"]
        elif damage == "missing":
            del original["support_paths"]
        elif damage == "duplicate":
            original["support_paths"].append(branch)
        elif damage == "future":
            changed["evidence"].insert(-1, changed["evidence"].pop())
        elif damage == "training":
            changed["evidence"][-1]["typed_evidence"]["question"] = branch["questions"][0]
        else:
            use = changed["evidence"][-1]["typed_evidence"]["method_applications"][0]
            use["supports"][original["id"] if damage == "application" else "extra"] = "withdrawn"
        try:
            check(changed)
        except ValueError:
            continue
        raise AssertionError(f"Unrejected damaged support {damage}")
    return dict(verified=True, definitions=len(record["methods"]), rejected=len(cases))


if __name__ == "__main__":
    print(json.dumps(audit(Path(sys.argv[1]))))
