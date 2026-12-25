"""Reconstruct typed response readings and their exact joint support from public frames."""
from collections import defaultdict
from hashlib import sha256
import json

from scripts.v14_public_prefix import continuous_history, receipt_boundary
from scripts.v20_target_audit import context, require

UNITS = dict(state="game-state", progress="level", enabled="command-set", disabled="command-set",
             final_changes="pixel", onset="response-phase", last_edit="response-phase",
             returned="boolean", phases="response-phase", phase_changes="pixel-sequence")


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


SCHEMA = sha256(encoded([
    dict(name=k, role="response", unit=unit, version=1, comparison="none", frame="screen",
         clock="response", phase="indexed" if k in ("onset", "last_edit", "phase_changes") else "final",
         program=dict(op="public_receipt", field=k), uses=["experiment", "predict", "verify"])
    for k, unit in UNITS.items()])).hexdigest()


def read_dimensions(event, prior, response):
    boundary = receipt_boundary(event, prior, response)
    baseline = prior["frame"][-1]
    frames = [baseline, *response["frame"]]
    shape = list(map(len, baseline))
    comparable = boundary in ("continuous", "level_boundary")
    visible = boundary == "continuous" and all(list(map(len, f)) == shape for f in frames)

    def difference(a, b):
        return sum(v != w for x, y in zip(a, b, strict=True) for v, w in zip(x, y, strict=True))

    changes = final = None
    if visible:
        changes = [difference(left, right) for left, right in zip(frames[:-1], frames[1:], strict=True)]
        final = difference(baseline, frames[-1])
    return receipt_values(prior, response, comparable, changes, final)


def receipt_values(prior, response, comparable, changes, final):
    """Use the same port meanings when independent window counts are already available."""
    start = end = returned = None
    if changes is not None:
        indices = [i for i, v in enumerate(changes) if v]
        start, end = (indices[0], indices[-1]) if indices else (-1, -1)
        returned = bool(indices) and final == 0
    a, b = set(prior["available_actions"]) if comparable else set(), set(response["available_actions"])
    return dict(state=response["state"],
                progress=response["levels_completed"] - prior["levels_completed"] if comparable else None,
                enabled=sorted(b - a) if comparable else None, disabled=sorted(a - b) if comparable else None,
                final_changes=final, onset=start, last_edit=end, returned=returned,
                phases=len(response["frame"]), phase_changes=changes)


def classify(rows, event, actual):
    compatible, complete = [], []
    for i, row in enumerate(rows, 1):
        common = [k for k in UNITS if actual[k] is not None and row["values"][k] is not None]
        if all(actual[k] == row["values"][k] for k in common):
            compatible.append(i)
            if len(common) == len(UNITS):
                complete.append(i)
    checks = {}
    for k, current in actual.items():
        domain = [r["values"][k] for r in rows]
        checks[k] = ("no_source" if not domain else "unread" if current is None
                     else "observed" if current in domain else "open" if None in domain else "counterexample")
    joint = ("no_source" if not rows else "observed" if complete
             else "open" if compatible else "counterexample")
    return dict(event=event["event_id"], actual=actual, compatible=compatible, complete=complete,
                checks=checks, joint=joint)


class ReceiptAudit:
    def __init__(self):
        self.rows = defaultdict(dict)
        self.last = None

    def verify(self, session, decision, check, event, prior, response):
        version = session.get("receipt_dimensions_version")
        if "receipt_dimensions_version" in session:
            require(type(version) is int and version == 1, "Invalid receipt dimension version")
        enabled = version == 1 and "query_batch" in decision and not decision["query_batch"]["transfer"]
        field = "receipt_dimensions"
        require((field in decision) == enabled and (field in check) == enabled,
                "Lost or invented a receipt dimension contract")
        if not enabled or self.last != event["before_ref"]:
            self.rows.clear()
        if not enabled:
            return
        action = event["action"]
        command = (action["id"], action.get("x", -1), action.get("y", -1))
        key = context(prior), command
        rows = list(reversed(self.rows[key].values())) if 1 <= command[0] <= 6 else []
        expected = dict(version=1, schema=SCHEMA, before=event["before_ref"], context=key[0], command=command, rows=rows)
        require(encoded(decision[field]) == encoded(expected), "Changed response scope, support or command")
        actual = read_dimensions(event, prior, response)
        require(encoded(check[field]) == encoded(classify(rows, event, actual)),
                "Wrong public response reading or synthetic combination of rows")
        self.last = event["event_id"]
        if continuous_history(event, prior, response):
            code = encoded(actual)
            old = self.rows[key].pop(code, None)
            self.rows[key][code] = dict(values=actual, source=self.last, prior=event["before_ref"],
                                        multiplicity=(old["multiplicity"] if old else 0)+1)
        else:
            self.rows.clear()
