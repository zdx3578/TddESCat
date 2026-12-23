"""Independent reconstruction of observation changes from settled paired prices."""
from bisect import bisect_left
from collections import defaultdict
from fractions import Fraction
from itertools import combinations, groupby
import json
from statistics import mean

from scripts.check_v13_process import public_response
from scripts.v20_target_audit import require
from tests.bench.v21_join_replay import digest, source_table
from tests.bench.v21_member_observer import FIELDS, average, sources

LIMIT = "rows_at_most_"


def check_input_header(public, cache, source):
    # Rebind the support from its visible predecessor. No fitted values
    # or prior query outputs may provide cardinalities. Other layouts
    # have an explicit coverage gap until their own alias is reconstructed.
    scope = source["scope"]
    names = source["rights"]
    if (public is None or not names or scope[:1] != ["visible-frame"] or scope[2] != "components-exact"
            or not scope[3].startswith("color-support-") or scope[-1] != "before"):
        return False
    connectivity = next((d for d in (4, 8) if set(names) <= {f"adjacent-{d}", f"color-{d}"}), None)
    if connectivity is None:
        return False
    key = (tuple(scope), connectivity)
    if key not in cache:
        event = json.loads((public / "events" / (scope[1] + ".json")).read_bytes())
        require(event["event_id"] == source["event"] == scope[1], "Rebound header source")
        frame = public_response(public, event)["frame"][-1]
        try:
            target, edges, colors = source_table(frame, scope, connectivity)
        except ValueError:
            # A composite cannot always be recovered from a single
            # component. An unavailable interpretation earns no credit.
            cache[key] = None
        else:
            cache[key] = target, {f"adjacent-{connectivity}": len(edges[0]), f"color-{connectivity}": len(colors[0])}
    if cache[key] is None:
        return False
    target, sizes = cache[key]
    require(target == source["target"] and source["input_size"] == sum(sizes[n] for n in names),
            "Input size or target differs from the licensed public tables")
    return True


def observe(r, field):
    if field in FIELDS:
        return r["features"][FIELDS.index(field)]
    bound = field.removeprefix(LIMIT)
    require(bound.isascii() and bound.isdigit() and field == LIMIT + str(int(bound)), "Unknown input observation")
    return r["input_size"] <= int(bound)


def project(row, fields):
    return tuple(observe(row, f) for f in fields)


def grouped(rows, fields):
    items = defaultdict(list)
    for r in rows:
        items[project(r, fields)].append(r)
    return [dict(key=list(k), **average(items[k])) for k in sorted(items)]


def scope(rows):
    items = defaultdict(list)
    for r in rows:
        items[tuple(r["features"]), r["input_size"]].append(r)
    return [dict(features=list(k[0]), input_size=k[1], **average(items[k])) for k in sorted(items)]


def policy(program, approved=None):
    if approved is None:
        approved = [c for c in program["cells"] if c["ns"] > 0]
    return dict(fields=program["fields"], demand=[c["key"] for c in approved])


def price(r):
    return r["direct_ns"] - r["demand_ns"] - r["observe_ns"]


def wants(program, row):
    return list(project(row, program["fields"])) in program["demand"]


def change(a, b, rows):
    values = defaultdict(list)
    changed = 0
    for r in rows:
        delta = int(wants(b, r)) - int(wants(a, r))
        values[r["group"]].append(delta * price(r))
        changed += abs(delta)
    totals = [Fraction(sum(xs), len(xs)) for xs in values.values()]
    return dict(ns=round(mean(totals)), changed=changed, better=sum(x > 0 for x in totals),
                worse=sum(x < 0 for x in totals))


def permitted(program, rows):
    trained = policy(program)
    fields = program["fields"]
    candidates = [c for c in grouped(rows, fields) if c["ns"] > 0 and c["key"] in trained["demand"]]
    if program["version"] == 1:
        return candidates
    require(program["version"] == 2, "Unknown observer version")
    approval = []
    for cell in candidates:
        values = defaultdict(int)
        for r in rows:
            if list(project(r, fields)) == cell["key"]:
                values[r["group"]] += price(r)
        if len(values) >= 2 and min(values.values()) > 0:
            approval.append(cell)
    gain = change(program["old"], policy(program, approval), rows)
    return approval if gain["better"] >= 2 and gain["worse"] == 0 and gain["ns"] > 0 else []


def first_collision(raw, fields):
    seen = {}
    for i, r in enumerate(raw):
        j = seen.setdefault(project(r, fields), i)
        if (raw[j]["ns"] > 0) != (r["ns"] > 0):
            return [j+1, i+1]
    return None


