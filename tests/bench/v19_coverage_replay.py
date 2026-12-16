"""Verify a candidate coverage view against complete historical, indexed public checks."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path

from scripts.v14_public_prefix import coverage_triples, effect_declaration_rows, read_public_check


def audit(public, inventory, command, verdict_dir=None):
    def read(folder):
        name = f"{folder}/{command}.json"
        data = (public / name).read_bytes()
        item = inventory["public/" + name]
        if len(data) != item["bytes"] or sha256(data).hexdigest() != item["sha256"]:
            raise ValueError(f"Changed historical input {name}")
        return json.loads(data), item

    seal, _ = read("commands")
    decision, source = read("decisions")
    check, raw = read("checks")
    digest = seal["dispatch"]["decision_sha256"]
    if digest != source["sha256"] or decision["command_id"] != command:
        raise ValueError("Wrong sealed decision")
    old = check["coverage"]["queries"]
    if not isinstance(old, list):
        raise ValueError("Expected a fully expanded original")
    view = dict(format="sealed-effect-coverage/v1", decision_sha256=digest, count=len(old))
    check["coverage"]["queries"] = view
    triples = coverage_triples(effect_declaration_rows(public, decision), check, digest)
    for i, (unit, (_, _, restored)) in enumerate(zip(old, triples, strict=True)):
        if unit != restored or unit["asserted"] is not restored["asserted"]:
            raise ValueError(f"Changed coverage unit at {i}")
    # Count only the replaced value. Other JSON members retain their original byte ranges.
    def size(x):
        return len(json.dumps(x, separators=(",", ":"), ensure_ascii=False).encode())

    before = 2 + sum(map(size, old)) + max(0, len(old) - 1)
    after = size(view)
    result = dict(command=command, decision_sha256=digest, check_sha256=raw["sha256"],
                  matched=len(old), original_check_bytes=raw["bytes"], expanded_value_bytes=before,
                  reference_bytes=after, projected_check_bytes=raw["bytes"] - before + after)
    if verdict_dir:
        filename = f"{command}.json"
        encoded = (verdict_dir / filename).read_bytes()
        recovered = read_public_check(public, filename, raw=encoded)
        if recovered["event_ref"] != check["event_ref"] or recovered["coverage"]["queries"] != view:
            raise ValueError("Verdict table changed source")
        new = json.loads(encoded)["effect_query_checks"]
        original_bytes = 1
        for i, (left, right) in enumerate(zip(check["effect_query_checks"], recovered["effect_query_checks"], strict=True)):
            if left != right or any(type(left[k]) is not type(right[k]) for k in left):
                raise ValueError(f"Changed verdict at {i}")
            original_bytes += size(left) + 1
        result.update(verdicts=len(recovered["effect_query_checks"]), templates=len(new["templates"]),
                      original_verdict_bytes=original_bytes, table_bytes=size(new), output_sha256=new["output_sha256"])
        result["projected_check_bytes"] += size(new) - original_bytes
    return result


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("public", type=Path)
    parser.add_argument("commands", nargs="+")
    parser.add_argument("--verdict-dir", type=Path)
    args = parser.parse_args()
    index = json.loads((args.public / "artifact-index.json").read_bytes())
    inventory = {r["path"]: r for r in index["files"]}
    for name in args.commands:
        print(json.dumps(audit(args.public, inventory, name, args.verdict_dir)), flush=True)
