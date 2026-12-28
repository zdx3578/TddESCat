"""Locate sealed literal costs only when an actual batch appears in a dispatch."""
from collections import defaultdict
from hashlib import sha256
import json

from scripts.v14_public_prefix import read_public_file
from scripts.v22_health import identity, require
from tests.bench.v14_computation_process import digest
from tests.bench.v18_query_costs import literal_bindings, literal_cost


def charged_batches(public):
    """Keep paths only. Ordinals of other operations contribute to the rolling public commitment."""
    roots = {}
    for path in (public/"learning/compression").glob("*.json"):
        publication = public/"learning/compression-publication"/path.name
        if not publication.is_file():
            continue
        body = json.loads(read_public_file(public, path.relative_to(public))[0])
        summary = body.get("query_costs")
        if not summary:
            continue
        published = json.loads(read_public_file(public, publication.relative_to(public))[0])
        generation = summary["generation"]
        require(identity(body) == path.stem == published["id"] and published["stored_bytes"] == path.stat().st_size
                and summary["version"] == 1 and generation not in roots, "51 changed cost publication")
        roots[generation] = summary
    if not roots:
        return {}
    anchors = defaultdict(dict)
    outputs = defaultdict(list)
    for path in (public/"learning/operations").glob("*.json"):
        raw = read_public_file(public, path.relative_to(public))[0]
        if b'"query_cost"' not in raw:
            continue
        packet = json.loads(raw)
        if packet.get("family") != "query_cost" or packet.get("status") in ("omitted_size", "sample_limit"):
            continue
        body = packet["body"]
        generation, ordinal = body["generation"], body["ordinal"]
        if generation not in roots:
            continue
        require(sha256(raw).hexdigest() == path.stem and body["version"] == 1 and type(ordinal) is int and
                ordinal not in anchors[generation], "51 wrong cost request")
        anchors[generation][ordinal] = path.stem
        if packet["operation"] == "literal_batch":
            detail = body["detail"]
            outputs[packet["cutoff"], detail["request"], detail["output"]].append(path.stem)
    for generation, summary in roots.items():
        entries = anchors[generation]
        root = identity(["query-cost/v1", generation])
        require(sorted(entries) == list(range(1, len(entries)+1)) and len(entries) == summary["calls"],
                "51 missing cost position")
        for i in range(1, len(entries)+1):
            root = identity([root, entries[i]])
        require(root == summary["root"], "51 changed cost generation")
    return dict(outputs)


class Pricing:
    def __init__(self, public):
        self.public = public
        self.index = None
        self.workers = {}
        self.transactions = set()

    def apply(self, rows, arb, cutoff):
        if not any(r["delivered"] for r in rows):
            return
        if self.index is None:
            self.index = charged_batches(self.public)
        if not self.index:
            return
        bindings = literal_bindings(arb, cutoff)
        for row in rows:
            if not row["delivered"]:
                continue
            key = row["version"]
            output = digest(arb["literal_comparisons"][key])
            refs = self.index.get((cutoff, key, output), [])
            if not refs:
                continue
            charges = []
            for ref in sorted(refs):
                raw = read_public_file(self.public, "learning/operations/"+ref+".json")[0]
                require(sha256(raw).hexdigest() == ref, "51 changed cost body")
                body = json.loads(raw)["body"]
                sample = body["sample"]
                lane, work, pair, gap = literal_cost(body["detail"], cutoff, sample, bindings,
                                                      self.workers, self.transactions)
                require(lane not in ("unbound", "unscored"), "51 detached physical batch")
                charges.append(dict(ref=ref, ns=sample["wall_ns"], bridge_ns=work["bridge_ns"],
                                    allocated=sample["allocated"], pair=list(pair) if pair else None, gap=gap))
            row["costs"] = charges
            row["elapsed_ns"] = sum(c["ns"] for c in charges)
