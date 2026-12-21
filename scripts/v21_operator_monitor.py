"""Check prequential operator judgments against the earlier public prefix."""
from fractions import Fraction

from scripts.v20_target_audit import require
from scripts.v21_receipt_dimensions import encoded
from scripts.v21_response_clocks import phase_changes


def signal(p):
    if p["status"] != "forecast":
        return p["status"]
    written = any(part["writes"] for part in p["parts"])
    if all(part["kind"] in ("strip", "clock") for part in p["parts"]):
        return "clock_advanced" if written else "clock_held"
    return "writes" if written else "held"


def rate(rows):
    return dict(observations=len(rows), changes=sum(r["changed"] for r in rows)) if rows else None


def judge(rows, p):
    command = p["command"]
    tag = signal(p)
    past = [r for r in rows if r["command"][0] == command[0]]
    return dict(version=1, before=p["before"], command=command, signal=tag, history=rate(past),
                conditioned=rate([r for r in past if r["signal"] == tag]))


def loss(reading, changed):
    if not reading or changed is None:
        return None
    n = reading["observations"]
    return dict(numerator=(n*changed-reading["changes"])**2, denominator=n*n)


def feedback(frozen, check, prior, response):
    observed = check["changed"] is not None and frozen["command"][0] != 7
    changed = prior["frame"][-1] != response["frame"][-1] if observed else None
    edits = sum(p["changes"] for p in phase_changes(prior, response)) if observed else None
    quiet = (observed and check["status"] == "supported" and edits == check["changed"]
             and frozen["signal"] in {"clock_held", "clock_advanced", "held"})
    return dict(frozen, event=check["event"], status=check["status"], changed=changed, edits=edits, quiet=quiet,
                history_loss=loss(frozen["history"], changed), conditioned_loss=loss(frozen["conditioned"], changed))


def calibration(rows):
    """Same paid outcomes for both predictors. Never pool missing or unissued outcomes."""
    n = known = paired = quiet = 0
    a = b = Fraction(0)
    for record in rows:
        n += 1
        quiet += int(record["quiet"])
        if record["changed"] is None:
            continue
        known += 1
        x, y = record["history_loss"], record["conditioned_loss"]
        if x is not None and y is not None:
            paired += 1
            a += Fraction(x["numerator"], x["denominator"])
            b += Fraction(y["numerator"], y["denominator"])
    return dict(issued=n, observed=known, paired=paired, quiet=quiet,
                public_brier=float(a/paired) if paired else None, conditioned_brier=float(b/paired) if paired else None)


class OperatorMonitorAudit:
    def __init__(self):
        self.rows = []

    def verify(self, session, decision, check, event, prior, response, required):
        version = session.get("operator_monitor_version", 0)
        enabled = session.get("response_operator_version", 0) >= 9
        require(type(version) is int and version == int(enabled), "Invalid operator monitor version")
        expected = enabled and required
        key = "operator_judgment"
        require((key in decision) == expected and (key in check) == expected, "Missing or unbound operator judgment")
        if not expected:
            self.rows.clear()
            return
        if self.rows and self.rows[-1]["event"] != event["before_ref"]:
            self.rows.clear()
        frozen = judge(self.rows, decision["response_operator"])
        require(encoded(frozen) == encoded(decision[key]), "Operator judgment used a different prefix")
        actual = feedback(frozen, check["response_operator"], prior, response)
        require(encoded(actual) == encoded(check[key]), "Unverified operator feedback or loss")
        if actual["changed"] is None:
            self.rows.clear()
        else:
            self.rows.append(actual)
