"""Independently audit the imported source, then retire a single verified support."""
from collections import Counter
from copy import deepcopy
import gzip
import json
from pathlib import Path

from scripts.v21_capture_identity import file_digest
from scripts.v22_generated_methods import MethodReview
from scripts.v22_method_clients import clients
from scripts.v22_operational import digest, require
from scripts.v22_revision_study import withdrawn_copy
from tests.bench.v22_cold_method import answers
from tests.bench.v22_method_ancestry import Ancestry, answered
from tests.bench.v22_method_chains import Direct
from tests.bench.v22_ordered_query import origin
from tests.bench.v22_ordered_reaudit import inventory, recover
from tests.bench.v22_transfer_source_rule import CHOSEN, ORIGIN, PARENT, plant, schedule
from tests.bench.v22_unpaid_questions import ARCHIVE, PANEL


SEAL = "0ec1964af49eb4a936bf37430981a1ed1fbb00f9a8a4d0570ca29b17c90cfc4f"
REPORT = "b85af8623343f979ca315f74a023937ea94ee951f1ccde0cbd805a9178f3d9c5"


def reconstruction(actual, alternative):
    if not alternative or alternative["status"] == "unknown":
        return "absent"
    require(actual["actual"] == alternative["actual"], "changed receipt")
    return "same" if actual["expected"] == alternative["expected"] else "changed"


class Restoration:
    def __init__(self, definition):
        self.definition = definition
        self.probe = None
        self.at = None
        self.fresh = {}
        self.examples = {}
        self.metrics = Counter()

    def track(self, sequence, event, paid):
        for u in paid["uses"]:
            mid = u["method"]
            require(mid != PARENT, "retired authority reused")
            if mid in self.fresh:
                require(self.fresh[mid]["time"] < sequence, "publication self-test")
                status = u["status"]
                self.metrics["new_"+status] += len(u["members"])
                self.examples.setdefault(status, dict(u, time=sequence, event=event))
        for p in paid["publications"]:
            if p["definition"] != self.definition:
                continue
            require(event in p["support"] and p["id"] != PARENT and sequence >= self.at and
                    p["generation"] == 1 and p["parent"] is None, "revival without new, independent evidence")
            self.metrics["new_"+p["status"]] += 1
            self.fresh.setdefault(p["id"], dict(p, time=sequence))

    def cut(self, ledger, plan, args, source):
        self.at = plan["sequence"]
        self.probe, self.disabled = withdrawn_copy(ledger, PARENT)
        require(self.disabled == [PARENT] and all(source in p["roots"] for p in
                ledger.library.methods[PARENT]["proofs"]), "retirement would discard an independent alternative")
        reduced = self.probe.forecast(*args)
        self.metrics["retired"] = sum(len(c["members"]) for c in plan["calls"] if c["id"] not in self.probe.active)
        self.cutoff = dict(sequence=self.at, support=source, before=plan["seal"], after=reduced["seal"])
        require(self.metrics["retired"] and plan["seal"] != reduced["seal"], "vacuous deletion")

    def report(self):
        return dict(metrics=self.metrics, first=self.examples, rebuilt=self.fresh,
                    retirement=getattr(self, "cutoff", None))


def teacher(source, panel, identity):
    ref = inventory(source, panel)["included"][ORIGIN]
    require(file_digest(source/"summary.json") == ARCHIVE and file_digest(panel/"report.json") == PANEL,
            "wrong source panel")
    for state, row in recover(source, panel, ref):
        if row["sequence"] == 20:
            break
    bank = state.revisions.history
    library, original = bank.ledger.library, bank.proofs
    record = original.methods[PARENT]
    label = record["claim"]
    require(record["sequence"] == 20 and label == identity["identity"]["claim"]
            and record["support"] == identity["identity"]["evidence"], "wrong proof")
    # The referee knows the proof and its two original readers for auditing.
    # Its list of local purposes, members and failed calls starts empty.
    proof = Ancestry()
    proof.methods[PARENT] = proof.claims[label] = deepcopy(record)
    proof.by_examples[PARENT, tuple(record["demonstrations"])] = label
    proof.shapes[record["definition"]] = record["arity"]
    for old, witness in zip(record["teachers"], identity["teachers"], strict=True):
        t = original.readers[old["id"]]
        require(t["purpose"] == witness["purpose"] and old["event"] == witness["event"] and
                old["status"] == "supported" and old["actual"] == witness["verdict"], "teacher mismatch")
        proof.readers[t["id"]] = deepcopy(t)
    return deepcopy(library.methods[PARENT]), proof


