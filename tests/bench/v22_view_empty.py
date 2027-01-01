"""Test the empty encodings of generated representations on prior public frames.

Three references and the prequential objective are specified by the researcher.
No row of the target may be supplied at prediction. A prediction must be an
actual inverse on empty input. Label names have no order or numerical meaning.
"""
import argparse
from collections import Counter, defaultdict
from itertools import product
import json
from pathlib import Path

from scripts import v22_view_construction as views
from tests.bench.v21_unseen_protocol import events, RESET
from tests.bench.v22_view_construction import check_file, score
from tests.bench.v22_relational_process import require


def complete_decoders(arity):
    """Quotient by behavior on all equality shapes; no selection by observed outcomes."""
    shapes = tuple(dict.fromkeys(views.equality_shape(values)
                                 for values in product(range(arity), repeat=arity)))
    representatives = {}
    for plan in views.derive_views(arity)[0]:
        if plan.missing is None:
            continue
        behavior = []
        for shape in shapes:
            index = plan.missing.index(shape)
            if index is None or plan.test.accepts(shape + (shape[index],)):
                break
            behavior.append(shape[index])
        else:
            identity = tuple(behavior)
            prior = representatives.get(identity)
            if prior is None or len(plan.missing.tests) < len(prior.missing.tests):
                representatives[identity] = plan
    return tuple(representatives.values())


def outcome(plans, known, universe):
    """Supply exactly the empty encoded object. Evaluate every alternative before pay."""
    tables = tuple(plan.decode(known, {}, universe) for plan in plans)
    require(all(table is not None and sum(table.values()) == universe for table in tables),
            "incomplete empty decoder")
    return tables


def select(tables, positions, loss):
    best = min(loss[index] for index in positions)
    winners = tuple(index for index in positions if loss[index] == best)
    answer = tables[winners[0]]
    if any(tables[index] != answer for index in winners[1:]):
        return None
    return answer


def compare(tables, fixed, before, answers, target, size, bucket):
    resized = {key: value.bit_count() for key, value in before.items()} != {
        key: value.bit_count() for key, value in target.items()}
    bucket["opportunity"].update(total=1, changed=int(before != target),
                                 static=int(before == target), cells=size)
    for label, answer in answers.items():
        bucket[label].update(score(answer, before, target, resized))
    left, right = answers["fixed"], answers["all"]
    changed = target != before
    distances = tuple(size - sum((mask & target.get(key, 0)).bit_count()
                                 for key, mask in table.items()) for table in tables)
    min_fixed = min(distances[index] for index in fixed)
    min_all = min(distances)
    bucket["after_only"].update(fixed_cells=min_fixed, all_cells=min_all,
                                 improved=int(min_all < min_fixed),
                                 fixed_changed_exact=int(changed and not min_fixed),
                                 all_changed_exact=int(changed and not min_all),
                                 changed_exclusive=int(changed and min_fixed > 0 and min_all == 0))
    bucket["paired"].update(
        changed_gained=int(changed and right == target != left),
        changed_lost=int(changed and left == target != right),
        changed_exclusive=int(changed and right == target and min_fixed > 0),
        gained=int(right == target != left), lost=int(left == target != right),
        added_errors=int(right is not None and right != target and left in (None, target)),
        removed_errors=int(left is not None and left != target and right in (None, target)))
    return distances


def replay(index, root, arity):
    plans = complete_decoders(arity)
    full = tuple(range(len(plans)))
    fixed = tuple(index for index, plan in enumerate(plans) if not plan.missing.tests)
    require(len(fixed) == arity, "constant source family is incomplete")
    seen = set()
    total = defaultdict(Counter)
    audit = Counter()
    games = defaultdict(lambda: defaultdict(Counter))
    for batch in ("final", "binding", "first", "second", "third", "relative"):
        source = index[batch]
        require(len(source["files"]) == 25, "incomplete public batch")
        for name, fingerprint in sorted(source["files"].items()):
            path = root / source["directory"] / name
            check_file(path, fingerprint)
            stream = iter(events(path))
            frames = []
            prior = None
            costs = {}
            for issue in stream:
                command = tuple(issue.command)
                if command == RESET:
                    prior = next(stream)
                    frames = [views.encode_values(prior.image)]
                    costs.clear()
                    continue
                identity = (prior.image, command)
                first = identity not in seen
                seen.add(identity)
                size = len(prior.image)
                ready = len(frames) == arity
                if ready:
                    tables = outcome(plans, tuple(frames), (1 << size) - 1)
                    loss = costs.setdefault(command, [0] * len(plans))
                    answers = {"fixed": select(tables, fixed, loss),
                               "all": select(tables, full, loss),
                               "hold": frames[-1]}
                # The input iterator has not yielded any part of the current receipt above.
                prior = next(stream)
                audit["issued"] += 1
                target = views.encode_values(prior.image)
                if not prior.aligned:
                    frames = [target]
                    costs.clear()
                    continue
                if first:
                    audit["first"] += 1
                    if not ready:
                        audit["insufficient"] += 1
                if ready:
                    bucket = games[name.split("-")[0]] if first else defaultdict(Counter)
                    distances = compare(tables, fixed, frames[-1], answers,
                                        target, size, bucket)
                    for index_id, distance in enumerate(distances):
                        loss[index_id] += distance
                frames = (frames + [target])[-arity:]
    for counts in games.values():
        for group, sample in counts.items():
            total[group].update(sample)
    require(total["opportunity"]["total"] + audit["insufficient"] == audit["first"],
            "incomplete accounting of first occurrences")
    for group in ("fixed", "all", "hold"):
        results = total[group]
        require(results["right"] + results["wrong"] + results["abstain"]
                == total["opportunity"]["total"], "prediction coverage mismatch")
    return dict(arity=arity, methods=len(plans), fixed=len(fixed), audit=audit, total=total,
                games=games)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("index", type=Path)
    cli.add_argument("root", type=Path)
    cli.add_argument("references", type=int)
    args = cli.parse_args()
    print(json.dumps(replay(json.loads(args.index.read_text()), args.root, args.references),
                     sort_keys=True))
