"""Small witnesses for the offline coverage audit, after independent replay."""
from itertools import combinations

from scripts.v22_operational import require
from tests.bench.v14_computation_process import digest


def mask_test(task):
    """Delete the newly bound operands and recover a concrete collision."""
    old = (task["failure"] or {}).get("ports", ())
    ports = task["ports"]
    extra = [p for p in ports if p not in old]
    rows = task["rows"]
    for i, j in combinations(range(len(rows)), 2):
        a, b = rows[i], rows[j]
        if task["target"][i] != task["target"][j] and all(a[k] == b[k] for k in (0, *old)):
            require(any(a[k] != b[k] for k in extra), "repair has no independent separation witness")
            return dict(changed=True, masked="indistinguishable", old_ports=list(old),
                        old_key=[a[k] for k in (0, *old)], witnesses=[task["events"][v] for v in (i, j)],
                        answers=[task["target"][v] for v in (i, j)], added_ports=extra,
                        projection=[[row[k] for k in extra] for row in (a, b)])
    raise ValueError("no obstruction before a claimed repair")


def obstruction(row):
    return "revision-conflict/" + digest([row["events"], row["purpose"], row["members"]])


def representatives(seen, active, before, plan, paid):
    groups = {k: {} for k in ("conflicts", "repairs", "publications", "uses", "withdrawn",
                              "obstructions", "reopened")}

    def add(key, shape, row, **extra):
        members = row.get("members", ())
        table = groups[key]
        if shape not in table:
            sample = dict(row)
            if members:
                sample["member"] = sample.pop("members")[0]
            sample.update(extra, count=0, outputs=0)
            table[shape] = sample
        table[shape]["count"] += 1
        table[shape]["outputs"] += len(members)

    for row in paid["conflicts"]:
        add("conflicts", row["purpose"], row, id=obstruction(row))
    for row in paid["repairs"]:
        failure = row["failure"] or {}
        shape = (row["purpose"], row["origin"], row["generation"], row["new_role"], bool(row.get("sensors")))
        fields = {k: row[k] for k in ("id", "purpose", "members", "events", "origin", "scope",
                  "method", "parent", "invocation", "generation", "ports", "new_role", "unseen")}
        add("repairs", shape, fields, conflict=obstruction(row), refutation=failure.get("event"),
            old_expected=failure.get("expected"), sensors=row.get("sensors", []), **mask_test(active[row["id"]]))
    for row in paid["publications"]:
        add("publications", (row["status"], row["generation"], row["parent"]), row)
    for row in paid["uses"]:
        fresh = row["id"] not in seen and row["status"] != "unknown"
        if fresh:
            seen.add(row["id"])
        cross = row.get("cross_purpose", False)
        shape = (row["purpose"], row["generation"], row["status"], fresh, row["new_role"], row["unseen"], cross)
        add("uses", shape, row, first=fresh, cross_purpose=cross)
    for row in paid["withdrawn"]:
        add("withdrawn", (row["cause"], row["closed"]), row, source=paid["event"])
    for row in paid.get("obstructions", []):
        add("obstructions", (row["purpose"], row["status"]), row)
    for row in paid.get("reopened", []):
        add("reopened", row["status"], row)
    return dict(version=plan["version"], event=paid["event"], before=before,
                **{k: list(v.values()) for k, v in groups.items()})