def steps(path):
    with gzip.open(path, "rb") as rows:
        last = 0
        for n in range(51):
            record = next(rows, None)
            if record is None:
                break
            dispatch = json.loads(record)
            require(dispatch["kind"] == "dispatch" and dispatch["number"] == n and last < dispatch["time_ns"],
                    "missing or late issuance")
            yield n, dispatch["value"]
            pair = []
            last = dispatch["time_ns"]
            for kind in ("receipt", "settlement"):
                record = json.loads(next(rows))
                require(record["kind"] == kind and record["number"] == n and record["time_ns"] > last,
                        "misordered or changed response")
                pair.append(record["value"])
                last = record["time_ns"]
            yield tuple(pair)
        require(not next(rows, None), "too many commands")


def materials(root, source, panel):
    require(file_digest(root/"identity.json") == SEAL and file_digest(root/"report.json") == REPORT,
            "unregistered source, games or result")
    identity = json.loads((root/"identity.json").read_bytes())
    report = json.loads((root/"report.json").read_bytes())
    require(identity["chosen"] == CHOSEN and not identity["authority"] and report["identity"] == SEAL
            and not report["authority"] and set(report["games"]) == set(CHOSEN), "changed permission")
    for game, seal in report["games"].items():
        path = root/(game+".json")
        require(file_digest(path) == seal and json.loads(path.read_bytes())["wire"] ==
                file_digest(root/(game+".jsonl.gz")), "changed raw history")
    return identity, teacher(source, panel, identity["evidence"])


def replay(root, game, identity):
    """Yield an issue first and the later independent observation second."""
    values = steps(root/(game+".jsonl.gz"))
    first, reset = next(values)
    prior, entry = next(values)
    opening = dict(identity=SEAL, slot=CHOSEN.index(game), method=identity["evidence"]["identity"]["claim"])
    before = "opening/"+digest((opening, prior))
    require(first == 0 and reset == dict(command=[0, -1, -1], packet=opening)
            and entry == dict(event=before, sequence=21, source=identity["evidence"]["identity"]),
            "projection starts on another branch")
    previous, group = reset["command"], None
    yield before, prior
    for n, dispatch in values:
        cmd = schedule(n, game, previous, prior["available_actions"])
        pre = dispatch["packet"]
        plan, ticket = pre["issue"]["plan"], pre["issue"]["ticket"]
        frame = prior["frame"][-1]
        args = (n+21, before, cmd, frame, *clients(ticket, before, cmd, frame, bounded=True))
        require(plan["command"] == dispatch["command"] == cmd and plan["before"] == before
                and plan["sequence"] == n+21 and prior["state"] == "NOT_FINISHED", "wrong query")
        yield n, args, pre
        raw, after = next(values)
        event = "measurement/"+digest([before, n, plan["seal"], raw])
        group = origin(prior, raw, cmd, previous, group, event)
        body = after["closed"]
        require(body["paid"]["group"] == group and body["paid"]["event"] == event, "changed group")
        yield (n+21, before, event, group, cmd, frame, raw["frame"], body["boundary"] == "continuous",
               ticket, body["check"]), after, raw
        before, prior, previous = event, raw, cmd


