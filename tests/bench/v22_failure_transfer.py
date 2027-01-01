"""Cross-fit the count-derived set expressions on chronological public pixels."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import product
import json
from pathlib import Path

from scripts.v22_failure_algebra import Diagram, require
from tests.bench.v21_unseen_protocol import RESET
from tests.bench.v22_failure_sets import digest, freeze, native
from tests.bench.v22_failure_teaching import games, records, fingerprint


class Predictor:
    def __init__(self, model):
        universe = Diagram(product(range(3), repeat=3))
        self.programs = tuple(freeze(item["program"]) for item in model["generated"]["maps"])
        identities = tuple(tuple(item["output"]) for item in model["generated"]["maps"])
        require(len(set(identities)) == len(identities), "duplicate behavior")
        for item, program in zip(identities, self.programs, strict=True):
            require(universe.output(universe.evaluate(program)[1]) == item,
                    "changed program or native behavior")
        self.arms = {name: tuple(identities.index(tuple(item["output"])) for item in model[name]["maps"])
                     for name in ("old", "generated", "rebuilt")}
        self.answers = {}
        self.loss = {}
        self.pending = None

    def outputs(self, row):
        if row not in self.answers:
            diagram = Diagram((row,))
            values = []
            for program in self.programs:
                sort, bits = diagram.evaluate(program)
                require(sort == "point" and bits.bit_count() == 1, "undefined at a real input")
                values.append(diagram.output(bits)[0])
            self.answers[row] = tuple(values)
        return self.answers[row]

    def ask(self, frames, command):
        require(self.pending is None and len(frames) == 3 and len(set(map(len, frames))) == 1,
                "invalid prefix")
        costs = self.loss.setdefault(command, [0] * len(self.programs))
        rows = dict.fromkeys(zip(*frames, strict=True))
        table = {row: self.outputs(row) for row in rows}
        predictions = {}
        ties = {}
        for name, arm in self.arms.items():
            best = min(costs[index] for index in arm)
            winners = tuple(index for index in arm if costs[index] == best)
            ties[name] = winners
            predictions[name] = (winners[0] if all(
                all(outputs[index] == outputs[winners[0]] for index in winners[1:])
                for outputs in table.values()) else None)
        self.pending = (frames, command, table, predictions, ties, tuple(costs))
        return dict(predictions)

    def pay(self, command, target):
        require(self.pending is not None and self.pending[1] == command, "crossed receipt")
        frames, _, table, predictions, ties, prior = self.pending
        self.pending = None
        if target is None:
            self.loss.clear()
            return None
        width = len(self.programs)
        distances = [0] * width
        outside = 0
        reachable_fit = (1 << width) - 1
        for entry, count in Counter(zip(*frames, target, strict=True)).items():
            row, value = entry[:-1], entry[-1]
            accepted = 0
            for index, output in enumerate(table[row]):
                if output == value:
                    accepted |= 1 << index
                else:
                    distances[index] += count
            if value not in row:
                outside += count
                require(not accepted, "invented a value outside all supplied points")
            else:
                require(accepted, "missing copy source")
                reachable_fit &= accepted
        self.loss[command] = [cost + delta for cost, delta in zip(prior, distances, strict=True)]
        group = {name: None if answer is None else distances[answer] == 0
                 for name, answer in predictions.items()}
        changed = frames[-1] != target
        group["hold"] = not changed
        best = min(distances)
        fixed = min(distances[index] for index in self.arms["old"])
        require((best > 0) == bool(outside or not reachable_fit), "lost obstruction")
        return dict(verdict=group, available=not best, exclusive=changed and not best and fixed > 0,
                    changed=changed, resized=Counter(frames[-1]) != Counter(target),
                    outside=outside, conflict=not reachable_fit, best=best, fixed=fixed,
                    winners=ties["generated"], selected=predictions["generated"],
                    allowed=tuple(index for index, error in enumerate(distances) if not error),
                    costs=prior, size=len(target))


def summarize(bucket, result, overlap):
    group = result["verdict"]
    before, now = group["old"], group["generated"]
    changed, outside, conflict = (result[key] for key in ("changed", "outside", "conflict"))
    bucket["opportunity"].update(total=1, changed=int(changed), cells=result["size"],
                                  support_overlap=int(overlap))
    for name, answer in group.items():
        counts = bucket[name]
        if answer is None:
            counts["abstain"] += 1
        elif answer:
            counts["right"] += 1
            counts["changed_right" if changed else "static_right"] += 1
            counts["resized_right"] += int(result["resized"])
        else:
            counts["wrong"] += 1
            counts["static_damage"] += int(not changed)
    paired = bucket["paired"]
    paired.update(gained=int(now is True and before is not True),
                  lost=int(before is True and now is not True),
                  changed_gained=int(changed and now is True and before is not True),
                  changed_lost=int(changed and before is True and now is not True),
                  added_errors=int(now is False and before is not False),
                  removed_errors=int(before is False and now is not False))
    if result["exclusive"]:
        why = "correct" if now else "tie" if now is None else "wrong"
        bucket["exclusive"][why] += 1
        bucket["exclusive"]["no_prior_loss"] += int(not any(result["costs"]))
        bucket["exclusive"]["overlap"] += int(overlap)
        bucket["exclusive"]["overlap_right"] += int(overlap and bool(now))
    if changed:
        reason = ("available" if not (outside or conflict) else "both" if outside and conflict
                  else "missing_value" if outside else "incompatible")
        bucket["ceiling"][reason] += 1
    bucket["ceiling"].update(outside_cells=outside, best_cells=result["best"],
                             fixed_cells=result["fixed"])


def replay(catalog, root, seal):
    names = games(catalog)
    learners = {}
    support = {}
    for fold, model in enumerate(seal["folds"]):
        require(tuple(model["training"]) == names[fold::2], "fold mismatch")
        learners[fold] = Predictor(model)
        support[fold] = set(model["frames"])
    seen, examples = set(), {}
    audit = Counter()
    totals = defaultdict(lambda: defaultdict(Counter))
    active = sha256()
    for batch, game, name, stream in records(catalog, root, names):
        fold = 1 - names.index(game) % 2
        require(game not in seal["folds"][fold]["training"], "self instruction")
        agent = learners[fold]
        agent.loss.clear()
        frames, impacted = [], False
        for issue in stream:
            command = tuple(issue.command)
            if command == RESET:
                agent.loss.clear()
                frames = [next(stream).image]
                impacted = fingerprint(frames[0]) in support[fold]
                continue
            key = frames[-1], command
            fresh = key not in seen
            seen.add(key)
            ready = len(frames) == 3
            if ready:
                predictions = agent.ask(frames, command)
                active.update(digest([batch, name, issue.step, command, predictions,
                                      [fingerprint(frame) for frame in frames]]).encode())
            receipt = next(stream)
            target = receipt.image
            touched = impacted or fingerprint(target) in support[fold]
            audit["issued"] += 1
            audit["action/" + str(command[0])] += 1
            if ready:
                result = agent.pay(command, target if receipt.aligned else None)
            if not receipt.aligned:
                frames = [target]
                impacted = fingerprint(target) in support[fold]
                continue
            audit["aligned"] += 1
            if fresh:
                audit["fresh"] += 1
                if not ready:
                    audit["short"] += 1
                else:
                    for label in ("all", "game/" + game, "fold/" + str(fold),
                                  "action/" + str(command[0]), "batch/" + batch):
                        summarize(totals[label], result, touched)
                    code = ("novel_" + str(result["verdict"]["generated"]) if result["exclusive"]
                            else "both" if result["outside"] and result["conflict"]
                            else "outside" if result["outside"] else "conflict" if result["conflict"]
                            else "other")
                    examples.setdefault(code, dict(batch=batch, file=name, step=issue.step,
                                                   command=command, fold=fold, result=result,
                                                   observed=[fingerprint(frame) for frame in frames],
                                                   received=fingerprint(target)))
            frames = (frames + [target])[-3:]
            impacted = touched
    audit["unique"] = len(seen)
    require(all(agent.pending is None for agent in learners.values()), "missing settlement")
    for counts in totals.values():
        for arm in ("old", "generated", "rebuilt", "hold"):
            require(sum(counts[arm][key] for key in ("right", "wrong", "abstain"))
                    == counts["opportunity"]["total"], "unaccounted prediction")
    require(totals["all"]["opportunity"]["total"] + audit["short"] == audit["fresh"],
            "unaccounted inputs")
    return dict(audit=audit, totals=totals, examples=examples, prospective_digest=active.hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("index", type=Path)
    parser.add_argument("root", type=Path)
    parser.add_argument("gap", type=Path)
    parser.add_argument("teaching", nargs=2, type=Path)
    args = parser.parse_args()
    reports = [json.loads(item.read_text()) for item in args.teaching]
    frozen = native(args.gap.resolve(), reports)
    report = replay(json.loads(args.index.read_text()), args.root, frozen)
    print(json.dumps(dict(seal=digest(frozen), report=report), sort_keys=True))
