"""Blind proposal stage. Only pre-action rows with their already settled earlier frames are visible."""

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import resource
import time

from tests.bench.v21_control_cap_inputs import records, writer
from tests.bench.v21_control_protocol import digest, require, save
from tests.bench.v21_cross_control_protocol import PUBLIC
from tests.bench.v21_target_control_query import questions
from tests.bench.v21_target_control_terms import Ledger


def sources():
    here = Path(__file__).resolve()
    return {p.name: digest(p) for p in (here, here.with_name("v21_target_control_query.py"),
                                      here.with_name("v21_target_control_terms.py"))}


def compile_queries(path, root):
    start = time.perf_counter_ns()
    require(digest(path) == PUBLIC, "different public history")
    root.mkdir(parents=True)
    output = root/"questions.jsonl.gz"
    counters, stages = defaultdict(Counter), Counter()
    ledger = Ledger()
    with writer(output) as write:
        for row in records(path):
            issue = questions(row, ledger)
            write(issue)
            stages.update(issues=1, isolated=int(issue["isolated"]), duplicates=int(issue["inside"]),
                          goals=len(issue["queries"]))
            for q in issue["queries"]:
                c = counters[q["kind"]]
                c.update(asked=1, covered=int(bool(q["local"])), nominal=len(q["extra"]))
                c.update(q["stats"])
                proposed = [p for p in q["extra"] if not p.get("rejected")]
                c.update(hypotheses=len(proposed), offered=int(bool(proposed)))
            if (stages["issues"] % 300) == 0:
                print(stages["issues"], len(issue["queries"]), output.stat().st_size, flush=True)
    require(digest(path) == PUBLIC, "changed public input")
    evidence = dict(source=sources(), history=PUBLIC, artifact=digest(output), totals=stages, queries=counters)
    save(root/"index.json", evidence)
    save(root/"cost.json", dict(elapsed_ns=time.perf_counter_ns()-start,
                                rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss))
    print(dict(counters), digest(root/"index.json"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("history", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    compile_queries(args.history, args.output)
