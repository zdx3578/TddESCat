"""Induce a pure comparison plan and check it against the fixed control reader.

Only the comparison truth domain is finite here. No frame, action label or control
permission belongs to the learner. Identity and evidence never pass through it.
"""
from collections import Counter
from itertools import combinations, product

GUARDS = ("proven", "disproven", "unknown_truth")
DOMAIN = tuple(product(GUARDS, (False, True)))
FEATURES = ("guard", "readable")


def proposition(inputs, semantics):
    guard, readable = inputs
    if guard not in GUARDS or type(readable) is not bool or semantics not in ("sufficient", "total"):
        raise ValueError("Not an ordinary comparison proposition")
    if not readable or guard == "unknown_truth":
        return None
    if guard == "proven":
        return True
    return False if semantics == "total" else None


def difference(left, right):
    """Missing value, abstention and a veto are different projections."""
    if left is not right:
        return "assertion"
    if right is None:
        return "unresolved_total"
    return None


def apply(plan, inputs):
    return all(inputs[FEATURES.index(key)] == value for key, value in plan)


def verify(plan):
    """Independent of examples, order, costs, the fitted program and its objective."""
    if (not plan or len(dict(plan)) != len(plan) or
            any(k not in FEATURES or (k == "readable" and type(v) is not bool)
                or (k == "guard" and v not in GUARDS) for k,v in plan)):
        raise ValueError("Malformed comparison plan")
    for guard, readable in DOMAIN:
        # Required by the original control consumer even if both values abstain.
        if apply(plan, (guard,readable)) != (guard == "proven" and readable):
            raise ValueError("Lost control veto or positive answer")
    return len(DOMAIN)


def refine(samples):
    """A witness against whole-output reuse contributes a separating constraint.

    Add each predicate only if an actual conflict requires it. The result may
    still be inadequate on an unseen input. Only the independent checker can
    admit it. Keep the failing witnesses in the original order.
    """
    positive, negative, order = set(), set(), []
    for x, result in samples:
        if x not in DOMAIN or type(x[1]) is not bool or type(result) is not bool:
            raise ValueError("Unknown learning observation")
        group = positive if result else negative
        if x not in group:
            order.append((x,result))
            group.add(x)
    if not positive or not negative or not positive.isdisjoint(negative):
        raise ValueError("No demonstrated distinction")
    columns = [(key, order_value) for i,key in enumerate(FEATURES)
               if len(col := {x[i] for x in positive}) == 1 for order_value in col]
    failed = []
    for size in range(len(columns)+1):
        for plan in combinations(columns, size):
            witness = next((x for x,ok in order if not ok and apply(plan,x)), None)
            if witness is None:
                return dict(conditions=plan, rejected=failed)
            failed.append(dict(conditions=plan, witness=witness))
    raise ValueError("No separating construction in the input language")


# A pair must be adjacent on the original port. Structural evidence is checked
# before invoking a generated reader. No reordering, matching by value, or
# implicit matching across a withdrawal is permitted.
BOUND = ("action","before_ref","context","port","channel","definition_version","semantic_digest",
         "operand","binding","phase","window","predicate","guard","value","expression",
         "source_slice","reads","definition_reads","relation_reads","numeric_scope")


class ComparisonReader:
    def __init__(self, program=None):
        self.program = program
        if program is not None:
            verify(program)
        self.pending = None
        self.counts = Counter()
        self.witnesses = {}

    def observe(self, q):
        lhs, self.pending = self.pending, None
        if q.get("joint_prediction") or q.get("open_owner") or q.get("output_reads") or q.get("relation_reads"):
            return
        if q["semantics"] == "sufficient":
            self.pending = q
            return
        if (lhs is None or q["semantics"] != "total" or q["query_ref"] == lhs["query_ref"]
                or any(lhs.get(k) != q.get(k) for k in BOUND)):
            return
        x = (q["guard"], q["value"] is not None)
        if x not in DOMAIN or q.get("joint_output") or lhs.get("joint_output"):
            return
        reason = difference(lhs["holds"], q["holds"])
        self.witnesses.setdefault(x, dict(share=reason is None, conflict=reason,
                                          sufficient=lhs["query_ref"], total=q["query_ref"]))
        self.counts["pairs"] += 1
        self.counts[reason or "same"] += 1
        # The original reader demands two separate comparisons for every
        # pairing. The new reader uses only facts known before comparison.
        left = proposition(x, "sufficient")
        share = self.program is not None and apply(self.program, x)
        right = left if share else proposition(x, "total")
        self.counts["evaluations"] += 1 if share else 2
        if lhs["holds"] is not left or q["holds"] is not right or share and reason is not None:
            self.program = None
            raise ValueError("Changed comparison or unresolved control witness")

    def report(self):
        return dict(work=dict(self.counts), examples=[dict(guard=g,readable=r,**row)
                    for (g,r),row in self.witnesses.items()])


def load_rules(training):
    """Provenance is not authorization. Re-derive and check the finite program."""
    import json
    import re

    seen = {}
    events = training["events"]
    if not events or len(set(events)) != len(events):
        raise ValueError("No distinct source events")
    for row in training["witnesses"]:
        key = row["guard"], row["readable"]
        if (key in seen or row["event"] not in events or row["total"] == row["sufficient"]
                or not all(re.fullmatch(r"[0-9a-f]{64}",row[k]) for k in ("seal","total","sufficient"))
                or row["conflict"] != difference(proposition(key,"sufficient"), proposition(key,"total"))
                or row["share"] is not (row["conflict"] is None)):
            raise ValueError("Changed training witness")
        seen[key] = row["share"]
    candidate = refine(seen.items())
    if (json.loads(json.dumps(candidate)) != training["candidate"]
            or verify(candidate["conditions"]) != training["checked"]):
        raise ValueError("Unreproducible comparison program")
    return candidate["conditions"]


def current_comparison():
    from pathlib import Path
    import json
    return ComparisonReader(load_rules(json.loads(Path(__file__).with_name("comparison_rule.json").read_bytes())))
