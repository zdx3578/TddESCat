"""Cold reconstruction of every teaching, transfer and withdrawal decision."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter_ns

from scripts.v22_finite_methods import (
    covers_lesson, induce, propose, seal, selected, settle, upgrade, usable, without_upgrade,
)
from scripts.v22_operational import digest, require


def boundary_test(blocks, scope, alternatives):
    # Choose all thresholds from the frozen computations alone. A
    # crossing demonstrates a search bound, not a new observed outcome.
    costs = {name: packet["answer"]["certificate"]["charged"]
             for name, (_, packet) in alternatives.items()}
    levels = sorted({n for c in costs.values() for n in (c-1, c) if n >= 0})
    checks = []
    for limit in levels:
        row = {}
        for name, (method, packet) in alternatives.items():
            tested = propose(blocks, **scope, method=method, budget=limit)
            actual = tested["answer"]
            if limit < costs[name]:
                require(actual["state"] == "pending" and actual["certificate"]["charged"] == limit,
                        "premature search completion")
            else:
                restored = dict(actual, certificate=dict(actual["certificate"],
                                                        budget=packet["answer"]["certificate"]["budget"]))
                require(digest(restored) == digest(packet["answer"]), "search changed after completion")
            row[name] = actual["state"]
        checks.append([limit, row])
    return dict(costs=costs, tested=checks)


def audit(source, issued, *, refine=True, typed=True, reconsider=True, boundaries=False):
    teachers, methods = [], []
    traces, projections, reopened = {}, [], []
    coverage = Counter()
    thresholds, probed, rebound = [], set(), []
    seen, ids, parents = set(), set(), set()
    counters = defaultdict(Counter)
    changes, confirmations = [], set()
    proofs = []
    with source.open() as rows, issued.open() as purported:
        records = zip(map(json.loads, rows), map(json.loads, purported), strict=True)
        for epoch, (r, receipt) in enumerate(records, 1):
            key = (r["batch"], r["game"], r["tick"])
            require(key not in ids and list(key) == receipt["id"], "mispaired opportunity")
            ids.add(key)
            parent = f'{r["batch"]}/{r["game"]}/{r["segment"]}'
            scope = dict(parent=parent, roots=r["source_origins"], epoch=epoch,
                         extent=r["extent"], frame=r["frame"])
            # All arms bind the same paid history. Reuse the already
            # checked ordinary search only when no method can run.
            ordinary = propose(r["blocks"], **scope)

            def predict(method, removed=()):
                if ordinary["state"] == "missing" or method is None:
                    return ordinary
                mode = usable(method, parent, scope["roots"], epoch, set(removed))
                if mode == "bound":
                    return propose(r["blocks"], method=method, invalid=removed, **scope)
                body = {k: v for k, v in ordinary.items() if k != "seal"}
                body["state"] = mode
                return seal(**body)

            current_method = selected(methods, r["blocks"], parent=parent, roots=scope["roots"],
                                      epoch=epoch, reconsider=reconsider)
            ancestors = [m for m in methods if m["seal"] in current_method["lineage"]]
            packet = predict(current_method)
            blocked = predict(methods[-1]) if methods and methods[-1] != current_method else None
            if reconsider:
                require((blocked and blocked["seal"]) == receipt["blocked"], "wrong rechecked ancestor")
            if blocked:
                require(blocked["state"] == "overlap" and blocked["answer"] == ordinary["answer"] and
                        packet["used"] == current_method["seal"] and packet["state"] == "bound" and
                        packet["used"] in methods[-1]["lineage"], "unlicensed ancestor")
            previous = predict(ancestors[-1]) if ancestors else None
            initial = without_upgrade(current_method) if methods else None
            repeated = predict(initial) if initial else None
            if refine:
                require((repeated and repeated["seal"]) == receipt["repeated"], "wrong previous method")
            root = ancestors[0] if ancestors else current_method
            deleted = predict(current_method, [root["seal"]]) if methods else None
            require(ordinary["seal"] == receipt["ordinary"] and digest(packet) == digest(receipt["packet"]),
                    f"unexpected search, role, parent or bound at {epoch}")
            require((previous and previous["seal"]) == receipt["previous"] and
                    (deleted and deleted["seal"]) == receipt["retired"], "wrong descendant comparison")
            if deleted:
                require(deleted["answer"] == ordinary["answer"], "incomplete withdrawal")
            base = ordinary["answer"]["certificate"]
            current = packet["answer"]["certificate"]
            require(digest(base) == digest(dict(current, charged=base["charged"], checks=base["checks"])),
                    "changed answer set")
            require(current["charged"] <= base["charged"], "excess search")
            for control in (previous, repeated):
                if control:
                    alternative = control["answer"]["certificate"]
                    require(digest(base) == digest(dict(alternative, charged=base["charged"],
                                                        checks=base["checks"])), "wrong control result")
            coverage[packet["answer"]["state"]] += 1
            owner = (parent, packet["used"])
            if (boundaries and repeated and owner not in probed and packet["usage"] and
                    packet["usage"]["projection"]["layers"] and
                    previous["answer"]["certificate"]["charged"] > current["charged"]):
                probed.add(owner)
                candidates = dict(ordinary=(None, ordinary), ancestor=(ancestors[-1], previous),
                                  repeated=(initial, repeated), new=(current_method, packet))
                probe = boundary_test(r["blocks"], scope, candidates)
                thresholds.append(dict(key=key, **probe))
            # Inspect answers only after freezing all competing programs.
            confirmation = r["origin"]
            outcome = settle(packet, r["actual"], confirmation)
            first = r["first"] and r["unseen"] and outcome["fresh"] and confirmation not in seen
            if confirmation:
                seen.add(confirmation)
            eligible = first and packet["usage"] and packet["usage"]["calls"]
            if blocked:
                rebound.append(dict(key=key, parent=parent, first=first, before=base["charged"],
                                    after=current["charged"], correct=outcome["correct"],
                                    state=packet["answer"]["state"]))
            stage = 1+len(ancestors) if current_method else 0
            totals = counters[f'{r["batch"]}/{stage}']
            totals.update(opportunities=1, solved=outcome["offered"], correct=outcome["correct"],
                          bound=packet["state"] == "bound", first=first,
                          all_ordinary_ns=receipt["elapsed"]["ordinary_ns"],
                          all_generated_ns=receipt["elapsed"]["generated_ns"],
                          all_settle_ns=receipt["elapsed"]["settle_ns"],
                          all_controls_ns=receipt["elapsed"]["controls_ns"])
            lesson = outcome["lesson"]
            learned = None
            if eligible:
                parts = packet["usage"]
                samples = receipt["elapsed"]["samples"]
                require(len(samples) == 4, "incomplete balanced repeats")
                modes = {"baseline", "derived"} | ({"previous", "repeated"} if repeated else set())
                for sample in samples:
                    require(set(sample) == modes, "incomplete timing controls")
                    totals.update({mode + "_" + k: n for mode, values in sample.items()
                                   for k, n in values.items()})
                totals.update(active=1, baseline=base["charged"], after=current["charged"],
                              baseline_checks=base["checks"], checks=current["checks"],
                              forms=parts["generated"], inequalities=parts["inequalities"],
                              active_correct=outcome["correct"], active_wrong=outcome["offered"]
                              and not outcome["correct"], empty_correct=not r["actual"],
                              ordinary_ns=receipt["elapsed"]["ordinary_ns"],
                              generated_ns=receipt["elapsed"]["generated_ns"])
                if previous:
                    old = previous["answer"]["certificate"]
                    totals.update(previous=old["charged"], deeper_gain=old["charged"] > current["charged"])
                    if repeated:
                        stats = parts["projection"]
                        old_work = previous["usage"]
                        repeat_work = repeated["usage"]
                        repeated_count = repeated["answer"]["certificate"]["charged"]
                        totals.update(repeated=repeated_count, previous_rows=old_work["inequalities"],
                                      repeated_rows=repeat_work["inequalities"],
                                      **{"projection_"+k: n for k, n in stats.items()})
                        projections.append(dict(key=key, parent=parent, roots=digest(packet["roots"]),
                                                source=confirmation, previous=old["charged"],
                                                repeated=repeated_count, current=current["charged"],
                                                scope=stats, correct=outcome["correct"],
                                                offered=outcome["offered"], empty=not r["actual"],
                                                lesson=bool(lesson)))
                if (lesson and lesson["shape"]["word"] == current_method["program"]["word"]
                        and parent not in parents and confirmations.isdisjoint(lesson["roots"])):
                    confirmations.update(lesson["roots"])
                    changes.append(dict(key=key, stage=stage, baseline=base["charged"],
                                        derived=current["charged"], args=lesson["args"]))
                    parents.add(parent)
            if first and lesson and not any(covers_lesson(x, lesson, typed=typed) for x in teachers):
                existing = [x for x in teachers if x["parent"] == parent]
                if existing:
                    reopened.append(dict(epoch=epoch, key=key, parent=parent, current=lesson["issue"],
                                         previous=[item["issue"] for item in existing]))
                traces[lesson["issue"]] = packet["counts"]
                for prior in teachers:
                    if prior["used"] == lesson["used"]:
                        learned = induce(prior, lesson, ancestor=current_method)
                        if learned is not None:
                            if methods and refine:
                                candidate = upgrade(learned, prior, lesson, traces[prior["issue"]], packet["counts"])
                                if candidate:
                                    learned = candidate
                                elif "eliminate" in current_method["program"]:
                                    learned = None
                                    continue
                            methods.append(learned)
                            break
                teachers.append(lesson)
            result = dict(outcome=outcome, first=first, learned=learned)
            require(digest(result) == digest(receipt["result"]), "teacher or revision drift")
            proofs.append(digest([key, packet["seal"], ordinary["seal"], result]))
    return dict(rows=len(ids), teachers=len(teachers), parents=len({t["parent"] for t in teachers}),
                methods=methods, first_changes=changes, reopened=reopened, rebound=rebound,
                stages=dict(counters), coverage=coverage, projections=projections, thresholds=thresholds,
                source=sha256(source.read_bytes()).hexdigest(),
                proofs=digest(proofs))


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("issued", type=Path)
    parser.add_argument("--boundaries", action="store_true", help="recheck first strictly improved prefix per method and parent")
    prior = parser.add_mutually_exclusive_group()
    prior.add_argument("--legacy", action="store_true", help="replay the earlier repetition-only archive")
    prior.add_argument("--parent-only", action="store_true", help="replay one teaching slot per parent")
    prior.add_argument("--latest-only", action="store_true", help="stop on overlap of the latest method")
    prior.add_argument("--parent-rebind", action="store_true", help="single teaching slot and prior rechecks")
    args = parser.parse_args()
    start = perf_counter_ns()
    report = audit(args.source, args.issued, refine=not args.legacy,
                   typed=not (args.legacy or args.parent_only or args.parent_rebind),
                   reconsider=not (args.legacy or args.parent_only or args.latest_only), boundaries=args.boundaries)
    print(json.dumps(dict(**report, verification_ns=perf_counter_ns()-start), sort_keys=True))
