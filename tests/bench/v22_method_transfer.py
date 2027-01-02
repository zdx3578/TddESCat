"""Freeze a chronological prefix by archive order. Test only in new, cold segments."""
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import islice
from pathlib import Path
import argparse
import gzip
import json

from scripts.v22_failure_algebra import require
from scripts.v22_meta_history import History
from scripts.v22_meta_kernel import Kernel
from scripts.v22_meta_native import native
from scripts.v22_meta_projection import Teacher
from scripts.v22_meta_sources import Positions, Repair, Selector, digest
from scripts.v22_meta_writes import Template, expand, materialize
from scripts.v22_view_construction import project
from tests.bench.v21_unseen_protocol import RESET, canonical
from tests.bench.v22_failure_teaching import ORDER, games, records

TRAIN = ORDER[:3]


def token(command, before):
    return sha256(canonical(command) + before).hexdigest()


def freeze_value(value):
    if isinstance(value, bytes):
        return {"bytes": value.hex()}
    raise TypeError(type(value))


def restore(value):
    if isinstance(value, dict):
        require(set(value) == {"bytes"}, "unknown literal in method")
        return bytes.fromhex(value["bytes"])
    if isinstance(value, list):
        return tuple(map(restore, value))
    return value


def conditions(claim):
    if claim.confirmed and not claim.refuted:
        yield (), ((),), claim.samples[0].event, claim.confirmed
    for guard in claim.conditions:
        if guard.insufficient is None and guard.validation:
            yield guard.fields, tuple(sorted(guard.positive, key=repr)), guard.trained, guard.validation


class Bank:
    """No game names, target images or post hoc outcomes in method matching."""
    def __init__(self):
        self.definitions = {}
        self.claims = []
        self.templates = []
        self.episodes = []

    def collect(self, batch, game, name, initial, history, reader):
        require(batch in TRAIN and history.pending is None and reader.pending is None, "unpaid teacher")
        kernel = history.kernel
        segment = len(self.episodes)
        keys = sorted(token(command, image) for command, image in kernel.seen)
        self.episodes.append((batch, game, name, kernel.grid.shape, initial, keys))
        for command, branches in reader.revisions.by_command.items():
            for key, branch in branches.items():
                require(key == digest(branch.rule.data()), "changed teacher")
                self.definitions.setdefault(key, branch.rule.data())
                self.claims.append((command, segment, key, tuple(conditions(branch.claim)),
                                    branch.claim.refuted, sorted(branch.proofs.items())))
        for key, t in history.index.generated.templates.items():
            self.templates.append((segment, key, t.body, t.roots, t.learned))

    def seal(self, dest, index, seen, archives):
        require(len(archives) == len(TRAIN)*25 and all(a["batch"] in TRAIN for a in archives),
                "wrong freeze boundary")
        obj = dict(index=index, archive_order=TRAIN, segments=self.episodes, definitions=self.definitions,
                   rules=self.claims, templates=self.templates, archives=archives,
                   exposure=sorted(token(cmd, before) for before, cmd in seen))
        with gzip.GzipFile(filename="", fileobj=dest, mode="wb", mtime=0, compresslevel=2) as stream:
            stream.write(json.dumps(obj, separators=(",", ":"), sort_keys=True,
                                    default=freeze_value).encode())


class Frozen:
    """The student can see only programs and binding contracts, never a teacher's state."""
    def __init__(self, document, index):
        require(document["index"] == index and tuple(document["archive_order"]) == TRAIN,
                "crossed corpus")
        self.exposure = frozenset(document["exposure"])
        self.parents = []
        for batch, game, name, shape, initial, keys in document["segments"]:
            require(batch in TRAIN, "target entered teacher bank")
            self.parents.append((game, tuple(shape), frozenset([initial, *keys])))
        self.rules, self.traces = defaultdict(list), defaultdict(list)
        self.teachers = {}
        self.counts = Counter(segments=len(self.parents), claims=len(document["rules"]),
                              definitions=len(document["definitions"]), templates=len(document["templates"]))
        definitions = {}
        for cmd, source, key, guards, refuted, proofs in map(restore, document["rules"]):
            if not guards:
                self.counts["ineligible"] += 1
                continue
            if key not in definitions:
                slots, programs = restore(document["definitions"][key])
                repair = Repair(slots, tuple(Selector(*args) for args in programs))
                require(key == digest(repair.data()), "wrong frozen rule")
                definitions[key] = repair
            for fields, yes, trained, validation in guards:
                require(trained < validation and proofs and (fields or not refuted),
                        "unverified or contradicted definition")
                self.rules[cmd].append((source, key, definitions[key], fields, frozenset(yes)))
                selectors = tuple(s.fields for s in definitions[key].selectors)
                self.teachers.setdefault((source, key), Teacher(source, key, trained, validation, selectors))
                self.counts["supported"] += 1
        for source, key, body, evidence, trained in map(restore, document["templates"]):
            require(max(evidence) == trained, "missing generating evidence")
            self.traces[key].append((source, Template(body, evidence, trained)))

    def proposals(self, plan, positions, disjoint):
        """Rebind only preimage variables. A frozen teacher cannot grant control authority."""
        ticket = plan.ticket
        assignments = defaultdict(set)
        calls = Counter()
        values = {}
        for parent, key, rule, fields, yes in self.rules.get(ticket.command, ()):
            if parent not in disjoint or project(plan.facts, fields) not in yes:
                continue
            if key not in values:
                values[key] = rule.emit(ticket, positions)
                calls["evaluated_rules"] += 1
            if values[key] is not None:
                assignments[values[key]].add(parent)
        probes = defaultdict(set)
        for entry, _ in plan.admitted:
            for parent, template in self.traces.get((entry.family, len(entry.table.rows)), ()):
                if parent not in disjoint:
                    continue
                calls["binding_tests"] += 1
                values = template.bind(entry.table.rows)
                if values is not None:
                    require(expand(template.body, values) == entry.table.rows, "changed specialization")
                    probes[entry].add(parent)
        return assignments, probes, calls


