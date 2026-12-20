"""Replay edits using uncompressed rows. A source id is verified by the caller."""
from itertools import product

from scripts.v19_method_order import checked_generator, generator_body, replay_order
from tests.bench.v14_computation_process import canonical, digest


def interface():
    return dict(before=[1, 2], interface=[1], after=[1], restore=[1, 2], check=[1, 2], distinct=True)


def truth_losses(reader):
    def read(values):
        return {"all": all, "any": any, "count": sum, "weighted": tuple}[reader["kind"]](values)

    return [i for i, (k, d) in enumerate(product((False, True), repeat=2), 1) if read((k, d)) != read((k,))]


def replay_trials(roots, max_pairs=2048):
    seen, trials, work = set(), [], 0
    for root in roots:
        reader = root["reader"]
        changed = truth_losses(reader)
        for i, k in enumerate(root["rows"], 1):
            for j, d in enumerate(root["rows"], 1):
                if i == j:
                    continue
                if work >= max_pairs:
                    return dict(status="work_limit", trials=trials, work=work)
                work += 1
                domain = sorted(set(k) | set(d))
                if len(domain) > 10:
                    continue
                witnesses = {}
                for mask in range(1 << len(domain)):
                    chosen = [v for ix, v in enumerate(domain) if mask & (1 << ix)]
                    a, b = (len(set(row).intersection(chosen)) >= reader["threshold"] for row in (k, d))
                    witnesses.setdefault(1 + 2*int(a) + int(b), chosen)
                feasible = [p in witnesses for p in range(1, 5)]
                key = root["id"], digest(reader), tuple(feasible)
                if key in seen:
                    continue
                seen.add(key)
                first = next((c for q, c in witnesses.items() if q in changed), None)
                trials.append(dict(id=root["id"], reader=reader, keep=i, drop=j, feasible=feasible,
                                   accepted=first is None, counterexample=first))
    return dict(status="observed", trials=trials, work=work)


def checked_deletion(samples, method):
    roots = sorted(set.intersection(*({s["id"] for s in samples if s["accepted"] is status}
                                     for status in (True, False))))
    reader = samples[0]["reader"]
    required = truth_losses(reader)
    body = dict(version=1, interface=interface(), condition=required)
    if (len(roots) < 2 or method["status"] != "generated" or method["roots"] != roots
            or canonical(method["body"]) != canonical(body) or method["definition"] != digest(body)
            or any(s["keep"] == s["drop"] or truth_losses(s["reader"]) != required
                   or s["accepted"] != (not any(s["feasible"][i-1] for i in required)) for s in samples)):
        raise ValueError("Unbound deletion, unsupported roots, or wrong implication")
    if any(not any(not s["accepted"] and [i for i in required if s["feasible"][i-1]] == [col]
                   for s in samples) for col in required):
        raise ValueError("Missing counterexample to a weaker edit")
    return dict(version=1, reader=reader, condition=required, method=digest(body))


def checked_controls(problem, controls, rule, knowledge, budget=10000):
    if controls["status"] != "equivalent":
        raise ValueError("Inconclusive arms cannot certify equivalence")
    base = dict(version=1, programs=[dict(op=o, outer="all", inner="any") for o in ("equal", "different")],
                sources=[])
    choices = [(False, False), (True, False), (False, True), (True, True), (False, False)]
    from scripts.v14_public_diagnosis_audit import preservation_problem
    _, expected = preservation_problem(problem["needs"], problem["strategies"])
    for (updated, edited), arm in zip(choices, [*controls["arms"], controls["removed"]], strict=True):
        method = knowledge if updated else base
        g = dict(generator_body("learned"), rule=rule) if edited else generator_body()
        checked_generator(problem, dict(arm, primary="default_order" if updated else "base_search"), g, budget)
        paths = replay_order(problem, {}, cold=not updated, body=g, version=5, budget=budget)[1]
        if (arm["updated"] is not updated or arm["has_edit"] is not edited
                or arm["definition"] != digest(method) or arm["status"] != "verified"
                or type(arm["elapsed_ns"]) is not int or arm["elapsed_ns"] < 0
                or canonical(arm["solution"]) != canonical(dict(program=paths[-1]["program"], cover=expected))):
            raise ValueError("A comparison arm changed its parent or outcome")
