"""Recover ordinary third-role descendants from a sealed protocol 56 replay."""
from collections import Counter
import gzip
import json
from pathlib import Path

from scripts.v21_capture_identity import file_digest
from scripts.v22_finite_capabilities import FiniteAudit
from scripts.v22_generated_reads import GeneratedReadAudit
from scripts.v22_operational import digest, require
from scripts.v22_paid_revisions import Revisions
from scripts.v22_revision_study import verify_tickets
from tests.bench.v21_common_online import classify
from tests.bench.v22_method_chains import aggregate
from tests.bench.v22_ordered_archive import MANIFEST, SOURCE, STATUS
from tests.bench.v22_ordered_panel import data, encode

# The registered V7 study predates the availability consumer. Its two
# independently pinned files bind every historical input and native trace.
OLD_ARCHIVE = "39b57c8b2be11509a67a0de14a4123c3b0d44bdd2b25c679e2b85ea30cf196e6"
OLD_PANEL = "fc528b150bb58dafc10e33444d7c817d1f1c410acc2f7432c940841c8a12abe4"


def inventory(source, directory):
    summary = source/"summary.json"
    ledger = json.loads(summary.read_bytes())
    report = json.loads((directory/"report.json").read_bytes())
    require(report["authority"] is False and report["scope"] == "reissued_old_protocol56_v7"
            and ledger["manifest"] == report["manifest"] == MANIFEST
            and ledger["status"] == report["status"] == STATUS and ledger["source"] == report["source"] == SOURCE
            and len(report["games"]) == 25 and not ledger["unverified"] and not report["unverified"]
            and set(ledger["games"]) == report["games"].keys() == ledger["included"].keys()
            and report["archive"] == file_digest(summary), "different ordered material")
    for game, ref in ledger["included"].items():
        row = report["games"][game]
        require(row["source"] == ref and row["prefix"] == ref["prefix"] and
                file_digest(directory/(game+".jsonl.gz")) == row["trace"] and
                file_digest(source/(game+".json.gz")) == ref["records"], "substituted native trace")
    return ledger


class Recall:
    """Audit each raw paid obligation, including pure tests that produced no authority."""
    def __init__(self, game, *, availability=True):
        self.game = game
        self.revisions = Revisions(game, 7)
        self.reads = GeneratedReadAudit(strict_regions=True, strict_availability=availability)
        self.finite = FiniteAudit()
        self.before = self.previous = self.sequence = None
        self.step = 0
        self.prefix = digest([game])
        self.times = {}
        self.timing = Counter()

    def accept(self, row, issue=None, settled=None):
        seq, event, cmd = row["sequence"], row["event"], row["command"]
        group = row["group"]
        require((self.sequence is None or self.sequence+1 == seq) and event not in self.times and
                (group in (None, event) or group in self.times), "wrong sequence or future support")
        self.times[event] = seq
        value = data(self.game, "audit", row["response"])
        if cmd[0]:
            ticket, paid = issue["ticket"], settled["paid"]
            check, plan = settled["check"], issue["plan"]
            entry = dict(event_id=event, before_ref=self.before, sequence=seq, action=ticket["action"])
            boundary = classify(self.previous, entry, value)
            require(boundary == settled["boundary"], "substituted trial boundary")
            verify_tickets(ticket, check, entry, self.previous, value, boundary, self.reads, self.finite)
            self.step += 1
            args = (seq, self.before, event, group, cmd, self.previous["frame"][-1], value["frame"],
                    boundary == "continuous", ticket, check)
            self.revisions.observe(self.step, args, plan, paid)
            proof = self.revisions.history.proofs
            for use in paid["uses"]:
                r = proof.readers[use["id"]]
                if not r.get("third") or use["status"] == "unknown":
                    continue
                n = len(use["members"])
                taught = proof.claims[r["claim"]]["sequence"]
                first = min(self.times[e] for e in r["roots"])
                self.timing["resolved"] += n
                self.timing["prior_all_evidence"] += n*int(taught < first)
                self.timing["prior_first_conflict"] += n*int(taught < self.times[r["events"][1]])
                self.timing["prior_new_role"] += n*int(taught < proof.first_role[r["purpose"]])
        else:
            require(not issue and not settled, "reset paid as a method invocation")
            self.reads.reset()
        self.before, self.previous, self.sequence = event, value, seq
        self.prefix = digest([self.prefix, cmd, row["response"]])

    def report(self):
        report = self.revisions.report()
        require(self.timing["resolved"] == report["counts"].get("third", 0), "lost third purpose")
        return dict(report, timing=self.timing)


def recover(source, directory, ref):
    game = ref["game"]
    legacy = file_digest(directory/"report.json") == OLD_PANEL
    if legacy:
        original = json.loads((directory/"report.json").read_bytes())["games"][game]
        require(file_digest(source/"summary.json") == OLD_ARCHIVE and original["source"] == ref and
                file_digest(source/(game+".json.gz")) == ref["records"] and
                file_digest(directory/(game+".jsonl.gz")) == original["trace"], "changed historical panel")
    state = Recall(game, availability=not legacy)
    with gzip.open(source/(game+".json.gz")) as contents, gzip.open(directory/(game+".jsonl.gz")) as trace:
        for row in json.load(contents):
            if row["command"][0]:
                a, b = json.loads(next(trace)), json.loads(next(trace))
                require(a["sequence"] == b["sequence"] == row["sequence"], "misbound issue")
                state.accept(row, a["issue"], b["closed"])
            else:
                state.accept(row)
            yield state, row
        require(not next(trace, None) and state.step == ref["steps"] and state.prefix == ref["prefix"],
                "missing command or changed original prefix")


def audit(source, directory):
    ledger = inventory(source, directory)
    results = {}
    for game, ref in ledger["included"].items():
        for state, _ in recover(source, directory, ref):
            pass
        results[game] = state.report()
    require(inventory(source, directory) == ledger, "altered archive during audit")
    summary = aggregate(results, "g50t-5849a774")
    timing = sum((v["timing"] for v in results.values()), Counter())
    return dict(summary, source=ledger["source"], inventory=file_digest(source/"summary.json"),
                panel=file_digest(directory/"report.json"), timing=timing, authority=False)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    print(encode(audit(args.source, args.directory)))
