"""Compare pre-issue execution schedules to independent projected tuple semantics."""
from collections import Counter
from scripts.v22_operational import require


SCHEMES = ("cata", "para", "histo", "zygo", "ana", "apo", "futu", "hylo", "chrono")


def review_schedules(seen, ledger, plan, checks):
    costs = Counter()
    index = 0
    for call in plan["calls"]:
        if not call["method"]:
            continue
        reader = ledger.active[call["id"]]
        width = len(reader["rows"][0])
        ports = reader["ports"]
        key = reader["definition"], width, tuple(ports)
        if key in seen:
            continue
        seen.add(key)
        require(index < len(checks), "unexamined generated program")
        row = checks[index]
        index += 1
        require(row["id"] == call["id"] and row["method"] == call["method"] and
                row["width"] == width and row["ports"] == ports and
                [s["scheme"] for s in row["schedules"]] == list(SCHEMES), "wrong schedule cohort")
        value = call["inputs"][0]
        for operand in call["inputs"][1:]:
            value = [value, operand]
        sources = [call["id"] + "/" + str(i) for i in sorted([0, *ports])]
        for test in row["schedules"]:
            require(test["value"] == value == test["resumed"] and test["status"] == "evaluated" and
                    test["sources"] == sources and test["effects"] == 0 and test["unbound"] == "unknown" and
                    test["revoked"] == "withdrawn" and test["visits"] > 0 and
                    all(type(test[k]) is int and test[k] >= 0 for k in ("ns", "bytes", "visits", "reused", "hits")) and
                    (test["scheme"] != "apo" or test["hits"]), "schedule changed a value, effect or source")
            costs["schedules"] += 1
            for key in ("visits", "hits", "reused", "ns", "bytes"):
                costs[test["scheme"] + "_" + key] += test[key]
    require(index == len(checks), "unissued program entered schedule check")
    costs["schedule_programs"] = index
    return costs