def propose(answers, probes, permitted, active):
    # Incompatible complete proposals are reported, never rewarded as a consensus.
    votes = {k for k, sources in answers.items() if not sources.isdisjoint(permitted)}
    trace = History._best(e for e, sources in probes.items() if not sources.isdisjoint(permitted))
    advanced = materialize(active.before, trace.table.rows) if trace else None
    return (next(iter(votes)) if len(votes) == 1 else None, advanced, len(votes) > 1)


def contrast(value, actual, active, local):
    """A foreign template can filter an already executable local answer.

    Removing the teacher reopens all local options. Equal answers cannot be
    credited as knowledge obtained from the parent.
    """
    right = value == actual
    return Counter(used=1, correct=int(right), gained=int(right and actual != active),
                   lost=int(not right and actual == active), different=int(value != active),
                   local_difference=int(value != local), gained_vs_local=int(right and local != actual),
                   lost_vs_local=int(not right and local == actual))


def test(bank, catalog, root, gate):
    observed = set(bank.exposure)
    results, work, sample, by_game = defaultdict(Counter), Counter(), {}, defaultdict(Counter)
    chain = sha256()
    inverted = defaultdict(set)
    for i, (_, _, keys) in enumerate(bank.parents):
        for key in keys:
            inverted[key].add(i)
    n = 0
    for batch, game, name, stream in islice(records(catalog, root, games(catalog)), len(TRAIN)*25, None):
        require(batch not in TRAIN, "overlapping batch")
        n += 1
        kernel = history = positions = eligible = other_games = None
        for issue in stream:
            cmd = issue.command
            if cmd != RESET:
                require(kernel is not None, "missing cold start")
                key = token(cmd, kernel.before)
                fresh = key not in observed
                observed.add(key)
                ticket = kernel.ask(cmd)
                if cmd[0] != 7:
                    eligible.difference_update(inverted.get(key, ()))
                    plan = history.issue(ticket)
                    positions.open(ticket)
                    if fresh:
                        claims, proposals, cost = bank.proposals(plan, positions, eligible)
                        work.update(cost)
                        foreign = eligible.intersection(other_games)
                        responses = {"disjoint": propose(claims, proposals, eligible, ticket),
                                     "cross_game": propose(claims, proposals, foreign, ticket)}
                        # This local comparator was issued by a cold History
                        # that has never admitted a frozen parent.
                        local_answer = plan.answers["split"]
                        seal = {q: [sha256(x).hexdigest() if x is not None else None for x in options[:2]]
                                for q, options in responses.items()}
                        chain.update(canonical([batch, game, issue.step, key, seal]))
            receipt = next(stream)
            if cmd != RESET:
                size = receipt.height * receipt.width
                frames = tuple(receipt.pixels[i:i+size] for i in range(0, len(receipt.pixels), size))
                result = kernel.pay(ticket, receipt.image if receipt.aligned else None,
                                    windows=frames if receipt.aligned else ())
                if cmd[0] != 7:
                    history.settle(plan, result, frames)
                if fresh and receipt.aligned:
                    work["fresh"] += 1
                    active = ticket.answer == receipt.image
                    work["active_correct"] += int(active)
                    work["local_correct"] += int(local_answer == receipt.image)
                    for scope, (prediction, recall, conflict) in responses.items():
                        work[scope + "/conflict"] += int(conflict)
                        for family, value in (("rule", prediction), ("trace", recall)):
                            k = scope + "/" + family
                            if value is None:
                                results[k]["abstained"] += 1
                                continue
                            payment = contrast(value, receipt.image, ticket.answer, local_answer)
                            results[k].update(payment)
                            by_game[k + "/" + game].update(payment)
                            if value != ticket.answer and k not in sample:
                                sample[k] = dict(file=name, batch=batch, step=issue.step, command=cmd,
                                                 hit=bool(payment["correct"]))
            if not receipt.aligned:
                grid = receipt.height, receipt.width
                kernel = Kernel(grid, receipt.image, gate.factor, paired=True)
                history, positions = History(kernel, gate.factor), Positions(kernel.grid)
                start = token(RESET, receipt.image)
                eligible = {i for i, (_, shape, keys) in enumerate(bank.parents)
                            if shape == grid and start not in keys}
                other_games = {i for i, (source, _, _) in enumerate(bank.parents) if source != game}
    require(n == (len(ORDER)-len(TRAIN))*25, "missing holdout")
    for v in results.values():
        require(v["used"] + v["abstained"] == work["fresh"], "missing transfer opportunity")
    return dict(archives=n, counts=bank.counts, work=work, groups=results, first=sample,
                by_game=by_game, digest=chain.hexdigest())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("index", type=Path)
    parser.add_argument("root", type=Path)
    parser.add_argument("gap", type=Path)
    parser.add_argument("bundle", type=Path)
    args = parser.parse_args()
    index = sha256(args.index.read_bytes()).hexdigest()
    with gzip.open(args.bundle) as stream:
        bank = Frozen(json.load(stream), index)
    with native(args.gap) as gate:
        report = test(bank, json.loads(args.index.read_bytes()), args.root, gate)
        report.update(native=gate.report(), bundle=sha256(args.bundle.read_bytes()).hexdigest())
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
