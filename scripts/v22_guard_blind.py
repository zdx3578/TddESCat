"""Post-hoc alignment of independently sealed guard erasures and actual roles.

The aggregate stamp is supplied by the verifier.  It is never inferred from
the observations it is intended to authenticate.  Menu trials can be measured
separately, but cannot be joined to an ordinary action or an archived replay.
"""

from collections import Counter
import gzip
from hashlib import file_digest
import json

from scripts.v22_guard_objects import losses
from scripts.v22_operational import digest, require


def stamp(path):
    with path.open("rb") as raw:
        return file_digest(raw, "sha256").hexdigest()


def validate_pair(order, prior):
    if not order["strict"]:
        return
    common, left, right, both = order["blocks"]
    key = order["key"]
    require(0 < common < min(left, right) <= max(left, right) < both <= order["support"] and
            order["support"]+order["omitted"] <= len(prior) and len(order["witnesses"]) == 2 and
            len(key) >= 2 and sorted(set(key)) == key, "unsupported strict order")
    for i, witness in enumerate(order["witnesses"]):
        a, b = witness["values"]
        require(witness["retained"] == key[i] and witness["omitted"] == key[1-i] and
                len(a) == len(b) == len(key) and -1 not in a and -1 not in b and
                a[i] == b[i] and a[1-i] != b[1-i] and a[2:] == b[2:] and
                len(set(witness["events"])) == 2 and set(witness["events"]) <= prior,
                "one-sided or anticipatory projection")


def binding(row, prior, table, actual):
    sites = row["sites"]
    require(row["id"] == digest([sites, 0, prior, row["value"]]) and len(sites) == len(actual),
            "different output role")
    issued = table.get(row["id"])
    require(issued is not None and issued[0] == len(sites) and issued[1] == actual.count(row["value"]),
            "unpaid, missing or substituted role")


