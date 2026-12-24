"""Identify genuine, whole truth consumers among previously paid guard comparisons.

Only an actual call is a consumer. Subterms and the other answer that could
have been computed from the same observation never supply a second call.
"""

from collections import Counter

from scripts.v20_target_audit import require
from tests.bench.v14_numeric_process import unpack_term
from tests.bench.v21_join_replay import digest


def condition(node, ops):
    """Invert the closed relation_condition! form, including its input domain.

    Return None for count totals, other grouping keys, additional restrictions,
    membership views, or an unrecognized join. Do not infer intent from a name.
    """
    def match(term, kind, layout, width):
        if term is None or term["kind"] == "Param":
            return None
        d = ops[term["operator"]]["descriptor"]
        if (d["kind"] == kind and len(term["args"]) == width
                and (layout is None or digest(d["layout"]) == digest(layout))):
            return term["args"]
        return None

    def project(t):
        inputs = match(t, "Project", {"columns": [0]}, 1)
        return inputs[0] if inputs else None

    def atom(t, name):
        return match(t, "Atom", {"name": name, "phase": "before"}, 1) == [dict(kind="Param", index=0)]

    body = project(node)
    equality = match(body, "SelectEqual", dict(left=1, value=1), 1)
    if equality:
        group = match(equality[0], "CountDistinct", dict(groups=[0], distinct=[1]), 2)
        if group is None:
            return None
        body, domain = group
    join = match(body, "Join", dict(shared=[[1, 0]], distinct=[], output=[0, 1, 3]), 2)
    if join is None:
        return None
    selected = match(join[1], "SelectEqual", None, 1)
    if not selected:
        return None
    layout = ops[join[1]["operator"]]["descriptor"]["layout"]
    pigment = layout.get("value")
    if type(pigment) is not int or pigment not in range(16) or (
            digest(layout) != digest(dict(left=1, value=pigment))):
        return None
    for d in (4, 8):
        if atom(join[0], f"adjacent-{d}") and atom(selected[0], f"color-{d}"):
            if equality and not atom(project(domain), f"color-{d}"):
                return None
            return d, pigment, ("one" if equality else "exists")
    return None


class PaidConditions:
    """One observation per receipt, one paired question per exact source binding."""

    def __init__(self):
        self.terms = {}
        self.sources = {}
        self.counts = Counter()
        self.total = 0

    def bind(self, texts, ops, definitions, parse):
        self.terms = {text: condition(parse(unpack_term(text, definitions)), ops) for text in texts}

    def observe(self, src, subject, tables, verdict, issued):
        self.total += 1
        form = self.terms[src["term"]]
        if form is None:
            return
        d, pigment, mode = form
        require(set(tables) == {f"adjacent-{d}", f"color-{d}"} and src["target"] == subject,
                "Truth consumer changed target or input")
        key = (tuple(src["scope"]), d, subject, pigment)
        if key not in self.sources:
            colors = tables[f"color-{d}"]
            others = {t for s, t in tables[f"adjacent-{d}"] if s == subject and (t, pigment) in colors}
            self.sources[key] = (len(others), {})
        k, readers = self.sources[key]
        truth = (k > 0 if mode == "exists" else k == 1)
        require(verdict == ("proven" if truth else "disproven"), "Different truth under public row count")
        readers.setdefault(mode, dict(command=issued, caller=src["caller"], ordinal=self.total))
        self.counts[mode] += 1

    def summary(self):
        paired, multiple = [], []
        for (scope, d, subject, pigment), (k, readers) in self.sources.items():
            row = dict(scope=scope, d=d, target=subject, pigment=pigment, distinct=k, readers=readers)
            if len(readers) == 2:
                paired.append(dict(row, different=k >= 2))
            if "one" in readers and k >= 2:
                multiple.append(row)
        return dict(covered=sum(self.counts.values()), other=self.total-sum(self.counts.values()),
                    uses=dict(self.counts), bindings=len(self.sources),
                    disagreement=sum(q["different"] for q in paired), paired=paired,
                    one_rejected_multiple=len(multiple), first_multiple=multiple[0] if multiple else None)
