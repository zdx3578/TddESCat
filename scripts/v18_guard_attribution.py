"""Independent guard credit across all rival outputs of one ordinary dispatch."""
from collections import defaultdict

from scripts.v14_effect_alternatives import outside_confirmation_sources
from tests.bench.v14_numeric_process import digest


def group_verdict(readings):
    """Only an independently readable, unanimous group can change a method."""
    if not readings:
        return "unresolved"
    evidence = {(r["status"], digest(r["actual"])) for r in readings}
    if (len(evidence) != 1 or any(not r["eligible"] or r["actual"] is None for r in readings)
            or readings[0]["status"] not in ("supported", "refuted")):
        return "unresolved"
    return readings[0]["status"]


def guard_attributions(declarations, outcomes, groups, event):
    """Preserve local contradictions even if none can be attributed to the method."""
    by_guard = defaultdict(list)
    for q in declarations:
        reads = q.get("relation_reads", ())
        if len(reads) != 1 or q["semantics"] != "sufficient" or q["guard"] == "disproven":
            continue
        read, = reads
        origin = read.get("method_origin") or {}
        if (not isinstance(origin.get("scope"), str) or len(read.get("methods", ())) != 1
                or read["truth"] != "proven" or q["port"] != read["port"]):
            continue
        key = digest([q["definition_version"], q["port"], q["channel"], q["predicate"],
                      digest(q["operand"]), read["certificate"], read["definition"]])
        result = outcomes[q["query_ref"]]
        sources = set(q["reads"]).union(origin.get("ordering_reads", ()))
        independent = result["independent"] is True and bool(q["reads"]) and outside_confirmation_sources(
            groups, event, sources)
        eligible = (independent and result["observable"] is True and q["guard"] == "proven"
                    and q["holds"] is True and q["value"] is not None and (result["status"] == "refuted"
                    or result["status"] == "supported" and result["joint_status"] == "established"))
        by_guard[key].append(dict(query=q["query_ref"], actual=result["actual"],
                                  status=result["status"], eligible=eligible))
    claims = {}
    for key, readings in by_guard.items():
        summary = dict(group=key, count=len(readings), verdict=group_verdict(readings))
        for item in readings:
            if item["query"] in claims:
                raise ValueError("Guard attribution repeated a query in its original dispatch")
            claims[item["query"]] = summary
    return claims
