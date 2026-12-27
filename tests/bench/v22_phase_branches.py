"""Reconstruct conditional phase branches from the exported pre-action frames."""

from copy import deepcopy
import json
from pathlib import Path
import sys

sys.path[:0] = [str(Path(__file__).resolve().parents[2])]
from scripts.v21_effect_invention import InventionAudit, canonical, digest, emitted_rows, require


def verify(data):
    audit = InventionAudit()
    trace = data["entries"]
    activities = {}
    for prior, current, out in zip(trace[:-1], trace[1:], data["outputs"], strict=True):
        frame = prior["observation"]["frame"][-1]
        event, frames = current["event"], current["observation"]["frame"]
        require(event["before_ref"] == prior["event"]["event_id"], "Crossed a phase predecessor")
        command = (event["action"]["id"], -1, -1)
        context = prior["event"], prior["observation"]
        selected = audit.prepare(out["decision"], command, context, False, admitted_only=True)
        judged = audit.judge(selected, event, frame, frames, "continuous")
        row = out["result"]
        require(canonical(judged) == canonical({k: row[k] for k in judged}), "Different phase receipts")
        ref = event["event_id"]
        audit.groups[ref] = ref
        actions = audit.graduate(event, judged["parts"], frame, frames, branches=True)
        require(actions == row["generation"]["decisions"], "Paid another guard")
        source = dict(before=event["before_ref"], event=ref)
        audit.history.append((command, source, frame, frames))
        audience = selected["trace"]["parts"] if selected else []
        audit.validate_generation(row["generation"], command, audience=audience)
        if command[0] == 1:
            activities[ref] = {a["definition"]: a["status"] for a in actions}
    a, b, c, d = (activities[k] for k in ("e6", "e8", "e12", "e14"))
    require(len(a) == 2 and set(a.values()) == {"admitted"}, "Missing sibling admissions")
    require(a.keys() == b.keys() and sorted(b.values()) == ["refuted", "used"], "Not a local revision")
    survivor, = (k for k in b if b[k] == "used")
    replacement, = c.keys() - b.keys()
    require(c == {survivor: "used", replacement: "admitted"} and c.keys() == d.keys()
            and set(d.values()) == {"used"}, "Unverified recovery")
    return dict(events=len(data["outputs"]), versions=audit.counts["versions"], retained=survivor,
                revised=replacement, final=d)


def adverse(data):
    faults = ("source", "siblings", "method", "payment", "prefix", "trial", "mixed")
    for poison in faults:
        forged = deepcopy(data)
        induction = forged["outputs"][2]["result"]["generation"]
        if poison == "source":
            induction["accepted"][0]["sources"][0]["event"] = "later"
        elif poison == "siblings":
            induction["paths"][0]["siblings"].pop()
        elif poison == "method":
            induction["instances"][0]["program"] = "other"
        elif poison == "payment":
            forged["outputs"][6]["result"]["generation"]["decisions"][0]["status"] = "unreadable"
        elif poison in ("trial", "mixed"):
            index = 4 if poison == "trial" else 10
            response = next(c["response"] for c in forged["outputs"][index]["decision"]["menu"]["calls"]
                            if c["command"][0] == 1)
            frame = forged["entries"][index]["observation"]["frame"][-1]
            relation = emitted_rows(frame, 0, response["trace"]["parts"])
            if relation == response["relations"][0]:
                raise ValueError("No trial to substitute")
            response["relations"] = [relation]
            response.pop("seal")
            response["seal"] = digest(response)
        else:
            forged["entries"][-1]["event"]["before_ref"] = "e1"
        try:
            verify(forged)
        except ValueError:
            continue
        raise ValueError("Unrejected phase substitution " + poison)
    return len(faults)


if __name__ == "__main__":
    rows = json.loads(Path(sys.argv[1]).read_bytes())
    print(json.dumps(dict(**verify(rows), faults=adverse(rows)), sort_keys=True))