class Decisive:
    """Charge a use only to the exact members served by a new binding."""
    def __init__(self, game):
        self.game = game
        self.prior = {}
        self.counts = Counter()
        self.examples = {}
        self.actions = 0

    def retain(self, name, where, **body):
        if name not in self.examples:
            self.examples[name] = dict(game=self.game, **where, **body)

    def guards(self, row, where):
        primary = set()
        paid = row["paid"]
        require(paid.get("boundary", 0)+paid.get("correct", 0)+paid.get("wrong", 0) == row["n"],
                "missing charged terminal member")
        for cut in row["cuts"]:
            if cut["key"] != 1:
                self.counts["other"] += 1
                continue
            k = cut["guard"]
            status = ("alias" if cut["alias"] else "key" if cut["alternative"] else
                      "required" if cut["complete"] else "partial")
            require(k not in primary and status == cut["status"] and cut["test"][2] not in (-1, cut["observed"])
                    and cut["observed"] != -1 and 0 < cut["support"] <= len(self.prior) and
                    0 < cut["witness"] <= len(self.prior) and cut["witness"] != cut["support"],
                    "unbound guard erasure")
            primary.add(k)
            self.counts["primary"] += 1
            if not cut["complete"]:
                self.counts["partial"] += 1
                continue
            label = "family_alternative" if cut["alternative"] else "family_required"
            self.counts[label] += 1
            for key, value in paid.items():
                self.counts[label+"."+key] += value
            if status == "required" and paid.get("to_hold_wrong") and cut["loss"] == "output":
                port = "history" if cut["test"][0] else "pixel" if cut["test"][1] else "command"
                self.retain(port, where, role=row["id"], row=row["ordinal"], cut=cut, paid=paid)
        for order in row["orders"]:
            validate_pair(order, self.prior.keys())
            if order["strict"] and not order["omitted"]:
                self.counts["width_"+str(len(order["key"]))] += 1
                if order["rank"] == 1 and paid.get("to_hold_wrong"):
                    proof = [t for t in row["cuts"] if t["key"] == 1 and t["guard"] in order["key"][:2]]
                    require(len(proof) == 2, "missing projection deletion")
                    if all(t["status"] == "required" for t in proof):
                        self.retain("joint", where, role=row["id"], row=row["ordinal"], order=order,
                                    guards=proof, paid=paid)

    def reuse(self, trial, where, issued, groups, distinct):
        old = trial["failure"]
        source = self.prior.get(old["event"])
        require(source and all(source[k] == old[k] for k in ("step", "before", "seal")) and
                source["command"] == where["command"] and source["step"] < where["step"] and
                len(set(old["sites"])) == len(old["sites"]) and any(x != old["value"] for x in old["actual"]),
                "unrelated failure")
        binding(old, old["prior"], source["issued"], old["actual"])
        kind = old["kind"]
        split = len(set(old["actual"])) > 1
        require(kind == ("split" if split else "uniform"), "changed failure kind")
        if trial["status"] != "paid":
            return
        observed = trial["observed"]
        actual = dict(zip(old["sites"], observed, strict=True))
        positions = [k for p in trial["parts"] for k in p["sites"]]
        predicted = {k: p["value"] for p in trial["parts"] for k in p["sites"]}
        cost = losses(observed, trial["predicted"])
        cost["frozen"] = len(observed)-observed.count(old["value"])
        require(sorted(positions) == old["sites"] and cost == trial["losses"] and cost["current"] is not None and
                trial["predicted"] == [predicted[i] for i in old["sites"]], "unpaid claim about prior group")
        decisive = []
        for part in trial["parts"]:
            binding(part, old["prior"], issued, [actual[i] for i in part["sites"]])
            added = []
            for read in part["added"]:
                if not read["primary"]:
                    continue
                require(old["event"] in read["conflict"] and len(set(read["conflict"])) == 2 and
                        set(read["conflict"]) <= self.prior.keys() and read["port"] not in
                        [t[:2] for t in old["path"]], "not a new role-bound read")
                claimed = [t for t in groups[part["id"]]["cuts"]
                           if t["key"] == 1 and t["test"][:2] == read["port"]]
                require(len(claimed) == 1, "new port was absent from the signed primary condition")
                if not trial["overlap"]:
                    continue
                cut, = claimed
                added.append(cut)
                self.counts[kind+".new_ports"] += 1
                self.counts[kind+".single_required"] += int(cut["status"] == "required")
                self.counts[kind+".class_required"] += int(not cut["alternative"] and cut["complete"])
            if not added:
                continue
            single = any(c["status"] == "required" for c in added)
            family = any(not c["alternative"] and c["complete"] for c in added)
            if family and any(predicted[k] == actual[k] != old["value"] for k in part["sites"]):
                decisive.append(dict(role=part["id"], cuts=added))
            for k in part["sites"]:
                target = actual[k]
                fixed = predicted[k] == target != old["value"]
                harmed = predicted[k] != target == old["value"]
                if k in distinct:
                    require(distinct[k] == (target, predicted[k]), "duplicate member charged differently")
                distinct[k] = target, predicted[k]
                for name, active in (("new", True), ("class", family), ("single", single)):
                    if active:
                        self.counts[kind+"."+name+"_members"] += 1
                        self.counts[kind+"."+name+"_fixed"] += int(fixed)
                        self.counts[kind+"."+name+"_harmed"] += int(harmed)
        if not trial["overlap"]:
            return
        if split and cost["current"] < cost["uniform"]:
            self.counts["split.strict"] += 1
            if decisive and cost["current"] == 0:
                self.counts["split.new_strict"] += 1
                self.retain("partition", where, trial=trial, decisive=decisive)
        if decisive and cost["current"] < cost["frozen"]:
            self.retain(kind+"_gain", where, trial=trial, decisive=decisive)
        if cost["current"] > cost["frozen"]:
            self.retain(kind+"_loss", where, trial=trial, decisive=decisive)

    def visit(self, record, base=None):
        self.actions += 1
        event = record["event"]
        require(event not in self.prior and record["step"] == self.actions, "wrong guard payment order")
        if base is not None:
            reads = base.get("generated_reads") or {}
            require(all(record[k] == base[k] for k in ("event", "before", "step")) and
                    record["command"] == base["action"] and record.get("seal") == reads.get("seal") and
                    record["status"] == reads.get("status", "excluded"), "foreign guard receipt")
        if record["status"] == "excluded":
            self.prior[event] = dict(step=record["step"])
            return
        where = {k: record[k] for k in ("step", "event", "before", "command", "seal")}
        groups = {item["id"]: item for item in record["groups"]}
        require(len(groups) == len(record["groups"]), "repeated issued group")
        for item in groups.values():
            self.guards(item, where)
        issued = {key: (v["n"], v["paid"].get("correct")) for key, v in groups.items()}
        distinct = {}
        for trial in record["revisits"]:
            self.reuse(trial, where, issued, groups, distinct)
        self.counts["new_distinct_members"] += len(distinct)
        self.counts["new_distinct_correct"] += sum(x == y for x, y in distinct.values())
        for case in record["windows"]:
            if case["status"] != "paid":
                continue
            require(set(case["sources"]) <= self.prior.keys() and
                    losses(case["observed"], case["predictions"]) == case["losses"] and
                    len(case["sites"]) == len(case["observed"]), "bad temporal representation")
            if case["losses"]["current"] == 0 < case["losses"]["uniform"]:
                self.retain("temporal", where, trial=case)
        self.prior[event] = dict(**where, issued=issued)