def fewest_limits(raw, fields, edges):
    # For each binary projection, opposite decisions at consecutive
    # sizes require at least one bound in [small, large). A binary tie
    # at the same size is impossible to repair with any such bound.
    ordered = sorted(raw, key=lambda r: (project(r, fields), r["input_size"]))
    bands = []
    for _, cell in groupby(ordered, key=lambda r: project(r, fields)):
        previous = next(cell)
        for current in cell:
            if (previous["ns"] > 0) != (current["ns"] > 0):
                lo, stop = (bisect_left(edges, r["input_size"]) for r in (previous, current))
                if lo == stop:
                    return None
                bands.append((lo, stop))
            previous = current
    # Cover from the right using the smallest admissible point for
    # the largest left endpoint. This also gives the first lexicographic
    # minimum cover without a powerset of numeric predicates.
    picked = []
    for lo, stop in sorted(bands, reverse=True):
        if not picked or picked[-1] >= stop:
            picked.append(lo)
    return tuple(reversed(picked))


def solve(raw, edges):
    best = None
    for n in range(len(FIELDS)+1):
        if best and n > best[0]:
            break
        for idx in combinations(range(len(FIELDS)), n):
            limits = fewest_limits(raw, [FIELDS[i] for i in idx], edges)
            if limits is None:
                continue
            keys = (*idx, *(len(FIELDS)+j for j in limits))
            score = (len(keys)+int(bool(limits)), len(keys), keys)
            if best is None or score < best:
                best = score
    require(best is not None, "No refinement can explain the sample")
    names = [*FIELDS, *(LIMIT+str(v) for v in edges)]
    return [names[i] for i in best[2]]


def verify_witnesses(raw, fields, edges, witnesses):
    names = [*FIELDS, *(LIMIT+str(v) for v in edges)]
    cuts = []
    for w in witnesses:
        chosen = w["omitted"]
        require(chosen == sorted(set(chosen)) and all(1 <= v <= len(names) for v in chosen)
                and all(not cut.isdisjoint(chosen) for cut in cuts), "Invalid earlier observation")
        conflict = first_collision(raw, [names[i-1] for i in chosen])
        require(conflict and w["conflict"] == conflict, "Lost first price contradiction")
        a, b = [raw[i-1] for i in conflict]
        cut = [i for i, f in enumerate(names, 1) if observe(a, f) != observe(b, f)]
        require(cut and w["cut"] == cut, "Fabricated observation difference")
        cuts.append(set(cut))
    require((not fields or cuts) and not first_collision(raw, fields), "Incomplete repair evidence")


def derive(program, rows, approved=None):
    raw = scope(rows)
    collision = first_collision(raw, program["fields"])
    if not collision:
        return "no_distinction", None
    edges = sorted({a["input_size"] for a, b in zip(raw, raw[1:])
                    if a["features"] == b["features"] and (a["ns"] > 0) != (b["ns"] > 0)})
    if len(rows) + len(raw) * (len(FIELDS)+len(edges)) >= 100000:
        return "work_limit", None
    fields = solve(raw, edges)
    old = policy(program, approved)
    body = {k: program[k] for k in ("family", "handler", "caller")}
    body.update(version=2, fields=fields, cells=grouped(rows, fields), old=old, parent=program["definition"],
                source=sources(rows), through=max(r["order"] for r in rows))
    gain = change(old, policy(body), rows)
    if gain["ns"] <= 0 or not gain["changed"]:
        return "no_improvement", None
    body["definition"] = digest(body)
    return "candidate", dict(collision=collision, thresholds=edges, program=body, change=gain)


def revision_cause(state):
    if state["phase"] not in ("validation", "ready"):
        return None
    program, validation, audit = (state[k] for k in ("program", "validation", "audit"))
    if len({r["group"] for r in validation}) < 2:
        return None
    if state["phase"] == "validation" and not audit and not permitted(program, validation):
        return "no_verified_saving"
    if state["phase"] != "ready" or not audit:
        return None
    keys = policy(program, state["approval"]["approved"])["demand"]
    prices = grouped(audit, program["fields"])
    if any(s["ns"] <= 0 and s["key"] in keys for s in prices):
        return "measured_regression"
    if any(s["ns"] > 0 and s["groups"] >= 2 and s["key"] not in keys for s in prices):
        return "repeated_miss"
    return None


def revision(state, activity, event):
    program = state["program"]
    reason = revision_cause(state)
    discovery, validation, audit = (state[k] for k in ("discovery", "validation", "audit"))
    expected = dict(parent=program["definition"], discovery=len(discovery), validation=len(validation),
                    audit=len(audit), reason=reason)
    require(reason and activity["entry"] == expected and activity["event"] == event["event_id"]
            and type(activity["ns"]) is int and activity["ns"] > 0 and type(activity["bytes"]) is int
            and activity["bytes"] >= 0, "Unlicensed correction or rebound ancestor")
    rows = discovery + validation + audit
    prior = state["approval"]["approved"] if state["phase"] == "ready" else None
    status, result = derive(program, rows, prior)
    detail = activity["detail"]
    # A bounded Julia search can exhaust its budget even if the separate
    # interval solver can find a solution. This status never gives credit.
    if activity["status"] == "work_limit":
        require(detail is None, "Unverified observer published")
        return
    require(activity["status"] == status, "Different observation change")
    if result is None:
        require(detail is None, "Released an unresolved observer")
        return
    require(0 < detail["work"] <= 100000 and {k: v for k, v in detail.items() if k not in ("work", "witness")} == result,
            "Wrong minimum readings or projected saving")
    verify_witnesses(scope(rows), result["program"]["fields"], result["thresholds"], detail["witness"])
    state.update(program=result["program"], phase="validation", approval=None, discovery=rows, validation=[], audit=[])


