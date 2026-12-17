"""Check every formerly missing count projection against three original paid prefixes."""
from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path

from tests.bench.v19_readout_contrast import compare, digest, prefix, projections, rows


def reactivated(original, filtered, revised, step):
    def selected(public):
        chain = rows(public, step)
        indices = {q["before"]: i for i, q in enumerate(chain)}
        return projections(public, chain[-1], indices)
    reference = prefix(original, step)
    for p in (filtered, revised):
        relation = compare(prefix(p, step), reference)
        if relation["changed_commands"] or relation["changed_observations"]:
            raise ValueError("A prefix changed before the requested reading")
    before, reduced, now = map(selected, (original, filtered, revised))
    def forms(domain, key):
        values = Counter()
        roles, conditions = set(), set()
        for (reading, branch), count in domain[1].items():
            if reading != key:
                continue
            port, predicate, expr, definitions, relations, sources = json.loads(branch)
            del definitions, relations
            if not sources or any(not 0 <= e < step for e in sources):
                raise ValueError("A reactivated prediction used a future observation")
            values[expr["code"]] += count
            conditions.add(predicate)
            roles.update(name for name, _ in expr["guard"])
        return dict(codes=dict(values), rows=values.total(), roles=len(roles), predicates=len(conditions))
    results = []
    for key in sorted(before[0] - reduced[0]):
        view, status = key
        reading = json.loads(view)
        matches = forms(now, key)
        results.append(dict(identity=digest(reading), channel=reading["channel"], semantics=reading["semantics"],
                            predicted=reading["value"], input=reading["operand"]["count"], status=status,
                            original=forms(before, key), recovered=matches, present=key in now[0]))
    return dict(step=step, decisions=[r[2]["decision"] for r in (before, reduced, now)], missing=results,
                still_missing=sum(not k["present"] for k in results), added=len(now[0]-before[0]),
                formerly_present_now_missing=len(before[0]-now[0]), original=len(before[0]),
                filtered=len(reduced[0]), revised=len(now[0]))


if __name__ == "__main__":
    parser = ArgumentParser()
    for arg in ("original", "filtered", "revised", "output"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--step", type=int, required=True)
    a = parser.parse_args()
    if any(a.output.resolve().is_relative_to(d.resolve()) for d in (a.original, a.filtered, a.revised)):
        parser.error("Do not write inside evidence")
    report = reactivated(a.original, a.filtered, a.revised, a.step)
    a.output.write_text(json.dumps(report, indent=2)+"\n")
    print("Missing", len(report["missing"]), "outstanding", report["still_missing"])
