"""Verify the pure count-definition reader at the original dispatch prefix."""
from hashlib import sha256
import json

from scripts.v18_scalar_work import natural, require
from tests.bench.v14_numeric_process import components, digest


def proof_sources(decision):
    """Index paired inputs by the same physical request as the scalar work ledger."""
    if not decision.get("count_pair_version"):
        return {}
    ledger = decision["count_settlement"]["ledger"]
    probes = ledger["definition_pairs"]
    result = {}
    for pair in probes["readers"]:
        reader = ledger["rows"][pair["position"] - 1]["reader"]
        key = (tuple(reader["action"]), reader["version"], reader["channel"])
        source = probes["inputs"][pair["input"]]
        require(result.setdefault(key, source) == source, "Repeated reader changed its frozen input")
    return result


def check_origin(source, rule, channel, branches):
    from scripts.v19_count_demand_audit import encoded

    require(source["head"] == encoded([rule, channel]).decode()[:-1] + ","
            and [p["guard"] for p in source["predicates"]] == [encoded(b).decode() for b in branches],
            "Count comparison lost its actual mechanism or predicate order")


def expand_ids(source, group, cells):
    from scripts.v19_count_demand_audit import component_verdict, encoded

    demand = group["demand"]
    terms = source["expressions"]
    predicates = source["predicates"]
    require(set(source) == {"head", "expressions", "predicates"}
            and len(predicates) == demand["guards"] and len(terms) * 2 * len(predicates) == group["active"]
            and group["withdrawn"] == 0 and demand["scope"]["absent"] is True, "Unmatched definition domain")
    rule, channel = json.loads(source["head"][:-1] + "]")
    require(channel == demand["channel"] and source["head"] == encoded([rule, channel]).decode()[:-1] + ",",
            "Count comparison belongs to another channel")
    expressions = [json.loads(t) for t in terms]
    require(all(set(e) == {"code", "ports", "guard"} and encoded(e).decode() == raw
                for e, raw in zip(expressions, terms, strict=True)), "Changed count formula encoding")
    ids = []
    unknown = 0
    for i, p in enumerate(predicates):
        branch = json.loads(p["guard"])
        require(set(p) == {"guard", "truth"} and encoded(branch).decode() == p["guard"]
                and len(branch) == int(i != 0) and p["truth"] in ("proven", "unknown_truth")
                and (i != 0 or p["truth"] == "proven"), "Invalid mixed count predicate")
        if cells is not None and branch:
            require(component_verdict(branch[0], cells) == p["truth"], "Predicate disagrees with dispatch pixels")
        unknown += p["truth"] == "unknown_truth"
        # Independent full expansion. Filter the requested identities only after
        # computing each definition over its ordered JSON syntax.
        for j, term in enumerate(expressions):
            for semantics in ("sufficient", "total"):
                key = sha256(encoded([rule, channel, branch, term, semantics])).hexdigest()
                if p["truth"] == "proven" and (i or j):
                    ids.append(key)
    require(unknown == demand["separated"] and 0 < unknown < len(predicates), "Erased unknown count predicates")
    return ids


def verify_count_pairs(ledger, requested, *, frame=None):
    from scripts.v19_count_demand_audit import component_index

    pairs = ledger.get("definition_pairs")
    require(isinstance(pairs, dict) and set(pairs) == {"readers", "inputs"}
            and len(pairs["readers"]) == len(requested), "Missing or unrequested count comparison")
    cells = component_index(components(frame)) if frame is not None and requested else None
    used = set()
    for pair, (position, group) in zip(pairs["readers"], requested, strict=True):
        require(set(pair) == {"position", "input", "eager_first", "observed", "eager", "sparse", "comparison",
                              "monitoring_ns"} and type(pair["position"]) is int and pair["position"] == position
                and pair["eager_first"] is bool(position % 2), "Changed definition reader or control order")
        key = pair["input"]
        source = pairs["inputs"].get(key)
        require(source and digest(source) == key, "Frozen definition inputs were replaced")
        used.add(key)
        ids = expand_ids(source, group, cells)
        output = digest(ids)
        part = group["demand"]["partition"]
        observed = pair["observed"]
        require(set(observed) == {"n", "output", "elapsed_ns", "capture_ns"}
                and natural(observed["n"]) and observed["n"] == part["definition_reads"] == len(ids)
                and observed["output"] == output and natural(observed["capture_ns"])
                and natural(observed["elapsed_ns"]) and observed["elapsed_ns"] <= part["definition_ns"],
                "Observed count definitions changed across freeze")
        for arm, n in (("eager", group["active"]), ("sparse", len(ids))):
            record = pair[arm]
            require(set(record) == {"generated", "output", "elapsed_ns"} and record["output"] == output
                    and natural(record["generated"]) and record["generated"] == n and natural(record["elapsed_ns"]),
                    "Definition replay lost requested identities or assigned an invented charge")
        eager, sparse = pair["eager"]["elapsed_ns"], pair["sparse"]["elapsed_ns"]
        require(natural(pair["monitoring_ns"]) and pair["monitoring_ns"] >= eager + sparse
                and type(pair["comparison"]["gross_ns"]) is int and pair["comparison"]["equivalent"] is True
                and pair["comparison"] == dict(equivalent=True, first_difference=None,
                                               gross_ns=eager - sparse, net_ns=None),
                "Whole-game or unmetered savings attributed to a definition comparison")
    require(used == pairs["inputs"].keys(), "Unreferenced definition comparison input")
    return pairs