class RevisionOutcomes:
    """Keep the order of publication, validation and *later* paired consumption.

    Masks are refitted on the same discovery rows, then subjected to the
    revision admission rule. The measured arm prices are held fixed. This
    comparison cannot tell us the measurement cost of an unrun observer.
    """

    def __init__(self):
        self.records = {}
        self.masked = {}

    def propose(self, event, row, program, active):
        ref = program["definition"]
        require(ref not in self.records and program["parent"] == row["entry"]["parent"],
                "Reused or rebound observer revision")
        if program["parent"] in self.records:
            self.records[program["parent"]]["retired"] = event["sequence"]
        self.records[ref] = dict(observer=ref, parent=program["parent"], generated=event["sequence"],
                                 reason=row["entry"]["reason"], parent_was_approved=active,
                                 fields=program["fields"], build_ns=row["ns"], build_bytes=row["bytes"],
                                 admitted=None, retired=None, comparisons=[], sampled_uses=[])

    def admit(self, event, state):
        program = state["program"]
        ref = program["definition"]
        if ref not in self.records:
            return
        report = self.records[ref]
        approval = state["approval"]
        require(report["admitted"] is None and report["retired"] is None and
                event["sequence"] > report["generated"] and approval["observer"] == ref,
                "An observer cannot approve itself")
        report.update(admitted=event["sequence"], approval=approval["definition"],
                      validation_groups=sorted({r["group"] for r in state["validation"]}),
                      approved=approval["approved"])
        # Keep surviving thresholds fixed and pool the discovery cells.
        # No post-admission measurement may change the masks.
        fields = program["fields"]
        edits = [("parent_fields", program["old"]["fields"])]
        edits.extend(("without_" + f, [name for name in fields if name != f]) for f in fields)
        alternatives = {}
        for name, kept in edits:
            alternative = dict(version=2, fields=kept, old=program["old"],
                               cells=grouped(state["discovery"], kept))
            alternatives[name] = policy(alternative, permitted(alternative, state["validation"]))
        self.masked[ref] = alternatives
        report["masked_policies"] = alternatives

    def retire(self, event, state):
        ref = state.get("program", {}).get("definition")
        if ref in self.records:
            self.records[ref]["retired"] = event["sequence"]

    def active_record(self, ref, approval, sequence):
        if ref not in self.records:
            return None
        report = self.records[ref]
        require(report["admitted"] is not None and report["admitted"] < sequence
                and report["approval"] == approval and report["retired"] is None, "Unlicensed revised method")
        return report

    def use(self, sequence, window, row):
        report = self.active_record(row["observer"], row["approval"], sequence)
        if report is not None:
            report["sampled_uses"].append(dict(sequence=sequence, window=window, source=row["event"],
                                               caller=row["consumer"], choice=row["choice"], values=row["values"],
                                               observed=row["observed"], proof=row["proof"]))

    def compare(self, sequence, window, state, reading, selected):
        program = state["program"]
        ref = program["definition"]
        report = self.active_record(ref, state["approval"]["definition"], sequence)
        if report is None:
            return
        licensed = policy(program, state["approval"]["approved"])
        require(wants(licensed, reading) == selected, "Changed selection after observer revision")
        prior = report["parent_was_approved"] and wants(program["old"], reading)
        result = dict(sequence=sequence, window=window, source=reading["event"], group=reading["group"],
                      key=list(project(reading, program["fields"])), rows=reading["input_size"],
                      direct_ns=reading["direct_ns"], demand_ns=reading["demand_ns"],
                      observe_ns=reading["observe_ns"], selected=selected, saving_ns=price(reading),
                      parent_selected=prior, selected_without={name: wants(p, reading)
                                                              for name, p in self.masked[ref].items()})
        report["comparisons"].append(result)

    def summary(self):
        result = []
        for record in self.records.values():
            rows = record["comparisons"]
            chosen = [r for r in rows if r["selected"]]
            masks = {}
            for key in record.get("masked_policies", {}):
                changes = [(int(r["selected"]) - int(r["selected_without"][key]), r["saving_ns"]) for r in rows]
                masks[key] = dict(changes=sum(abs(d) for d, _ in changes),
                                  fixed_price_delta_ns=sum(d * amount for d, amount in changes))
            delta = sum((int(r["selected"]) - int(r["parent_selected"])) * r["saving_ns"] for r in rows)
            result.append(dict(record, paired_selections=len(chosen), priced_groups=len({r["group"] for r in rows}),
                               paired_local_ns=sum(r["saving_ns"] for r in chosen), fixed_price_parent_delta_ns=delta,
                               masks=masks))
        return result
