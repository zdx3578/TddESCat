"""Withdraw the teacher computation and regenerate each student on identical inputs."""
import argparse
from collections import Counter
from hashlib import sha256
from itertools import combinations, islice
import gzip
import json
from pathlib import Path
from time import perf_counter_ns

from scripts.v22_failure_algebra import require
from scripts.v22_meta_kernel import Kernel
from scripts.v22_meta_native import native
from scripts.v22_meta_projection import AddressProofs
from scripts.v22_meta_sources import SourceLearning
from tests.bench.v21_unseen_protocol import RESET, canonical
from tests.bench.v22_failure_teaching import ORDER, games, records
from tests.bench.v22_method_transfer import Frozen, TRAIN, token


class Eligibility:
    """Only exclusions use archive identity. The actual planner sees field indices."""
    def __init__(self, bank, game, shape, start):
        self.bank = bank
        self.available = set()
        self.pairs = []
        candidates = []
        for teacher in bank.teachers.values():
            source, extent, exposure = bank.parents[teacher.episode]
            if game != source and shape == extent and start not in exposure:
                self.available.add(teacher.episode)
                candidates.append(teacher)
        for left, right in combinations(candidates, 2):
            game0, _, a = bank.parents[left.episode]
            game1, _, b = bank.parents[right.episode]
            if left.key != right.key and game0 != game1 and a.isdisjoint(b):
                self.pairs.append((left, right))
        # Prefer richer, actually observed sets of address fields. Missing
        # fields are never filled using the student's eventual outcome.
        def fields(pair):
            return {i for p in pair for cols in p.fields for i in cols if i < len(shape)}

        self.pairs.sort(key=lambda pair: -len(fields(pair)))

    def open(self, current):
        self.available = {i for i in self.available if current not in self.bank.parents[i][2]}
        return next((pair for pair in self.pairs if all(t.episode in self.available for t in pair)), ())


def logical(payment):
    return {k: v for k, v in payment.items() if k not in ("proofs", "projection")}


def cost(reader):
    return Counter(checked=reader.meter["checked_rows"] + reader.planner.meter["checked_rows"],
                   planner_checks=reader.planner.meter["checked_rows"],
                   reductions=reader.planner.meter["calls"], sources=reader.meter["generated"],
                   cover_reads=reader.planner.meter["read_tests"],
                   addresses=reader.planner.meter["address_tests"],
                   intersections=reader.planner.meter["intersections"],
                   admitted=reader.planner.meter["accepted"], rejected=reader.planner.meter["noninjective"],
                   borrowed=reader.planner.meter["transfers"], proof_reuse=reader.planner.meter["proof_reuse"])


