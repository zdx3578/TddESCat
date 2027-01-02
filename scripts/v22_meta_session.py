"""One causal interface for prospective dispatch and a separate recorded-prefix audit."""
from collections import Counter
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import tomllib

from scripts.v22_failure_algebra import require
from scripts.v22_meta_choice import Competition, reconcile
from scripts.v22_meta_history import History
from scripts.v22_meta_kernel import Kernel
from scripts.v22_meta_native import native
from scripts.v22_meta_preview import preview
from scripts.v22_meta_sources import SourceLearning


def freeze(ticket):
    record = dict(event=ticket.event, command=ticket.command, before=sha256(ticket.before).hexdigest(),
                answer=None if ticket.command[0] == 7 else sha256(ticket.answer).hexdigest(),
                selected=ticket.selected, probe=ticket.probe,
                offers=[(item.method, item.program.origins, sha256(item.endpoint).hexdigest())
                        for item in ticket.offers])
    if ticket.pairs:
        record["comparisons"] = [pair.seal(ticket.before) for pair in ticket.pairs]
    return record


def unpack(raw):
    require(raw and raw[0] and all(len(row) == len(raw[0]) for row in raw), "invalid public frame")
    return (len(raw), len(raw[0])), bytes(value for row in raw for value in row)


class Session:
    @classmethod
    def observer(cls, gate, stream, *, live, profile=None):
        """Shared plan for new immutable runs and their independent replay.

        Keep the baseline and every competing payment. The separate
        scheduling experiment can change the training history.
        """
        return cls(gate, stream, live=live, profile=profile, incremental="witness",
                   compile_reads=True, choice="consensus")

    def __init__(self, gate, stream, *, live, paired=True, profile=None, sources=True, refine=True,
                 recall=True, incremental=True, frozen=None, compile_reads=False, choice="off"):
        require(choice == "off" or (choice in ("compare", "schedule", "consensus") and recall and sources and refine),
                "method choice needs both observers and paid obligations")
        self.consensus = None
        self.choice, self.competition = choice, None
        self.sources, self.reader = sources, None
        self.refine = refine
        self.recall, self.incremental, self.frozen = recall, incremental, frozen
        self.compile_reads = compile_reads
        self.history = None
        self.paired, self.profile = paired, profile
        self.gate, self.stream, self.live = gate, stream, live
        self.kernel = None
        self.digest = sha256()
        self.steps = 0
        self.segments = 0
        self.stats = Counter()
        self.window = Counter()
        self.ticket = None

    def write(self, kind, record):
        row = dict(kind=kind, segment=self.segments, step=self.steps, record=record)
        line = json.dumps(row, sort_keys=True, separators=(",", ":"), allow_nan=False).encode() + b"\n"
        self.digest.update(line)
        self.stream.write(line)
        if self.live and kind == "issue":
            self.stream.flush()
            os.fsync(self.stream.fileno())

    def start(self, shape, image):
        require(self.ticket is None, "unsettled predecessor")
        self.segments += 1
        self.kernel = Kernel(shape, image, self.gate.factor, paired=self.paired, profile=self.profile)
        if self.sources:
            self.reader = SourceLearning(self.kernel.grid, self.gate.factor, refine=self.refine,
                                         compile_reads=self.compile_reads)
        if self.recall:
            self.history = History(self.kernel, self.gate.factor, incremental=self.incremental,
                                   frozen=self.frozen)
        if self.choice != "off":
            self.competition = Competition()

    def preview(self, menu, admitted, *, protected=()):
        return preview(self.kernel, self.reader, self.history, menu, admitted, protected=protected)

    def withdraw_support(self, event):
        """Remove proof support from both observers, preserving the original public history."""
        require(self.ticket is None and self.kernel and 0 < event <= self.kernel.event,
                "support is not part of this paid prefix")
        if self.history:
            self.history.withdraw(event)
        if self.reader:
            self.reader.withdraw(event)
        if self.competition:
            self.competition.credit.clear()
        self.write("withdraw", dict(event=event))

    def issue(self, command, shape, image):
        require(self.ticket is None and self.kernel is not None and not self.kernel.closed and
                self.kernel.grid.shape == shape and self.kernel.before == image, "crossed prefix")
        self.ticket = self.kernel.ask(tuple(command))
        self.steps += 1
        record = freeze(self.ticket)
        if self.reader and command[0] != 7:
            record["recommendation"] = self.reader.issue(self.ticket).seal()
            if self.reader.revisions:
                record["preconditions"] = self.reader.revisions.pending.seal()
        if self.history and command[0] != 7:
            revision = self.reader.revisions.pending if self.reader and self.reader.revisions else None
            record["recall"] = self.history.issue(self.ticket, revision).seal()
            if self.competition:
                contest = self.competition.issue(self.history.pending)
                if contest:
                    record["competition"] = contest.seal()
                if self.choice == "consensus":
                    self.consensus = reconcile(self.history.pending, self.reader.pending, revision, contest)
                    record["consensus"] = self.consensus.seal()
        record["rules"] = [[(law.fields, law.mapping) for law in offer.program.rules]
                           for offer in self.ticket.offers]
        self.write("issue", record)

    def settle(self, command, aligned, shape, frames):
        require(self.ticket is not None and tuple(command) == self.ticket.command and
                type(aligned) is bool and frames and
                (not aligned or shape == self.kernel.grid.shape), "wrong public receipt")
        result = self.kernel.pay(self.ticket, frames[-1] if aligned else None,
                                 windows=frames if aligned else ())
        count = Counter(commands=1, aligned=int(aligned))
        recovery = None
        if self.consensus:
            if aligned:
                right = self.consensus.answer == frames[-1]
                net = int(right) - int(self.ticket.answer == frames[-1])
                result["consensus"] = dict(correct=right, net=net)
                count.update(consensus_hits=int(right), consensus_added=int(net > 0),
                             consensus_lost=int(net < 0))
            self.consensus = None
        if self.competition and self.competition.pending:
            trial = self.competition.pending
            verdict = self.competition.settle(self.history.pending, result, frames[-1] if aligned else None)
            result["competition"] = verdict
            if aligned:
                count.update(contests=1, chosen=int(trial.selected is not None),
                             competition_hits=int(verdict["correct"]))
                if (self.choice == "schedule" and verdict["recovered"] and
                        self.kernel.problem.cause != "selection"):
                    recovery = trial
                    count["avoided_fits"] += 1
        if self.reader and self.reader.pending is not None:
            problem = self.kernel.problem if self.refine else None
            if problem:
                result["problem"] = problem.seal()
            source = self.reader.settle(self.reader.pending, frames[-1] if aligned else None,
                                        result.get("novel", False), problem=problem,
                                        recovery=recovery,
                                        windows=frames if aligned else ())
            result["sources"] = source
            if aligned:
                if "revision" in source:
                    count.update({"revision/" + k: int(source["revision"][k])
                                  for k in ("unchanged", "withdrawn", "refined")})
                count.update(source_use=int(source["use"]), source_test=int("candidate_right" in source),
                             source_validated=int("validated" in source), source_refuted=int("refuted" in source),
                             source_gained=int(source["net"] > 0), source_lost=int(source["net"] < 0),
                             combined_correct=int(source["correct"]))
        if self.history and self.history.pending:
            recovery = self.history.settle(self.history.pending, result, frames)
            result["recall"] = recovery
            for name, correct in recovery.get("correct", {}).items():
                count["recall/" + name] = int(correct)
            if self.history.native.new:
                result["recall_proofs"] = tuple(self.history.native.new)
                self.history.native.new.clear()
        if aligned:
            correct = result["status"] == "right"
            changed = bool(result["changed"])
            count.update(used=int(self.ticket.selected is not None), correct=int(correct),
                         fresh=int(result["novel"]), fresh_correct=int(result["novel"] and correct),
                         added=int(correct and changed), lost=int(not correct and not changed),
                         changed=int(changed))
            for row in result.get("contributions", ()):
                count["observed/" + row["state"]] += 1
                if row["charged"]:
                    count.update(credited=1, gained=int(row["net"] > 0), sacrificed=int(row["net"] < 0),
                                 same_answer=int(row["same"]), replaced=int(not row["same"]))
            result["proofs"] = self.kernel.native.new
        self.stats.update(count)
        self.window.update(count)
        self.write("receipt", result)
        self.ticket = None
        if self.steps % 5 == 0:
            self.write("review", dict(self.window))
            self.window.clear()
        if not aligned:
            self.start(shape, frames[-1])
        return result

    def audit(self, command, prior, data, aligned):
        require(not self.live, "a receipt cannot open a prospective experiment")
        if command[0] == 0:
            self.start(*unpack(data["frame"][-1]))
            return
        self.issue(command, *unpack(prior["frame"][-1]))
        shape, image = unpack(data["frame"][-1])
        frames = tuple(unpack(frame)[1] for frame in data["frame"]) if aligned else (image,)
        self.settle(command, aligned, shape, frames)

    def report(self):
        require(self.ticket is None and self.steps == self.stats["commands"], "missing payment")
        if self.choice == "consensus":
            require(self.stats["consensus_hits"] == self.stats["correct"] +
                    self.stats["consensus_added"] - self.stats["consensus_lost"], "unbalanced consensus")
        if self.sources:
            require(self.stats["combined_correct"] == self.stats["correct"] +
                    self.stats["source_gained"] - self.stats["source_lost"], "unbalanced source payments")
        return dict(prospective=self.live, authority=False, counts=dict(self.stats), method_policy=self.policy(),
                    segments=self.segments, transcript=self.digest.hexdigest(), tail=dict(self.window))

    def policy(self):
        return dict(incremental=self.incremental, compile_reads=self.compile_reads, choice=self.choice)


@contextmanager
def configured(settings):
    config = tomllib.loads(Path(settings).read_text(encoding="utf-8"))
    versions = [config["versions"][key] for key in ("gap", "cap", "finsets_for_cap")]
    with native(config["executable"], config["package_roots"]) as gate:
        require(gate.versions == versions, "wrong native factor runtime")
        yield gate
