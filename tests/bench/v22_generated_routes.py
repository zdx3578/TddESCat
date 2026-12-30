"""Re-read the actual Julia/GAP experiment and preparation receipts, including negative cases."""

from copy import deepcopy
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT/"python/src"), str(ROOT/"scripts")]
from scripts.v22_generated_reads import original  # noqa: E402
from scripts.v22_generated_routes import RouteReview, summary, verify_service  # noqa: E402


def replay(rows):
    audit = RouteReview()
    history, steps = [], []
    for n, r in enumerate(rows, 1):
        event, prior, data, decision, check = (r[k] for k in ("event", "prior", "data", "decision", "check"))
        result = audit.verify(event, decision, check, prior, data, "continuous", history, n, f"p{n}")
        if result["companion"]:
            from tests.bench.v14_program_process import Fairness
            # The fixture carries a protected confirmation into round 2.
            # The public verifier recomputes its removal, vote and winner.
            fairness = Fairness()
            fairness.round_number = 2
            offers = decision["task_arbitration"]["candidates"]
            fairness.remaining = {p["question"]: p for p in offers if p["source"] == "repeat_confirmation"}
            evidence = []
            fairness.consume(event, decision, check, SimpleNamespace(record=lambda *x: evidence.append(x)))
            if fairness.remaining or not evidence or result["changed"] or result["mode"] != "replicated":
                raise ValueError("companion changed the vote, opportunity or scheduled comparison")
        for contract in decision["task_arbitration"]["contracts"]:
            if "generated_probe" in contract:
                expected = verify_service(decision, contract, event, check)
                if expected != ("resolved", "generated_response"):
                    raise ValueError("unbound service")
        steps.append(dict(generated_route=result))
        history.append(original(event, result["selected"], np.asarray(prior["frame"][-1]).ravel(),
                                [np.asarray(f).ravel() for f in data["frame"]]))
    return summary(steps), audit.scheduled