def test(bank, definitions, catalog, root, gate, *, share=False):
    seen = set(bank.exposure)
    proofs = AddressProofs(gate.factor) if share else None
    results, work = Counter(), [Counter(), Counter()]
    times, trace, examples = [0, 0], sha256(), {}
    novel_definitions = set()
    for batch, game, name, stream in islice(records(catalog, root, games(catalog)), len(TRAIN)*25, None):
        require(batch not in TRAIN, "crossed training order")
        results["archives"] += 1
        readers, kernel, linked, eligible = [], None, {}, None
        for issue in stream:
            cmd = issue.command
            if cmd != RESET:
                require(kernel is not None and eligible is not None, "student before reset")
                results["issued"] += 1
                ticket = kernel.ask(cmd)
                if cmd[0] != 7:
                    key = token(cmd, ticket.before)
                    fresh = key not in seen
                    seen.add(key)
                    parents = eligible.open(key)
                    readers[1].planner.suggest(parents)
                    predictions = [r.issue(ticket) for r in readers]
                    require(predictions[0] == predictions[1] and
                            readers[0].revisions.pending == readers[1].revisions.pending, "prediction drift")
                    trace.update(canonical([batch, name, issue.step, key, predictions[0].seal(),
                                            readers[0].revisions.pending.seal()]))
            receipt = next(stream)
            if cmd != RESET:
                size = receipt.height * receipt.width
                frames = tuple(receipt.pixels[i:i+size] for i in range(0, len(receipt.pixels), size))
                after = receipt.image if receipt.aligned else None
                paid = kernel.pay(ticket, after, windows=frames if receipt.aligned else ())
                if cmd[0] != 7:
                    payments = [None, None]
                    # Alternate which implementation sees an unwarmed native cache.
                    for i in ((0, 1) if results["issued"] % 2 else (1, 0)):
                        mark = perf_counter_ns()
                        payments[i] = readers[i].settle(predictions[i], after, paid.get("novel", False),
                                                        windows=frames if receipt.aligned else (),
                                                        problem=kernel.problem)
                        times[i] += perf_counter_ns()-mark
                    require(logical(payments[0]) == logical(payments[1]), "student rule or evidence drift")
                    if after is not None:
                        results["aligned"] += 1
                        results["fresh"] += int(fresh)
                        payment = payments[1]
                        plan = payment.get("projection", {}).get("plan") or {}
                        formed = payment.get("generated")
                        if formed and "teachers" in plan:
                            parents = plan["teachers"]
                            require(all(p[0] in eligible.available for p in parents), "shared training root")
                            results["fits"] += 1
                            if formed not in definitions:
                                novel_definitions.add(formed)
                                results["new_definition_fits"] += 1
                            linked[cmd, formed, ticket.event] = parents
                        predicted = predictions[1]
                        for origin, _ in predicted.dependencies:
                            roots = linked.get((cmd, predicted.rule, origin))
                            if not roots or not all(t[0] in eligible.available for t in roots):
                                continue
                            if not fresh or origin >= ticket.event:
                                continue
                            if predicted.use and origin >= predicted.validation:
                                continue
                            if payment.get("validated") == predicted.rule:
                                results["later_confirmed"] += 1
                            if predicted.use:
                                require(predicted.validation < ticket.event, "premature use")
                                results["later_used"] += 1
                                results["correct"] += int(payment["correct"])
                                results["net"] += payment["net"]
                            if predicted.use or payment.get("validated") == predicted.rule:
                                label = "used" if predicted.use else "confirmed"
                                examples.setdefault(label, dict(batch=batch, archive=name, command=cmd,
                                                               parents=roots, rule=predicted.rule,
                                                               trained=origin, issued=ticket.event,
                                                               verified=predicted.validation))
                            break
            if not receipt.aligned:
                for i, reader in enumerate(readers):
                    work[i].update(cost(reader))
                extent = receipt.height, receipt.width
                kernel = Kernel(extent, receipt.image, gate.factor, paired=True)
                readers = [SourceLearning(kernel.grid, gate.factor, refine=True, compile_reads=True,
                                          address_proofs=p) for p in (None, proofs)]
                eligible = Eligibility(bank, game, extent, token(RESET, receipt.image))
                linked = {}
        for i, reader in enumerate(readers):
            work[i].update(cost(reader))
    require(results["archives"] == 25*(len(ORDER)-len(TRAIN)), "incomplete student cohort")
    results["unseen_definitions"] = len(novel_definitions)
    return dict(counts=results, local=work[0], transfer=work[1], settle_ns=times,
                examples=examples, digest=trace.hexdigest())


def verify_reference(report, reference):
    # Coordinates and teacher identities are tuples before serialization,
    # arrays in the sealed archive. Compare on the wire, including each root.
    for k in ("digest", "counts", "examples", "bundle"):
        require(canonical(report[k]) == canonical(reference[k]), "different student " + k)
    for k in ("verifier", "versions"):
        require(report["native"][k] == reference["native"][k], "different native " + k)
    for arm in ("local", "transfer"):
        old, new = reference[arm], report[arm]
        for k in set(old) | set(new):
            if arm == "transfer" and k in ("planner_checks", "checked", "proof_reuse"):
                continue
            require(new.get(k, 0) == old.get(k, 0), "wrong " + arm + " work: " + k)
    old, new = reference["transfer"], report["transfer"]
    require(new["planner_checks"] - old["planner_checks"] == new["checked"] - old["checked"],
            "unbalanced projection proof work")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("index", type=Path)
    parser.add_argument("root", type=Path)
    parser.add_argument("gap", type=Path)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("--share", action="store_true")
    parser.add_argument("--reference", type=Path)
    args = parser.parse_args()
    with gzip.open(args.bundle) as source:
        obj = json.load(source)
    bank = Frozen(obj, sha256(args.index.read_bytes()).hexdigest())
    definitions = set(obj["definitions"])
    del obj
    with native(args.gap) as gate:
        report = test(bank, definitions, json.loads(args.index.read_bytes()), args.root, gate, share=args.share)
        report.update(native=gate.report(), bundle=sha256(args.bundle.read_bytes()).hexdigest())
    if args.reference:
        reference = json.loads(args.reference.read_bytes())
        verify_reference(report, reference)
        report["reference"] = sha256(args.reference.read_bytes()).hexdigest()
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
