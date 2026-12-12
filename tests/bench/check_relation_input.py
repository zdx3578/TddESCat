"""Reconstruct the interpretation identity of a frozen relation learning job."""

import hashlib
import json
import sys
from pathlib import Path


def relation_work_identity(certificate, programs, width, entries):
    if type(width) is not int or width < 1 or not programs or len(programs) % width:
        raise ValueError("Relation input lost its comparison width")
    material = [certificate, programs[::width], sorted(entry["stable_id"] for entry in entries)]
    encoded = json.dumps(material, separators=(",", ":"), ensure_ascii=False).encode()
    return "relation-work-" + hashlib.sha256(encoded).hexdigest()


def verify_relation_input(job):
    corpus = json.loads((job / "relation-corpus.json").read_bytes())
    directory = job / "input"
    manifest = json.loads((directory / "manifest.json").read_bytes())

    def frozen(field):
        ref = manifest[field + "_file"]
        raw = (directory / ref["path"]).read_bytes()
        if len(raw) != ref["bytes"] or hashlib.sha256(raw).hexdigest() != ref["sha256"]:
            raise ValueError(f"Frozen relation input changed: {field}")
        return json.loads(raw)

    programs = frozen("programs")
    entries = frozen("initial_library")
    context = frozen("semantic_context")
    origins = sorted(
        (row for row in frozen("origins") if not row["expression_path"]),
        key=lambda row: row["program_index"],
    )
    count = len(programs)
    width = len(manifest["slot_context"])
    if not count or not width or count % width or [r["program_index"] for r in origins] != list(range(count)):
        raise ValueError("Relation input lost a source instance")
    roots = list(range(0, count, width))
    source_refs = [r["event_ref"] for r in origins[:width]]
    if [r["event_ref"] for r in origins] != source_refs * len(roots):
        raise ValueError("Relation roots use different source events")
    events = list(dict.fromkeys(source_refs))
    reads = sorted(entry["stable_id"] for entry in entries)
    identity = relation_work_identity(corpus["certificate"],programs,width,entries)
    if (
        manifest["evidence_snapshot_id"] != identity
        or corpus["interpretation"] != identity
        or corpus["source_programs"] != programs
        or corpus["roots"] != roots
        or corpus["definition_reads"] != reads
        or corpus["events"] != events
        or context["obligation_refs"] != events
        or context["consumer"] != "relation-predicate"
        or context["intent"] != "relation"
    ):
        raise ValueError("Relation interpretation changed its sources, queries or definitions")
    return identity


if __name__ == "__main__":
    for path in sys.argv[1:]:
        print(verify_relation_input(Path(path)))
