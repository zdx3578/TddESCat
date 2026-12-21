"""Compare the restored Julia packet with every original invocation, preserving multiplicity and order."""
import argparse
from collections import Counter
from itertools import zip_longest
import json
from pathlib import Path

from scripts.v20_target_audit import require
from scripts.v21_query_roles import QueryRoles
from tests.bench.v14_computation_process import digest


def public_scopes(public):
    for file in sorted((public / "decisions").glob("*.json")):
        batch = json.loads(file.read_bytes()).get("query_batch", {})
        scopes = [effect["contract"] for attempt in batch.get("attempts", ()) for binding in attempt["bindings"]
                  for rejected in binding["rejections"] for effect in (rejected["evidence"] or {}).get("effects", ())
                  if "contract" in effect]
        if scopes:
            yield file.name, scopes


def compare(public, path):
    counts = Counter()
    with path.open() as rows:
        for original, line in zip_longest(public_scopes(public), rows):
            require(original and line, "Lost or extra dispatch")
            command, scopes = original
            record = json.loads(line)
            packet = record["packet"]
            require(record["command"] == command and record["source"] == digest(dict(scopes=scopes))
                    and record["id"] == digest(packet), "Wrong replay prefix or packet")
            library = packet["role_library"]
            reader = QueryRoles(dict(effect_query_version=2, role_library=library))
            raw = dict(evidence=dict(effects=[dict(search={}, contract=c) for c in packet["scopes"]]))
            effects = reader.restore(raw)["evidence"]["effects"]
            reader.finish()
            require(digest([e["contract"] for e in effects]) == digest(scopes), "Changed read scope")
            counts.update(commands=1, calls=len(scopes), references=sum(len(c["language"]) for c in scopes),
                          roles=len(library["roles"]), languages=len(library["languages"]), states=len(library["states"]))
    require(counts["calls"], "No scope to compare")
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", type=Path)
    parser.add_argument("packet", type=Path)
    args = parser.parse_args()
    print(json.dumps(compare(args.public, args.packet)))
