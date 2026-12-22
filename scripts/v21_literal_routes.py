"""Check the declared literal-count evaluator and unanswered scientific requests."""
from tests.bench.v14_computation_process import digest

MEANING = dict(algebra="natural_count", unit="distinct_model", domain="frozen_hypotheses",
               quantifier="complete", missing="unscored", proof="both_partitions",
               purpose="experimental_ranking")
OPERATIONS = ("compile_bool", "count_literals", "release")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def routing_version(record):
    version = record.get("literal_routing_version", 0)
    require(type(version) is int and version in (0, 1), "Unsupported literal route contract")
    return version


def check_literal_route(key, before, required, attempt, delivered):
    route = attempt["route"]
    backend, reason, absent = route["backend"], route["reason"], route["absent"]
    require(route["request"] == key and route["before"] == before and route["domain"] == digest(required["domain"])
            and route["meaning"] == MEANING and type(route["version"]) is int and route["version"] == 1,
            "Literal route crossed its evidence boundary or changed the requested meaning")
    require(absent == [op for op in OPERATIONS if op in absent] and (
        (backend == "factor_kernel" and reason == "declared_kernel" and not absent) or
        (backend == "finite_rows" and reason == ("missing_operations" if absent else "local"))),
        "Undeclared literal evaluator")
    if delivered is not None:
        require(attempt == dict(route=route, status="delivered") and delivered["backend"] == backend,
                "An unanswered literal question received a substitute")
        return
    require(backend == "factor_kernel" and attempt["owed"] == "literal_counts" and attempt["calls"],
            "Failed count omitted its outstanding question")
    calls, compiled, scope = attempt["calls"], attempt["compiled"], attempt["scope"]
    n = len(compiled)
    require(n in (0, 1, 2) and [x["scope"]["operation"] for x in calls] ==
            ["compile_bool", "compile_bool", "count_literals"][:n+1] + ["release"] * n
            and all(type(x["elapsed_ns"]) is int and x["elapsed_ns"] >= 0 for x in calls)
            and type(attempt["elapsed_ns"]) is int and attempt["elapsed_ns"] >= sum(x["elapsed_ns"] for x in calls),
            "A failed literal count lost a charged call or handle")
    last = 0
    for call in calls:
        s = call["scope"]
        require(s["snapshot"] == key and s["protocol"] == "compute/v2", "Literal call read another question")
        if s["request_id"] is None:
            require(call["execution_status"] in ("invalidated", "unsupported") and call["result"] is None,
                    "Unissued literal request claimed execution")
        else:
            require(type(s["request_id"]) is int and last < s["request_id"] and s["evidence_cutoff"] == before,
                    "Literal request order or cutoff changed")
            last = s["request_id"]
    for index, row in enumerate(compiled):
        require(calls[index]["scope"] == row["scope"] and calls[index]["execution_status"] == "completed"
                and row["scope"]["input_digest"] == required["compile_inputs"][index]
                and calls[index]["result"] == digest(row["handle"]), "Literal dependency did not compile")
        cleanup = calls[n+1+index]
        require(cleanup["scope"]["request_id"] is None or
                cleanup["scope"]["input_digest"] == digest(dict(value=row["handle"])),
                "Cleanup used another compiled handle")
    require(scope == calls[n]["scope"] and attempt["execution"] == calls[n]["execution_status"],
            "Literal failure stage changed")
    if scope["request_id"] is not None:
        target = (required["compile_inputs"][n] if n < 2 else digest(dict(
            value=compiled[0]["handle"], target=compiled[1]["handle"], semiring="natural_count",
            bits=[x["bit"] for x in required["literals"]], weights=[])))
        require(scope["input_digest"] == target, "Unanswered literal request has a different input")
    if attempt["status"] == "disagreement":
        require(n == 2 and attempt["stage"] == "verify" and attempt["execution"] == "completed"
                and attempt["completeness"] == "complete" and digest(attempt["reference"]) == digest(required["values"])
                and digest(attempt["answer"]) != digest(required["values"]) and digest(attempt["answer"]) == calls[n]["result"],
                "No independent counterexample to isolate")
    else:
        require(attempt["status"] == "unavailable" and attempt["stage"] == scope["operation"]
                and attempt["answer"] is None and attempt["reference"] is None and calls[n]["result"] is None
                and (attempt["execution"] != "completed" or attempt["completeness"] != "complete"
                     or attempt["semantic"] == "unknown"), "Unverified literal failure acquired evidence")
