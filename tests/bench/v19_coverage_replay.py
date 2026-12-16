"""Verify a candidate coverage view against complete historical, indexed public checks."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path

from scripts.v14_public_prefix import coverage_triples, effect_declaration_rows


def audit(public, inventory, command):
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
    return dict(command=command, decision_sha256=digest, check_sha256=raw["sha256"],
                matched=len(old), original_check_bytes=raw["bytes"], expanded_value_bytes=before,
                reference_bytes=after, projected_check_bytes=raw["bytes"] - before + after)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("public", type=Path)
    parser.add_argument("commands", nargs="+")
    args = parser.parse_args()
    index = json.loads((args.public / "artifact-index.json").read_bytes())
    inventory = {r["path"]: r for r in index["files"]}
    for name in args.commands:
        print(json.dumps(audit(args.public, inventory, name)), flush=True)
