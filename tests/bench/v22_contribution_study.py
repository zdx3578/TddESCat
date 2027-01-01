"""Re-open signed public archives and compare policies on one prefix.

All clocks are outside the learning state. Rows count prefix opportunities;
timing is descriptive and includes Python execution and native checks.
"""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
from resource import getrusage, RUSAGE_SELF
from time import perf_counter_ns

from scripts.v22_meta_kernel import Kernel, transition
from scripts.v22_meta_native import native
from scripts.v22_meta_session import freeze
from scripts.v22_meta_sources import SourceLearning
from tests.bench.v21_unseen_protocol import RESET, canonical, require
from tests.bench.v22_failure_teaching import games, records


def run(index, root, gate):
    catalog = json.loads(index.read_bytes())
    seen, images, effects = set(), set(), set()
    traffic, work, timing = Counter(), Counter(), Counter()
    totals, samples = defaultdict(Counter), {}
    issues, payments = sha256(), sha256()
    active = source = baseline = None

    def measure(task, fn, *args, **kwargs):
        start = perf_counter_ns()
        value = fn(*args, **kwargs)
        timing[task] += perf_counter_ns()-start
        return value

    def charge():
        if active:
            work.update(source.meter)
            work["generation_rows"] += active.meter["checked_rows"]
            work["alternative_rows"] += active.meter["alternative_rows"]

    for batch, game, name, stream in records(catalog, root, games(catalog)):
        for issue in stream:
            cmd = issue.command
            opening = cmd == RESET
            if not opening:
                require(active and source and baseline, "missing reset")
                traffic["issued"] += 1
                jobs = (("reference", baseline), ("contribution", active))
                if traffic["issued"] % 2:
                    jobs = jobs[::-1]
                tickets = {key: measure(key+"/ask", k.ask, cmd) for key, k in jobs}
                ticket = tickets["contribution"]
                require(tickets["reference"].before == ticket.before, "prefix drift")
                proposal = measure("sources/ask", source.issue, ticket)
                seal = (batch, name, issue.step, freeze(tickets["reference"]), freeze(ticket), proposal.seal())
                issues.update(canonical(seal))
                question = ticket.before, cmd
                fresh = question not in seen
                seen.add(question)
            reply = next(stream)
            endpoint = reply.image
            image_id = sha256(endpoint).digest()
            if not opening:
                target = endpoint if reply.aligned else None
                size = reply.width * reply.height
                windows = tuple(reply.pixels[i:i+size] for i in range(0, len(reply.pixels), size))
                results = {key: measure(key+"/pay", k.pay, tickets[key], target, windows=windows)
                           for key, k in jobs}
                outcome = results["contribution"]
                receipt = measure("sources/pay", source.settle, proposal, target, outcome.get("novel", False))
                payments.update(canonical((results, receipt)))
            if not reply.aligned:
                charge()
                baseline = Kernel((reply.height, reply.width), endpoint, gate.factor)
                active = Kernel((reply.height, reply.width), endpoint, gate.factor, paired=True)
                source = SourceLearning(active.grid, gate.factor)
                images.add(image_id)
                traffic["segments"] += 1
                continue
            traffic["aligned"] += 1
            delta = transition(ticket.before, endpoint, active.grid)
            effect = sha256(canonical((active.grid.shape, delta))).digest()
            if fresh:
                traffic["fresh"] += 1
                first = tickets["reference"].answer == endpoint
                middle = ticket.answer == endpoint
                final = proposal.answer == endpoint
                row = Counter(count=1, reference=int(first), paired=int(middle), combined=int(final),
                              gained=int(final and not first), lost=int(first and not final),
                              withheld=int(proposal.rule is not None and proposal.candidate is None),
                              proposed=int(proposal.candidate is not None),
                              proposed_right=int(proposal.candidate == endpoint),
                              used=int(proposal.use), used_right=int(final and proposal.use),
                              gained_source=int(final and not middle), lost_source=int(middle and not final),
                              refuted=int("refuted" in receipt), validated=int("validated" in receipt),
                              generated=int("generated" in receipt), hold=int(not delta))
                peer = next((r for r in outcome.get("contributions", ()) if r["charged"]), None)
                if peer:
                    row.update(direct=1, direct_gained=int(peer["net"] > 0),
                               direct_lost=int(peer["net"] < 0), direct_same=int(peer["same"]))
                novelty = ("new_image" if image_id not in images else "known_image") + "/" + (
                    "new_effect" if effect not in effects else "known_effect")
                for key in ("all", "game/"+game, "batch/"+batch, "command/"+str(cmd[0]), novelty):
                    totals[key].update(row)
                for kind in ("direct_gained", "direct_lost", "gained_source", "lost_source", "validated"):
                    if row[kind] and kind not in samples:
                        samples[kind] = dict(file=name, batch=batch, step=issue.step, issue=seal[-1],
                                             source=peer, outcome=image_id.hex())
            effects.add(effect)
            images.add(image_id)
        charge()
        active = source = baseline = None
    total = totals["all"]
    require(total["reference"] + total["gained"] - total["lost"] == total["combined"] ==
            total["paired"] + total["gained_source"] - total["lost_source"], "unbalanced credit")
    return dict(traffic=traffic, totals=totals, examples=samples, work=work, native=gate.report(),
                timing_ns=timing, peak_kib=getrusage(RUSAGE_SELF).ru_maxrss,
                issues=issues.hexdigest(), payments=payments.hexdigest(),
                index=sha256(index.read_bytes()).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("index", type=Path)
    parser.add_argument("root", type=Path)
    parser.add_argument("gap", type=Path)
    args = parser.parse_args()
    with native(args.gap.resolve()) as verifier:
        result = run(args.index, args.root, verifier)
    print(json.dumps(result, sort_keys=True))
