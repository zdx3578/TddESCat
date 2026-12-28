"""Historical same-command control for the contact reader. No post-hoc action credit."""
from collections import Counter, defaultdict
from functools import lru_cache
import json
from pathlib import Path
import sys

import numpy as np

from scripts.v14_public_prefix import public_blob, read_public_file
from scripts.v22_health import edits, identity, require
from scripts.v22_step_readings import boundary, layers


def replay(public):
    def read(name):
        return json.loads(read_public_file(public, name)[0])

    @lru_cache(maxsize=128)
    def observation(ref):
        event = read("events/"+ref+".json")
        require(event["event_id"] == ref and event["completion"] == "confirmed", "unconfirmed contact input")
        return event, json.loads(public_blob(public, event["response_blob"]))

    def frame(ref):
        return observation(ref)[1]["frame"][-1]

    def evidence(program, event):
        answers = defaultdict(set)
        for ref, (u, v) in program["atoms"]:
            row, data = observation(ref)
            require(row["sequence"] < event["sequence"], "future contact witness")
            click = row["action"]
            if click["id"] != 6:
                continue
            prior = frame(row["before_ref"])
            label = prior[click["y"]][click["x"]]
            after = data["frame"][-1]
            active = False
            for x, y, old in program["pattern"]:
                require(prior[v+y][u+x] == old, "incorrect contact binding")
                active |= after[v+y][u+x] != old
            answers[label].add(active)
        return answers

    rows = []
    counts = Counter()
    events = sorted((read("events/"+p.name) for p in (public/"events").glob("*.json")), key=lambda e:e["sequence"])
    for event in events:
        if not event["action"]["id"]:
            continue
        counts["actions"] += 1
        if event["action"]["id"] != 6:
            continue
        cmd = event["command_ref"]
        decision = read("decisions/"+cmd+".json")
        report, ticket = decision.get("operational_domain"), decision.get("adjacent_effect")
        claims = [r for r in ((ticket or {}).get("operational") or {}).get("claims", []) if r["kind"] == "operational"]
        if not claims:
            continue
        require(decision["before_ref"] == event["before_ref"] and decision["action"] == event["action"]
                and decision["command_id"] == cmd and report, "contact replay dispatch")
        prior = observation(event["before_ref"])[1]
        before = np.asarray(prior["frame"][-1])
        conflicts, weak = [], []
        for c in claims:
            o = report["offers"][c["slot"]-1]
            p = report["programs"][o["program"]-1]
            require(o["supplier"] == c["supplier"] and o["target"] == identity(c["targets"])
                    and p["version"] == c["subject"][0] and o["command"] == c["command"]
                    and c["command"] == [6, event["action"]["x"], event["action"]["y"]], "contact replay claim")
            table = evidence(p, event)
            _, x, y = o["command"]
            if table.get(int(before[y, x])) == {False}:
                weak.append(c)
                if all(len(v) == 1 for v in table.values()):
                    conflicts.append(c)
        # The entire question is fixed before loading the receipt to be judged.
        data = observation(event["event_id"])[1]
        if boundary(event, prior, data, ticket) != "continuous":
            counts["censored"] += len(claims)
            continue
        actual = np.asarray(data["frame"][-1])
        counts["claims"] += len(claims)
        for name, block in (("single", weak), ("complete", conflicts)):
            for c in block:
                counts[name] += 1
                counts[name+"_paid"] += int(all(actual[y, x] == v for x, y, _, v in c["targets"]))
                counts[name+"_held"] += int(all(actual[y, x] == old for x, y, old, _ in c["targets"]))
        if not conflicts:
            continue
        sites = {tuple(target[:2]) for c in conflicts for target in c["targets"]}
        output, _ = layers(ticket, before)
        truth = edits(before, actual)
        extra = output["members"] - output["generated"]
        unchanged = {e for e in extra if e[:2] in sites}
        blocked = [c["supplier"] for c in claims if any((x,y) in sites and old != new for x,y,old,new in c["targets"])]
        # Only marginal writes at this intermediate stage, without rolling
        # back another supplier's evidence or inventing a new final decision.
        base, restricted = output["members"], output["members"]-unchanged
        counts.update(events=1, removed_wrong=len(unchanged-truth), removed_correct=len(unchanged & truth),
                      before_exact=int(base==truth), after_exact=int(restricted==truth))
        rows.append(dict(event=event["event_id"], step=counts["actions"], blocked=blocked,
                         writes=sorted(unchanged), correct=sorted(unchanged & truth),
                         before_exact=base==truth, after_exact=restricted==truth))
    return dict(game=public.parent.name, counts=dict(counts), rows=rows)


if __name__ == "__main__":
    results = [replay(Path(root)) for root in sys.argv[1:]]
    require(results and len(set(sys.argv[1:])) == len(results), "missing or repeated attempt")
    print(json.dumps(dict(attempts=results, totals=dict(sum((Counter(r["counts"]) for r in results), Counter())))))
