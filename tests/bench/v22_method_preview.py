"""Stop only after recording both a new recommendation and a strict switch, or EOF."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryFile

from scripts.v22_failure_algebra import require
from scripts.v22_meta_native import native
from scripts.v22_meta_session import Session
from tests.bench.v21_unseen_protocol import RESET, canonical
from tests.bench.v22_failure_teaching import games, records


def eligible(prior, bound):
    """All ordinary listed scalar commands; clicks only at previously issued screen points."""
    return tuple((a, -1, -1) for a in sorted(prior.menu) if 1 <= a <= 5) + (
        tuple(bound) if 6 in prior.menu and (prior.height, prior.width) == (64, 64) else ())


def replay(catalog, root, gate, stop=True):
    counters, cases, advice = Counter(), {}, sha256()
    for batch, game, name, stream in records(catalog, root, games(catalog)):
        with TemporaryFile() as journal:
            session = Session(gate, journal, live=False)
            prior, bound = None, {}
            for event in stream:
                action = event.command
                if action != RESET:
                    menu = eligible(prior, bound)
                    stamp = session.digest.digest(), session.kernel.event
                    compare = session.preview(prior.menu, menu)
                    require(stamp == (session.digest.digest(), session.kernel.event) and
                            session.kernel.pending is None and session.history.pending is None and
                            session.reader.pending is None, "preview wrote into the actual stream")
                    advice.update(canonical(compare))
                    counters.update(pairs=1, candidates=len(menu), multiple=int(len(menu) > 1),
                                    click_candidates=sum(q[0] == 6 for q in menu))
                    if compare["tied_alternative"]:
                        counters["tied"] += 1
                        cases.setdefault("tie", dict(batch=batch, game=game, file=name,
                                                    step=event.step, advice=compare))
                    if compare["different"]:
                        kind = "switch" if compare["without"] else "previously_unknown"
                        counters[kind] += 1
                        if "first" not in cases or kind not in cases:
                            item = dict(batch=batch, game=game, file=name, step=event.step,
                                        segment=session.segments, prefix=session.digest.hexdigest(),
                                        advice=compare, actual_command=action)
                            cases.setdefault("first", item)
                            cases.setdefault(kind, item)
                    session.issue(action, (prior.height, prior.width), prior.image)
                receipt = next(stream)
                shape = receipt.height, receipt.width
                if action == RESET:
                    session.start(shape, receipt.image)
                else:
                    n = receipt.height * receipt.width
                    frames = tuple(receipt.pixels[i:i+n] for i in range(0, len(receipt.pixels), n))
                    session.settle(action, receipt.aligned, shape, frames)
                    counters["paid"] += 1
                    if receipt.aligned and action[0] == 6:
                        bound[action] = None
                if not receipt.aligned:
                    bound.clear()
                prior = receipt
                if stop and "switch" in cases and "previously_unknown" in cases:
                    require(counters["paid"] == counters["pairs"], "unpaid sample")
                    return dict(coverage=counters, cases=cases, chain=advice.hexdigest(), complete=False)
    require(counters["paid"] == counters["pairs"], "unpaid stream")
    return dict(coverage=counters, cases=cases, chain=advice.hexdigest(), complete=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("index", type=Path)
    parser.add_argument("root", type=Path)
    parser.add_argument("gap", type=Path)
    parser.add_argument("--all", action="store_true")
    args = parser.parse_args()
    with native(args.gap) as gate:
        result = replay(json.loads(args.index.read_bytes()), args.root, gate, not args.all)
        result["native"] = gate.report()
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