def audit(root, game, identity, basis):
    parent, proofs = deepcopy(basis)
    record = proofs.methods[PARENT]
    cut = record["teachers"][0]["event"]
    restore = Restoration(record["definition"])
    live, simple = MethodReview(7), MethodReview(7)
    plant(live, parent)
    simple.library = Direct(7)
    feed = replay(root, game, identity)
    next(feed)
    variants = []
    changes = Counter()
    actual = {}
    for step, args, packet in feed:
        plan, baseline = live.forecast(*args), simple.forecast(*args)
        require(packet["issue"]["plan"] == plan and packet["plans"]["direct"] == baseline,
                "changed pre-action rule or direct solver")
        ages = {c["id"]: live.active[c["id"]] for c in plan["calls"]}
        simple_old = {c["id"]: simple.active[c["id"]] for c in baseline["calls"]}
        if restore.probe is None and any(c["method"] == PARENT for c in plan["calls"]):
            restore.cut(live, plan, args, cut)
        alternative = {}
        if restore.probe is not None:
            probe = restore.probe.forecast(*args)
            old = {c["id"]: restore.probe.active[c["id"]] for c in probe["calls"]}
        settled, response, _ = next(feed)
        sequence, _, event, group = settled[:4]
        current, paid = live.simulate(*settled)
        prior, direct = simple.simulate(*settled)
        require(current == plan and digest(paid) == digest(response["closed"]["paid"]) and prior == baseline
                and digest(direct) == response["controls"]["direct"] and not simple.library.methods,
                "changed settlement, counterexample or direct history")
        if restore.probe is not None:
            rebuilt, second = restore.probe.simulate(*settled)
            require(rebuilt == probe, "changed restoration issue")
            restore.track(sequence, event, second)
            alternative = answers(old, second["uses"])
            variants.append(dict(sequence=sequence, seal=probe["seal"], settlement=digest(second)))
        direct_table = answered(direct["uses"], simple_old)
        proofs.note(live, plan, paid, direct_table)
        for key, value in answers(ages, paid["uses"]).items():
            if value["status"] == "unknown":
                continue
            r = proofs.readers[value["id"]]
            if r.get("claim") == record["claim"] and r["third"]:
                changes["third_"+reconstruction(value, alternative.get(key))] += 1
                changes["third_direct_"+("same" if value["expected"] in direct_table.get(key, ((),))[0]
                                         else "different")] += 1
                require(group == event and all(20 < proofs.sequence[e] < sequence for e in r["events"]),
                        "wrong chronology or non-independent subsequent payment")
            actual.setdefault(r["id"], dict(value, member=key[-1], time=sequence))
    derived = []
    for p in proofs.claims.values():
        if p["parent"] != PARENT:
            continue
        predecessors = []
        for c in p["counterexamples"]:
            r = proofs.readers[c["id"]]
            predecessors.append(dict(when=c["sequence"], reader=r["id"], member=c["member"], role=r["purpose"],
                                     withheld=bool(c.get("withheld")), ancestor=r["claim"],
                                     expected=c["expected"], actual=c["actual"], first=r["first_role"]))
        emitted = [r for r in proofs.readers.values() if r.get("claim") == p["claim"]]
        calls = sum((proofs.uses[r["id"]] for r in emitted), Counter())
        sample = next((actual[r["id"]] for r in emitted if r["id"] in actual), None)
        derived.append(dict(id=p["id"], claim=p["claim"], state=p["status"], birth=p["sequence"],
                            predecessors=predecessors, emitted=len(emitted), counts=calls, example=sample))
    generations = []
    for f in proofs.failures.values():
        r = proofs.readers[f["id"]]
        if not r.get("third") or r["claim"] != record["claim"] or f.get("withheld"):
            continue
        matches = [t for t in proofs.readers.values() if t["failure"] and t["parent"] == PARENT
                   and t["purpose"] == "reuse" and t["events"][:-1] == r["events"]
                   and t["failure"]["event"] == f["event"] and f["member"] in t["members"]]
        require(len(matches) <= 1, "duplicate recovery")
        row = dict(event=f["event"], when=f["sequence"], reader=r["id"], member=f["member"],
                   expected=f["expected"], actual=f["actual"], first=r["first_role"])
        if matches:
            t, = matches
            require(proofs.resolve_failure(t, f["member"]) == f, "unrelated revision")
            row.update(repaired=t["id"], active_at=t["sequence"], ports=t["ports"], uses=proofs.uses[t["id"]],
                       payment=proofs.first_payment.get(t["id"]))
        generations.append(row)
    return dict(variant=variants, compared=changes, account=restore.report(), offspring=derived,
                refutations=generations, first=proofs.first_role, counts=proofs.counts)


def run(root, source, panel):
    identity, basis = materials(root, source, panel)
    report = {}
    for game in CHOSEN:
        r = audit(root, game, identity, basis)
        print(game, r["compared"], r["account"]["metrics"], len(r["offspring"]), flush=True)
        report[game] = r
    return dict(report=REPORT, seal=SEAL, authority=False, games=report)


if __name__ == "__main__":
    from tests.bench.v22_ordered_query import bind
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("root", "source", "panel", "target"):
        parser.add_argument(field, type=Path)
    options = parser.parse_args()
    results = run(options.root, options.source, options.panel)
    print(bind(options.target, results, not options.target.exists()))