def verify(sequence):
    scores, tasks = replay(sequence)
    if not scores["paired"] == len(tasks) > 0 or scores["changed"] <= 0:
        raise ValueError("missing generated contrast")
    tested = 0

    def reject(index, alter):
        nonlocal tested
        candidate = deepcopy(sequence)
        alter(candidate[index])
        try:
            replay(candidate)
        except ValueError:
            tested += 1
            return
        raise ValueError("accepted tampered raw reading or hidden predecessor")

    for i, r in enumerate(sequence):
        issue = r["decision"]["generated_route"]
        reject(i, lambda t: t["decision"]["generated_route"].pop("rebind"))
        reject(i, lambda t: t["decision"]["generated_route"]["rebind"].update(event="future"))
        reject(i, lambda t: t["decision"]["generated_route"]["rebind"].update(status="refused"))
        if issue["rebind"]["status"] == "natural":
            reject(i, lambda t: t["decision"]["generated_route"]["rebind"].update(failures=[[4, 1, 1, 2]]))
        if "rested" in issue:
            reject(i, lambda t: t["decision"]["generated_route"].pop("rested"))
            reject(i, lambda t: t["decision"]["generated_route"]["rested"].append({"event": "future"}))
        if "valuation" in issue:
            reject(i, lambda t: t["decision"].pop("step_review_version"))
            reject(i, lambda t: t["decision"]["generated_route"].pop("valuation"))
            reject(i, lambda t: t["decision"]["generated_route"]["valuation"].update(authority=True))
            reject(i, lambda t: t["check"]["generated_route"].pop("valuation"))
            paid = r["check"]["generated_route"]["valuation"]
            if paid["completed"]:
                reject(i, lambda t: t["check"]["generated_route"]["valuation"]["completed"].clear())
                reject(i, lambda t: t["check"]["generated_route"]["valuation"]["completed"][0].update(net=77))
                reject(i, lambda t: t["check"]["generated_route"]["valuation"]["completed"][0].update(actions=0))
                reject(i, lambda t: t["check"]["generated_route"]["valuation"]["completed"][0].update(windows=-1))
            if paid["unpriced"]:
                reject(i, lambda t: t["check"]["generated_route"]["valuation"]["unpriced"].clear())
        if "reconsidered" in issue:
            reject(i, lambda t: t["decision"]["generated_route"].pop("reconsidered"))
            reject(i, lambda t: t["decision"]["generated_route"].update(reconsidered={"redirect": "invented"}))
            reject(i, lambda t: t["check"]["generated_route"]["handoff"].pop("outcome"))
            reject(i, lambda t: t["check"]["generated_route"]["handoff"].update(outcome={"net": 99}))
            if r["check"]["generated_route"]["handoff"]["outcome"]:
                reject(i, lambda t: t["check"]["generated_route"]["handoff"]["outcome"].update(event="past"))
                reject(i, lambda t: t["check"]["generated_route"]["handoff"]["outcome"].update(net=77))
        if issue.get("companion"):
            reject(i, lambda t: t["decision"]["generated_route"].update(companion=False))
            reject(i, lambda t: t["decision"]["generated_route"].pop("companion"))
            reject(i, lambda t: t["decision"]["task_arbitration"]["ranking_ready"].append(issue["question"]))
            reject(i, lambda t: t["decision"]["task_arbitration"]["served"].append(issue["question"]))
        if issue.get("answered"):
            reject(i, lambda t: t["decision"]["generated_route"]["answered"].clear())
            reject(i, lambda t: t["decision"]["generated_route"]["answered"][0].update(event="future"))
            reject(i, lambda t: t["decision"]["generated_route"]["answered"][0].update(predecessor="other"))
            reject(i, lambda t: t["decision"]["generated_route"].pop("answered"))
        if not issue["served"]:
            continue
        reject(i, lambda t: t["decision"]["generated_route"].update(changed=not issue["changed"]))
        reject(i, lambda t: t["decision"]["generated_route"]["offer"]["effect"]["members"].pop())
        reject(i, lambda t: t["decision"]["generated_route"]["offer"].update(proof="forged"))
        reject(i, lambda t: t["check"]["generated_route"]["handoff"].update(status="forged"))
        reject(i, lambda t: t["check"]["generated_route"].update(progress=77))
        reject(i, lambda t: t["decision"]["generated_route"]["reads"].append("future"))
        reject(i, lambda t: t["data"]["frame"][-1][0].__setitem__(0, 123))
        if issue["offer"]["kind"] == "prepare":
            reject(i, lambda t: t["decision"]["generated_route"]["offer"]["plan"]["candidates"].append([6, 7, 3]))
            reject(i, lambda t: t["decision"]["generated_route"]["offer"]["plan"]["unknown"].append([5, -1, -1]))
            reject(i, lambda t: t["decision"]["generated_route"]["offer"]["plan"]["possible"].append([5, -1, -1]))
            reject(i, lambda t: t["decision"]["generated_route"]["offer"]["effect"].pop("guard_witnesses"))
        if issue["offer"]["kind"] == "experiment":
            reject(i, lambda t: t["decision"]["generated_route"]["offer"]["trial"]["risk"].update(gain=4.123))
    if not tested:
        raise ValueError("no paid declaration available")
    return dict(counts=scores, destructive=tested)


def main():
    sequences = json.loads(Path(sys.argv[1]).read_text())
    results = [verify(sequence) for sequence in sequences]
    if not any(r["counts"]["handoff_executed"] for r in results):
        raise ValueError("no successful protected two-step continuation")
    if not any(r["counts"]["changed_experiment"] for r in results):
        raise ValueError("missing same-prefix experimental change")
    if len(sequences) >= 3 and not any(r["counts"]["companions"] for r in results):
        raise ValueError("missing passive same-command observation")
    print(json.dumps(results, sort_keys=True))


if __name__ == "__main__":
    main()