class SealedGuards:
    def __init__(self, folder, expected):
        self.folder = folder
        summary = folder/"summary.json"
        require(expected and stamp(summary) == expected, "untrusted guard report")
        self.expected = expected
        self.study = json.loads(summary.read_bytes())
        games = self.study["games"]
        self.cases = {k: json.loads((folder/(k+".json")).read_bytes()) for k in games}
        require(games and len(self.cases) == len(games) and digest(list(self.cases.values())) ==
                self.study["commitments"] and all(row["game"] == g and row["case"] == self.study["case"]
                                                 for g, row in self.cases.items()), "changed guard summaries")
        self.consumed = set()
        self.measurements = {}
        self.signals = None

    def read(self, code, rows=None):
        require(code not in self.consumed, "repeated guard cohort member")
        case = self.cases[code]
        trace = self.folder/(code+".jsonl.gz")
        require(stamp(trace) == case["trace"], "changed guard payments")
        verifier = Decisive(code)
        with gzip.open(trace, "rb") as records:
            for i, line in enumerate(records):
                verifier.visit(json.loads(line), None if rows is None else rows[i])
        require((rows is None or len(rows) == verifier.actions) and verifier.actions == case["counts"]["actions"]
                and all(verifier.counts[k] == case["counts"].get(k, 0) for k in ("primary", "other"))
                and stamp(trace) == case["trace"], "lost an action or guard")
        self.consumed.add(code)
        result = dict(counts=verifier.counts, examples=verifier.examples)
        self.measurements[code] = result
        return result

    def attach(self, ledger, summary, identity, rows):
        code = summary["game"].split("-")[0]
        archived = summary.get("trusted_source") == "archived_dispatch_only"
        case = self.cases.get(code)
        require(case and case["case"] == ("legacy" if archived else "ordinary") and
                case["schedule"] == identity and case["commitments"] == summary["commitments"] and
                case["issued"] == (summary["trace"] if archived else summary["receipt_evidence"]),
                "unrelated guard source or trial cohort")
        result = self.read(code, rows)
        ledger.evidence.guard_observations(result)
        if self.signals is not None:
            ledger.evidence.guard_feedback(self.signals.read(code, rows))

    def finish(self):
        require(self.cases.keys() == self.consumed and stamp(self.folder/"summary.json") == self.expected,
                "partial guard study")
        combined = Counter()
        for row in self.measurements.values():
            combined.update(row["counts"])
        record = dict(summary=self.expected, cohort=self.study["case"], measurements=combined,
                      games=self.measurements)
        if self.signals is not None:
            record["signals"] = self.signals.finish()
        return record
