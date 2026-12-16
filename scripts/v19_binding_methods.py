"""Independently derive typed binding repairs from the original ordered receipts."""
from copy import deepcopy
from itertools import combinations

from tests.bench.v14_computation_process import action_key, canonical
from tests.bench.v14_program_process import public_context


TYPES = {"context": "public_context", "point": "command_parameters"}


def minimal_keys(changes):
    if not changes:
        return dict(status="no_conflict", solutions=[])
    if not all(changes):
        return dict(status="unobservable", solutions=[])
    for size in range(1, len(TYPES)+1):
        answers = []
        for keys in combinations(TYPES, size):
            if all(set(keys) & diff for diff in changes):
                deletion = [dict(field=k, row=next(i for i, d in enumerate(changes, 1) if set(keys) & d == {k}))
                            for k in keys]
                answers.append(dict(fields=list(keys), deletion=deletion))
        if answers:
            return dict(status="separated" if len(answers) == 1 else "needs_distinction", solutions=answers)
    raise ValueError("Binding repair has no type-correct key")


def four_answers(column, fact, contrast):
    probes = [fact, contrast]
    plain = [p["id"] == fact["id"] for p in probes]
    ordered = [p["id"] == fact["id"] for p in reversed(probes)][::-1]
    shared = {p["id"]: p["id"] == fact["id"] for p in probes}
    generated = [p["id"] == fact["id"] and p[column] == fact[column] for p in probes]
    expected = [p == fact for p in probes]
    return dict(cold=dict(answers=plain, work=2), order=dict(answers=ordered, work=2),
                reuse=dict(answers=[shared[p["id"]] for p in probes], work=len(shared)),
                generated=dict(answers=generated, work=2+sum(plain)), expected=expected,
                new_solution=generated == expected and plain != expected,
                lost=any(a == b != c for a, b, c in zip(plain, expected, generated)))


