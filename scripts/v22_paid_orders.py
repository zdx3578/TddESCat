"""Link each order projection to its independently checked ordinary repair and later payments."""
from collections import Counter

from scripts.v22_operational import require
from tests.bench.v14_computation_process import digest


class OrderPayments:
    def __init__(self):
        self.failures = {}
        self.trials = {}
        self.authorizations = {}
        self.counts = Counter()

    def record(self, ledger, pending, plan, paid):
        group, event, seq = paid["group"], paid["event"], plan["sequence"]
        now = 2*seq+1
        outcome = paid["ordered"]
        self.counts["events"] += 1
        for entry in outcome["requests"]:
            job = entry["id"]
            d = ledger.requests[job]
            n = d["domain"][-1]
            key = entry["correction"], n
            witness = pending.get(key)
            failed = paid["challenges"] if entry["denied"] else paid["uses"]
            first = d["confirmed"]
            require(job not in self.failures and witness and witness["original"] == d["reader"] == entry["reader"]
                    and witness["failure"] == d["event"] == event and witness["method"] == d["parent"]
                    and witness["old_expected"] == d["old_expected"] and witness["answers"][-1] == d["actual"]
                    and first["at"] < now and first["event"] != event and first["group"] != group
                    and any(c["id"] == d["reader"] and c["new_role"] and n in c["members"]
                            and c["status"] == "refuted" and c["actual"] == d["actual"] for c in failed)
                    and any(c["id"] == d["map"] and c["member"] == n and c["status"] == "refuted"
                            and c["actual"] == d["actual"] for c in paid["visible"]["results"]),
                    "missing dual counterexample or unverified old projection")
            self.failures[job] = dict(sequence=seq, event=event, old=d["reader"], confirmed=first["event"],
                                      member=n, denied=entry["denied"], map=d["map"], correction=witness)
            self.counts["requests"] += 1
            self.counts["withheld" if entry["denied"] else "issued"] += 1
        for issued in outcome["derived"]:
            job, trial = issued["request"], issued["id"]
            failure, d = self.failures[job], ledger.requests[job]
            method, program = issued["method"], issued["program"]
            left, right = [next(w for w in ledger.witnesses if w["scope"] == s) for s in method["sources"]]
            roles = [left["purpose"], right["purpose"], d["purpose"]]
            require(trial not in self.trials and method["trigger"] == job and method["parent"] == d["parent"]
                    and method["at"] == issued["at"] == now and method["generation"] == d["generation"]+1
                    and method["body"] == program["body"] and len(set(roles)) == 3
                    and max(d["at"], left["at"], right["at"]) <= now
                    and set(left["roots"]).isdisjoint(right["roots"])
                    and set(d["roots"]).isdisjoint([*left["roots"], *right["roots"]])
                    and failure["correction"]["added"] == [program["port"]]
                    and program["selection"]["ports"] == failure["correction"]["ports"],
                    "cross-purpose generator does not reproduce the prior correction")
            story = dict(request=job, failure=failure, trial=trial, issued=seq, generator=issued["generator"],
                         roles=roles, sources=[left["test"], right["test"]], program=program, paid=[])
            roots = {*left["roots"], *right["roots"], *d["roots"]}
            self.trials[trial] = dict(record=story, roots=roots)
            self.counts["generated"] += 1
        grants = {a["trial"]: a for a in outcome["authorized"]}
        retired = set()
        used = set()
        schedule = [(p, c) for name, p in (("probes", True), ("choices", False)) for c in plan["ordered"][name]]
        for (probe, call), result in zip(schedule, outcome["results"], strict=True):
            trial = call["id"] if probe else self.authorizations.get(call["id"])
            require(trial in self.trials and trial not in used, "duplicate or unissued order payment")
            used.add(trial)
            state = self.trials[trial]
            story, roots = state["record"], state["roots"]
            status = result["status"]
            actual = result["actual"]
            expected = "unknown" if actual is None else "supported" if actual == call["expected"] else "refuted"
            require(story["issued"] < seq and ("grant" not in story) == probe and "retired" not in story
                    and (probe or story["grant"]["at"] < 2*seq) and story["request"] == call["request"]
                    and story["failure"]["member"] == call["member"] and result["probe"] == probe
                    and all(result[k] == v for k, v in call.items()) and status == expected
                    and (actual is None or roots.isdisjoint((event, group))), "unpaid or repeated ordered output")
            bucket = "probe" if probe else "used"
            self.counts[bucket+"_"+status] += 1
            self.counts[bucket] += 1
            story["paid"].append(dict(result, sequence=seq, event=event, group=group))
            if status == "supported" and probe:
                proof = dict(trial=trial, event=event, group=group, before=plan["before"], at=now)
                grant = dict(proof, id="order-reader/"+digest(proof))
                require(grants.pop(trial, None) == grant, "order authorization without matching payment")
                story["grant"] = grant
                self.authorizations[grant["id"]] = trial
                roots.update((event, group, plan["before"]))
                self.counts["authorized"] += 1
            elif status == "refuted":
                retired.add(call["id"])
                story["retired"] = seq
                self.counts["retired"] += 1
        require(not grants and sorted(retired) == sorted(outcome["withdrawn"])
                and len(outcome["authorized"]) == sum(c["probe"] and c["status"] == "supported"
                                                      for c in outcome["results"]), "unearned order release or retirement")

    def report(self):
        return dict(counts=self.counts.copy(), chains=[t["record"] for t in self.trials.values()])
