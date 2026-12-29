"""Bind asynchronously produced guard evidence to its committed synthesis input."""
import json

from scripts.v14_public_prefix import public_blob, read_public_file
from scripts.v19_cognitive_pages import decoded_document
from scripts.v21_member_checkpoints import NamedGraph
from scripts.v22_evidence_effects import checkpoint
from scripts.v22_health import require


class _Input(NamedGraph):
    """A policy input contains the same named records in one authenticated, unpaged graph."""
    def __init__(self, document):
        require(document["schema_version"] == 1 and isinstance(document["nodes"], list)
                and document["nodes"], "invalid frozen policy input")
        size = len(document["nodes"])
        super().__init__(dict(nodes=size, page_size=size, root=document["root"]), None)
        self.pages[0] = document["nodes"]
        self.types = document["types"]

    def vector(self, ref):
        _, _, extent, values, _ = self.row(ref, "array")
        require(extent == [len(values)], "incomplete policy vector")
        return values

    def mapping(self, ref):
        _, _, pairs = self.row(ref, "dict")
        entries = dict(pairs)
        require(len(entries) == len(pairs), "repeated policy input key")
        return entries


def frozen_input(public, sequence, snapshot):
    """A corpus cutoff counts RelationAgenda samples, not public command identifiers."""
    require(snapshot in sequence, "foreign policy snapshot")
    path = f"learning/policy-inputs/{snapshot}.json"
    descriptor = json.loads(read_public_file(public, path)[0])
    source = _Input(decoded_document(descriptor, lambda ref: public_blob(public, ref)))
    root = source.graph["root"]
    require(source.field(root, "snapshot") == snapshot, "substituted policy input")
    _, tag, agenda = source.row(source.field(root, "agenda"), "struct")
    require(type(tag) is int and 0 < tag <= len(source.types)
            and source.types[tag-1] == ["type", "RelationAgenda"], "changed policy sample owner")
    samples = len(source.vector(agenda[1]))
    entries = source.vector(source.field(root, "entries"))
    confirmations = source.mapping(source.field(root, "confirmation_groups"))
    prefix = sorted((e for e in sequence if sequence[e] <= sequence[snapshot]), key=sequence.get)
    require(len(entries) == len(prefix) and confirmations.keys() == set(prefix), "missing policy input event")
    previous = None
    for ref, entry in zip(prefix, entries, strict=True):
        event = source.mapping(source.field(entry, "event"))
        require(event["event_id"] == ref and event["before_ref"] == previous and event["sequence"] == sequence[ref]
                and event["completion"] == "confirmed", "displaced policy prefix")
        previous = ref
    return dict(input=descriptor["sha256"], samples=samples, confirmations=confirmations)


def pending_input(public, sequence, snapshot, cutoff, source):
    """The launch must remain pending at each issue and subsequent settlement through recording."""
    require(snapshot in sequence and cutoff in sequence and sequence[snapshot] < sequence[cutoff],
            "relocated policy refusal")
    refs = sorted((e for e in sequence if sequence[snapshot] <= sequence[e] <= sequence[cutoff]), key=sequence.get)
    require(len(refs) == sequence[cutoff] - sequence[snapshot] + 1, "gap in policy synthesis")
    roots = []
    for index, ref in enumerate(refs):
        event = json.loads(read_public_file(public, f"events/{ref}.json")[0])
        require(event["event_id"] == ref and event["sequence"] == sequence[snapshot]+index
                and event["completion"] == "confirmed" and (not index or event["before_ref"] == refs[index-1]),
                "displaced policy settlement")
        for phase in ("settled", "dispatch"):
            if phase == "settled" and ref == snapshot or phase == "dispatch" and ref == cutoff:
                continue
            key, manifest = checkpoint(public, event, phase)
            graph = NamedGraph(manifest["graph"], lambda k: public_blob(public, k))
            run = graph.field(graph.graph["root"], "run")
            jobs = graph.field(run, "jobs")
            require(graph.field(jobs, "synthesis_input") == snapshot+".json",
                    "policy refusal outside its pending synthesis")
            roots.append(key)
    return dict(snapshot=snapshot, recorded_at=cutoff, input=source["input"], checkpoints=roots)


def verify_source(source, partition):
    """The measured examples must retain the confirmation roots frozen by the submitting job."""
    groups = source["confirmations"]
    require(all(ref in groups and groups[ref] == root for ref, root in partition["roots"].items()),
            "changed synthesis confirmation group")
