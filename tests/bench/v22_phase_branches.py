"""Reconstruct conditional phase branches from the exported pre-action frames."""

from copy import deepcopy
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "python/src"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.v21_effect_invention import InventionAudit, canonical, digest, emitted_rows, require


def check_question(sample, audit, lineage, command, context):
    """Independently withdraw the surviving e6 grant for this fork only."""
    survivor, = (d for d, grant in audit.admitted.items() if grant["event"] == "e6"
                 and tuple(audit.live[d]["binding"]["command"]) == command)
    require(audit.admitted[survivor]["id"] == sample["revocation"], "Wrong suspended grant")
    source = deepcopy(audit)
    del source.admitted[survivor]
    del source.live[survivor]
    for case in ("intact", "parent", "position", "proposal", "permission", "version", "grant", "reads", "missing"):
        row = deepcopy(sample)
        decision = row["decision"]
        menu = decision["menu"]
        call, = (c for c in menu["calls"] if tuple(c["command"]) == command)
        if case == "grant":
            menu["excluded"].clear()
        candidate = dict(reason="test_generated_phase_relation", control=case == "permission",
                         question="probe", effect_probe=row["question"])
        arbitration = dict(candidates=[candidate], served=["probe"], choice=candidate)
        if case == "version":
            menu.pop("repair_version")
        elif case in ("parent", "position"):
            for token in (call, row["question"]):
                witness, = token["repairs"]
                if case == "parent":
                    witness["parent"] = survivor
                else:
                    witness["counterexample"][1] += 1
        elif case == "proposal":
            call["proposed"] = False
        elif case == "reads":
            row["question"]["reads"].remove("e8")
        elif case == "missing":
            arbitration["candidates"].clear()
        try:
            require(menu["excluded"] == [dict(definition=survivor, reason="withdrawn")], "Lost revoked definition")
            menu["excluded"].clear()
            response = source.prepare(decision, command, context, False, arbitration,
                                      admitted_only=True, repair_probes=True, lineage=lineage)
        except ValueError:
            if case == "intact":
                raise
            continue
        require(case == "intact" and all(not r["writes"] for r in response["relations"])
                and all(p["admission"] is None for p in response["trace"]["parts"]),
                "Illicit phase probe: " + case)
    return 8


def verify(data):
    from scripts.v21_scoped_claims import receipt_root
    from scripts.v22_phase_lineage import PhaseLineage, replay_uses
    audit = InventionAudit()
    repairs = PhaseLineage()
    records = []
    trace = data["entries"]
    activities = {}
    probes = 0
    for prior, current, out in zip(trace[:-1], trace[1:], data["outputs"], strict=True):
        frame = prior["observation"]["frame"][-1]
        event, frames = current["event"], current["observation"]["frame"]
        require(event["before_ref"] == prior["event"]["event_id"], "Crossed a phase predecessor")
        command = (event["action"]["id"], -1, -1)
        context = prior["event"], prior["observation"]
        selected = audit.prepare(out["decision"], command, context, False, admitted_only=True,
                                 repair_probes=data.get("phase_branch_version") == 2, lineage=repairs)
        if event["event_id"] == "e12" and data.get("phase_branch_version") == 2:
            probes = check_question(data["experiment"], audit, repairs, command, context)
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
        uses = replay_uses(event, out["decision"], row)
        records.append([event, receipt_root(event), selected, row, uses, ref, frame, frames])
        repairs.observe(*records[-1])
        if command[0] == 1:
            activities[ref] = {a["definition"]: a["status"] for a in actions}
    a, b, c, d = (activities[k] for k in ("e6", "e8", "e12", "e14"))
    require(len(a) == 2 and set(a.values()) == {"admitted"}, "Missing sibling admissions")
    require(a.keys() == b.keys() and sorted(b.values()) == ["refuted", "used"], "Not a local revision")
    survivor, = (k for k in b if b[k] == "used")
    replacement, = c.keys() - b.keys()
    require(c == {survivor: "used", replacement: "admitted"} and c.keys() == d.keys()
            and set(d.values()) == {"used"}, "Unverified recovery")
    report = repairs.report()
    link, = report["links"]
    require((link["parent"]["event"], link["failure"]["event"], link["child"]["event"],
             link["validation"]["event"], link["reuses"][0]["event"]) == ("e4", "e8", "e10", "e12", "e14")
            and link["child"]["definition"] == replacement and link["parent"]["definition"] != survivor
            and link["witnesses"] == [dict(removed=3, counterexample=[4, 1, 0], earlier=[1, 1, 0])]
            and report["independent_events"] == report["reissued_events"] == report["unique_phase_writes"] == 1
            and report["repair_outcomes"] == {"used": 1}, "Broken paid repair chain")
    return dict(events=len(data["outputs"]), versions=audit.counts["versions"], retained=survivor,
                revised=replacement, final=d, probe_controls=probes, phase_lineage=report, lineage_controls=lineage_controls(records))


def lineage_controls(records):
    """Perturb a single handoff after upstream checks, not the upstream rule generator."""
    from scripts.v22_phase_lineage import PhaseLineage

    def check(case):
        history = PhaseLineage()
        for record in deepcopy(records):
            event, _, selected, result, uses, _, *_ = record
            key = event["event_id"]
            if key == "e10":
                branch, = result["generation"]["accepted"]
                route = branch["path"]["route"]
                if case == "wrong_member":
                    route["deletions"][-1]["right"][1] += 1
                elif case == "old_read":
                    route["deletions"][-1]["removed"] = 2
                elif case == "other_origin":
                    route["deletions"][-1]["left"][0] = 5
                elif case == "lost_origin":
                    branch["sources"][1]["before"] = "different"
                elif case == "missing_port":
                    route["selected"] = [3]
                elif case == "reset":
                    history.reset()
            if key in ("e12", "e14"):
                if case == "no_calls":
                    continue
                if case == "no_targets":
                    selected["trace"]["parts"][1]["cells"] = []
                    uses.pop()
                    result["parts"][1]["status"] = "no_targets"
                    result["generation"]["decisions"][1]["status"] = "awaiting_recurrence"
            if key == "e12" and case == "grant":
                record[5] = "e10"
            if key == "e14":
                if case == "dependent":
                    record[5] = "e12"
                elif case == "missing_use":
                    uses.pop()
                elif case == "duplicate":
                    uses.append(uses[-1])
                elif case == "foreign":
                    result["parts"][1]["definition"] = "another"
                elif case == "other_provider":
                    x, y = selected["trace"]["parts"]
                    x["cells"].extend(y["cells"])
            history.observe(*record)
        return history.report()

    for case in ("wrong_member", "old_read", "other_origin", "lost_origin", "missing_port", "reset"):
        result = check(case)
        require(not result["links"] and not result["repairs"], "Spurious phase witness: " + case)
    for case in ("missing_use", "duplicate", "foreign", "grant"):
        try:
            check(case)
        except ValueError:
            continue
        raise ValueError("Unrejected phase audience: " + case)
    require(check("no_calls")["repair_outcomes"] == {"no_calls": 1}, "Missing call became evidence")
    require(check("no_targets")["repair_outcomes"] == {"awaiting_only": 1}, "Empty result became support")
    result = check("dependent")
    require(result["reissued_events"] == 1 and not result["independent_events"]
            and not result["unique_phase_writes"], "Repeated group granted credit")
    result = check("other_provider")
    require(result["independent_events"] == 1 and not result["unique_phase_writes"],
            "Shared effect granted exclusive credit")
    return 14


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
