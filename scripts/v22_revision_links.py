"""Attach a small, checkable witness to each actual generation in a study."""
from collections import Counter

from scripts.v22_operational import require
from tests.bench.v14_computation_process import digest


class RevisionLinks:
    def __init__(self):
        self.readers = {}
        self.teachers = {}
        self.claims = {}
        self.used = {}
        self.outcomes = Counter()
        self.cross = 0
        self.refutations = {}

    def note(self, ledger, plan, paid):
        """Call only after reconstructing the ticket and payments independently."""
        seq, event = plan["sequence"], paid["event"]
        issued = {(c["id"], i): (c["inputs"], c["expected"]) for c in plan["calls"] for i in c["members"]}
        for challenge in plan.get("challenges", ()):
            for n in challenge["members"]:
                issued[challenge["id"], n] = challenge["inputs"], challenge["expected"]
        for u in [*paid["uses"], *paid.get("challenges", ())]:
            if u["status"] == "unknown":
                continue
            reader = self.readers[u["id"]]
            inputs, expected = issued[u["id"], u["members"][0]]
            require(reader["sequence"] < seq and expected == u["expected"] and event not in reader["events"],
                    "incorrect or simultaneous witness")
            outcome = dict(sequence=seq, event=event, inputs=inputs, expected=expected, actual=u["actual"],
                           status=u["status"], member=u["members"][0], command=plan["command"])
            if "replacement" in u:
                outcome["withheld"] = True
            if u["status"] == "refuted" and (u["method"] or plan["version"] >= 4):
                for site in u["members"]:
                    self.refutations[event, u["method"], u["purpose"], tuple(reader["events"]), site] = (reader, outcome)
            if "replacement" in u:
                continue
            if u["status"] == "supported" and not u["method"]:
                scope = digest(dict(reader=reader["scope"], site=outcome["member"]))
                self.teachers.setdefault(scope, dict(reader=reader, use=outcome))
            if u["generation"] > 1:
                self.record(reader, outcome, len(u["members"]))

        for p in paid["publications"]:
            demonstrations = p["demonstrations"]
            require(len(set(demonstrations)) == 2 and all(k in self.teachers for k in demonstrations),
                    "unknown teaching repair")
            self.claims[p["id"], tuple(demonstrations)] = dict(claim=p["claim"], sequence=seq,
                    definition=p["definition"], parent=p["parent"], generation=p["generation"])
        for item in paid["repairs"]:
            reader = {k: item[k] for k in ("id", "scope", "method", "invocation", "generation", "events", "purpose",
                                          "ports", "program", "origin", "parent")}
            if "sensors" in item:
                reader["sensors"] = item["sensors"]
            reader["sequence"] = seq
            reader["new_role"] = item["new_role"]
            r = ledger.active[item["id"]]
            if item["method"]:
                proof = ledger.library.proof(item["method"], r["roots"], r["at"])
                keys = tuple(t["scope"] for t in proof["examples"])
                claim = self.claims[item["method"], keys]
                require(claim["sequence"] < seq, "coissued proof is not an earlier teacher")
                reader.update(proof=claim, demonstrations=list(keys), cross_purpose=r["cross_purpose"])
            if item["failure"]:
                f = item["failure"]
                site = item["members"][0]
                source, old = self.refutations[f["event"], item["parent"], item["purpose"], tuple(item["events"][:-1]), site]
                require(source["events"] == item["events"][:-1] and f["program"] == source["program"]
                        and f["event"] == old["event"] and f["expected"] == old["expected"] != old["actual"],
                        "lost counterexample to parent")
                reader["failure"] = dict(reader=source, use=dict(old, member=site))
            self.readers[item["id"]] = reader

    def record(self, reader, outcome, size):
        parents = [self.teachers[key] for key in reader["demonstrations"]]
        require(len({p["use"]["event"] for p in parents}) == 2
                and all("failure" in p["reader"] and p["reader"]["parent"] == reader["parent"] for p in parents),
                "descendant missing distinct parent counterexamples")
        cross = any(p["reader"]["failure"]["reader"]["cross_purpose"] for p in parents)
        self.outcomes[outcome["status"]] += size
        self.cross += size*cross
        key = (reader["proof"]["claim"], reader["purpose"], outcome["status"])
        self.used.setdefault(key, dict(reader=reader, use=outcome, after_cross_purpose=cross))

    def finish(self):
        teachers = {}

        def follow(item):
            for key in item.get("demonstrations", ()):
                if key not in teachers:
                    witness = self.teachers[key]
                    teachers[key] = witness
                    follow(witness["reader"])
            if "failure" in item:
                follow(item["failure"]["reader"])

        for row in self.used.values():
            follow(row["reader"])
        return dict(descendant_outputs=sum(self.outcomes.values()), outcomes=dict(self.outcomes),
                    after_cross_purpose=self.cross, teachers=teachers, witnesses=list(self.used.values()),
                    selection="first_verified_use_per_claim_purpose_and_outcome")