class BindingReplay:
    def __init__(self, version=2):
        self.version = version
        self.epochs = {}
        self.pending = None
        self.paid = []
        self.indexed = 0
        self.audit = []

    def revoke(self, epoch, reason):
        row = dict(column=epoch["column"], definition=epoch["definition"], sources=epoch["sources"], reason=reason)
        ref = canonical(row)
        self.epochs[epoch["column"]] = self.empty(epoch["column"], ref)
        self.indexed = 0
        return dict(row, id=ref)

    @staticmethod
    def empty(column, parent=None):
        return dict(column=column, parent=parent, sources=[], reads=[], groups=[], program=None,
                    status="induction", definition=None)

    def study(self, task, groups, invalid):
        fact, probes, refs = task["fact"], task["probes"], task["refs"]
        staged = [k for i, k in enumerate(TYPES, 1)
                  if i < len(probes) and len(self.epochs.get(k, self.empty(k))["sources"]) >= 2]
        negatives = [p for p in probes if p["id"] == fact["id"] and p != fact]
        repair = minimal_keys([{k for k in TYPES if p[k] != fact[k]} for p in negatives])
        missing = [r for r in refs if groups.get(r) is None]
        ancestors = sorted({groups[r] for r in refs if r not in missing})
        basis = dict(event=task["event"], refs=refs, ancestors=ancestors, missing=missing, repair=repair)
        if not task["usable"] or not invalid.isdisjoint(refs):
            return dict(basis, status="out_of_scope")
        if missing or not staged and repair["status"] != "separated":
            return dict(basis, status="missing_origin" if missing else repair["status"])
        steps = []
        fields = repair["solutions"][0]["fields"] if repair["status"] == "separated" else []
        for c in dict.fromkeys([*staged, *fields]):
            e = self.epochs.setdefault(c, self.empty(c))
            if set(e["groups"]) & set(ancestors) or set(e["reads"]) & set(refs):
                steps.append(dict(column=c, status="shared_ancestor"))
                continue
            n = len(e["sources"])
            phase = ("induction", "induction", "selection", "holdout", "ordinary")[n]
            if n < 2:
                witness = next(d for d in repair["solutions"][0]["deletion"] if d["field"] == c)
                probe = negatives[witness["row"]-1]
            else:
                probe = probes[1+list(TYPES).index(c)]
            result = four_answers(c, fact, probe)
            if result["generated"]["answers"] != result["expected"] or result["lost"]:
                reason = dict(event=task["event"], phase=phase)
                steps.append(dict(column=c, phase=phase, status="withdrawn", result=result,
                                  withdrawal=self.revoke(e, reason)))
                continue
            if n == 3 and not result["new_solution"]:
                e["groups"] = sorted(set(e["groups"]) | set(ancestors))
                e["reads"] = list(dict.fromkeys(e["reads"] + refs))
                steps.append(dict(column=c, phase=phase, result=result, status="retained_only", definition=e["definition"]))
                continue
            if n < 4:
                e["sources"].append(task["event"])
                e["groups"] = sorted(set(e["groups"]) | set(ancestors))
                e["reads"] = list(dict.fromkeys(e["reads"] + refs))
                e["status"] = ("induction", "generated", "selected", "certified")[n]
                if n == 1:
                    e["program"] = [dict(op="join_equal", left=c, right=c, input=TYPES[c], restore="witness")]
                    e["definition"] = canonical({k: e[k] for k in ("program", "sources", "parent")})
                if n == 3:
                    self.indexed = 0
            steps.append(dict(column=c, phase=phase, result=result, status=e["status"], definition=e["definition"]))
        return dict(basis, status="compared", steps=steps)

    def expected(self, coverage, groups, context, scope, invalid=frozenset()):
        withdrawals = []
        for k in TYPES:
            if k in self.epochs:
                dead = [r for r in self.epochs[k]["reads"] if r in invalid]
                if dead:
                    withdrawals.append(self.revoke(self.epochs[k], dict(causes=dead)))
        trials = [] if self.pending is None else [self.study(self.pending, groups, invalid)]
        epochs = [deepcopy(self.epochs[k]) for k in TYPES if k in self.epochs]
        active = {r["column"] for r in epochs if r["status"] == "certified"}
        ready, point = "context" in active, "point" in active
        work, matches = 0, {}
        def eligible(key):
            return ready if key[1:] == [-1, -1] else point and (ready or self.version >= 2)
        active = ready or self.version >= 2 and point
        if active:
            work = sum(eligible(key) for key in self.paid[self.indexed:])
            self.indexed = len(self.paid)
            history = coverage.suffix(coverage.previous, scope)[0]
            for event in coverage.contexts[context]:
                parent, key, _ = coverage.rows[event]
                if eligible(key):
                    work += 1
                    if coverage.suffix(parent, scope)[0] == history:
                        matches.setdefault(tuple(key), []).append(event)
        return dict(version=self.version, trials=trials, withdrawals=withdrawals, epochs=epochs, work=work,
                    scope=ready, parameters=point, consumer="frontier_coverage" if active else None,
                    matches=[dict(key=list(k), events=v) for k, v in sorted(matches.items())])

    def verify(self, coverage, groups, scope, decision, prior, event, response):
        current = public_context(prior)
        expected = self.expected(coverage, groups, current, scope)
        if decision.get("binding_method") != expected:
            raise ValueError("Binding method changed its ancestor partition, held-out answer or coverage")
        tried = decision["context_coverage"]["previous"]
        if expected["consumer"]:
            uses = [dict(key=m["key"], event=m["events"][0]) for m in expected["matches"]]
            if uses != [p for p in tried if (expected["scope"] if p["key"][1:] == [-1, -1] else expected["parameters"])]:
                raise ValueError("The ordinary reader lost the certified binding results")
        self.audit.append(dict(event=event["event_id"], **expected))
        key = action_key(event["action"])
        fact = dict(id=key[0], point=key[1:], context=current)
        probes = [fact, dict(fact, context=public_context(response))]
        refs = [event["before_ref"], event["event_id"]]
        if coverage.previous is not None:
            old = self.pending
            if (old is None or old["event"] != coverage.previous):
                raise ValueError("A binding repair lost its actual predecessor")
            previous = old["fact"]
            if previous["context"] == current and previous["id"] == key[0] and previous["point"] != key[1:]:
                probes.append(previous)
                refs.append(old["refs"][0])
        usable = (response["levels_completed"] <= prior["levels_completed"] and
                  response["state"] == "NOT_FINISHED" and key[0] != 7)
        self.pending = dict(fact=fact, refs=refs, event=event["event_id"], probes=probes, usable=usable)
        self.paid.append(key)
