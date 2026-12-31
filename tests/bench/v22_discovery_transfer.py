"""Cold reconstruction of every teaching, transfer and withdrawal decision."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter_ns

from scripts.v22_finite_methods import induce, propose, seal, settle, usable
from scripts.v22_operational import digest, require


def audit(source, issued):
    teachers, methods = [], []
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

            packet = predict(methods[-1] if methods else None)
            previous = predict(methods[-2]) if len(methods) >= 2 else None
            deleted = predict(methods[-1], [methods[0]["seal"]]) if methods else None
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
            # Inspect answers only after freezing all competing programs.
            confirmation = r["origin"]
            outcome = settle(packet, r["actual"], confirmation)
            first = r["first"] and r["unseen"] and outcome["fresh"] and confirmation not in seen
            if confirmation:
                seen.add(confirmation)
            eligible = first and packet["usage"] and packet["usage"]["calls"]
            stage = len(methods)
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
                for sample in samples:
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
                if (lesson and lesson["shape"]["word"] == methods[-1]["program"]["word"]
                        and parent not in parents and confirmations.isdisjoint(lesson["roots"])):
                    confirmations.update(lesson["roots"])
                    changes.append(dict(key=key, stage=stage, baseline=base["charged"],
                                        derived=current["charged"], args=lesson["args"]))
                    parents.add(parent)
            if first and lesson and all(x["parent"] != parent for x in teachers):
                for prior in teachers:
                    if prior["used"] == lesson["used"]:
                        learned = induce(prior, lesson, ancestor=methods[-1] if methods else None)
                        if learned is not None:
                            methods.append(learned)
                            break
                teachers.append(lesson)
            result = dict(outcome=outcome, first=first, learned=learned)
            require(digest(result) == digest(receipt["result"]), "teacher or revision drift")
            proofs.append(digest([key, packet["seal"], ordinary["seal"], result]))
    return dict(rows=len(ids), teachers=len(teachers), methods=methods, first_changes=changes,
                stages=dict(counters), source=sha256(source.read_bytes()).hexdigest(),
                proofs=digest(proofs))


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("issued", type=Path)
    args = parser.parse_args()
    start = perf_counter_ns()
    report = audit(args.source, args.issued)
    print(json.dumps(dict(**report, verification_ns=perf_counter_ns()-start), sort_keys=True))
