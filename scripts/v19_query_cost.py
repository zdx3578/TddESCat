"""Profile frozen declarations, their actual receipts and bounded scalar work.

Run with python -m scripts.v19_query_cost --public ... --output ...
Counts of projections are neither cache hits nor independent interventions.
"""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path

from scripts.v14_public_prefix import effect_declaration_rows, live_cognitive_progress, read_public_file
from scripts.v18_scalar_work import check_scalar_stream, natural
from tests.bench.v14_computation_process import canonical


def wire(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


class GroupEvidence:
    """Retain conflicting and unread answers for each scoped claim and receipt group."""
    fields = ("definition", "definition_version", "semantic_digest", "qualification", "port", "channel",
              "action", "operand", "binding", "context", "predicate", "semantics", "phase", "window")
    bits = {"supported": 1, "refuted": 2, "unknown": 4, "inapplicable": 8}

    def __init__(self):
        self.receipts = {}
        self.answers = defaultdict(dict)
        self.sources = Counter()

    def register(self, event, group):
        if event in self.receipts or (group is not None and (not isinstance(group, str) or not group)):
            raise ValueError("Malformed confirmation group or repeated receipt")
        self.receipts[event] = group

    def observe(self, event, q, verdict):
        group = self.receipts[event]
        if group is None:
            self.sources["ungrouped"] += 1
            return
        key = hashlib.sha256(wire([q[k] for k in self.fields]).encode()).digest()
        groups = self.answers[key]
        groups[group] = groups.get(group, 0) | self.bits[verdict]
        reads = {self.receipts.get(ref) for ref in q["reads"]}
        if group in reads:
            self.sources["overlap"] += 1
        elif not reads or None in reads:
            self.sources["unresolved"] += 1
        else:
            self.sources["disjoint_recorded_reads"] += 1

    def report(self):
        patterns = Counter()
        frequencies = Counter()
        conflicting = 0
        for groups in self.answers.values():
            frequencies[str(len(groups))] += 1
            combined = 0
            for answer in groups.values():
                patterns[answer] += 1
                combined |= answer
            conflicting += (combined & 3) == 3
        labels = {"+".join(k for k, bit in self.bits.items() if mask & bit): n for mask, n in patterns.items()}
        return dict(claim_fields=list(self.fields), claims=len(self.answers), groups_per_claim=dict(frequencies),
                    claim_groups=sum(patterns.values()), verdict_sets=labels, claims_with_both_answers=conflicting,
                    query_read_overlap=dict(self.sources))


def query_counts(declarations, check, before, action, event, *, evidence=None):
    coverage = check["coverage"]
    if (check["event_ref"] != event or coverage["before"] != before or coverage["action"] != action):
        raise ValueError("Query costs belong to a different intervention")
    if evidence is not None:
        evidence.register(event, coverage["confirmation_group"])
    fields = ("definition", "definition_version", "predicate", "qualification", "semantic_digest",
              "context", "channel", "expression", "binding", "source_slice", "operand", "reads")
    distinct = {key: set() for key in fields}
    sources, refs, groups, commitments = set(), set(), set(), set()
    statuses, families, breakdown = Counter(), Counter(), defaultdict(Counter)
    # The two arrays are emitted from the same ordered frozen declarations.
    for q, outcome, unit in zip(declarations, check["effect_query_checks"], coverage["queries"], strict=True):
        ref = q["query_ref"]
        binding = dict(action=action, before_ref=before, binding=q["operand"], context=q["context"],
                       definition_version=q["definition_version"], phase=q["phase"], window=q["window"],
                       obligation=dict(definition=q["definition"], port=q["port"]))
        common = ("query_ref", "definition", "definition_version", "channel", "context")
        if (ref in refs or q["action"] != action or q["before_ref"] != before or ref != canonical(binding)
                or any(unit[k] != q[k] or outcome[k] != q[k] for k in common)
                or any(outcome[k] != q[k] for k in ("semantic_digest", "qualification", "phase", "window"))
                or outcome["event"] != event or outcome["status"] != unit["verdict"]
                or unit["role"] != q["operand"] or unit["guard"] != q["predicate"]
                or unit["semantics"] != q["semantics"] or unit["expected"] != q["value"]
                or unit["asserted"] is not q["holds"] or unit["pre_action_references"] != q["reads"]):
            raise ValueError("Repeated or changed frozen effect query")
        refs.add(ref)
        for key in fields:
            value = q[key]
            distinct[key].add(wire(value) if key in ("expression", "binding", "source_slice", "operand", "reads")
                              else value)
        sources.add(frozenset(q["reads"]))
        group = q["channel"], wire(q["operand"]), q["phase"], q["window"]
        groups.add(group)
        commitments.add((group, wire(q["binding"]), wire(q["value"])))
        family = q["channel"].partition("-")[0].partition(":")[0]
        statuses[outcome["status"]] += 1
        if evidence is not None:
            evidence.observe(event, q, outcome["status"])
        families[family] += 1
        breakdown[family][outcome["status"]] += 1
    return dict(queries=len(refs), distinct={k: len(v) for k, v in distinct.items()},
                receipt_sets=len(sources), channel_operands=len(groups),
                channel_operand_binding_values=len(commitments), families=families,
                statuses=statuses, family_statuses=dict(breakdown))


def verified_bytes(public, name, expected):
    raw, _ = read_public_file(public, name)
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("File changed since verification")
    return raw


def cost_row(public, row, *, groups=None):
    evidence = row["evidence"]
    name = row["command"] + ".json"
    raw = verified_bytes(public, Path("decisions") / name, evidence["decision_sha256"])
    decision = json.loads(raw)
    check = verified_bytes(public, Path("checks") / name, evidence["check_sha256"])
    size = len(check)
    check = json.loads(check)
    if (decision["command_id"] != row["command"] or decision["action"] != evidence["action"]
            or decision["before_ref"] != row["before"]):
        raise ValueError("Cost row changed its sealed command")
    counts = query_counts(effect_declaration_rows(public, decision), check,
                          row["before"], evidence["action"], row["event"], evidence=groups)
    storage = decision.get("effect_declarations_storage")
    chunks = storage["chunks"] if storage else []
    work = decision["scalar_work"]
    stream = check_scalar_stream(work["rows"])
    if (work["version"] != 1 or work["before"] != row["before"] or not natural(work["bypassed"])
            or any(not natural(work[k]) or work[k] != stream[k] for k in ("requests", "evaluations", "hits"))):
        raise ValueError("Unverified scalar ranking totals")
    return dict(event=row["event"], before=row["before"], action=evidence["action"],
                decision_sha256=evidence["decision_sha256"], check_sha256=evidence["check_sha256"],
                source=check["coverage"]["decision_source"], confirmation_group=check["coverage"]["confirmation_group"],
                file_bytes=dict(check=size, decision=len(raw),
                                declaration_chunks=sum((public / "blobs" / c["sha256"]).stat().st_size for c in chunks),
                                expanded_chunks=sum(c["bytes"] for c in chunks)),
                decision_seconds=decision["decision_seconds"], timing_seconds=decision["timing_seconds"],
                scalar_ranking=dict(stream, bypassed=work["bypassed"]), **counts)


def profile(public, *, steps=None):
    progress = live_cognitive_progress(public, verify_receipts=True)
    if progress is None or not progress["committed_counts_match"]:
        raise ValueError("No consistent committed receipt snapshot")
    actions = progress["confirmed_actions"]
    if steps is None:
        steps = len(actions)
    if not 0 < steps <= len(actions) or any(a["source"] != "committed_verdict" for a in actions[:steps]):
        raise ValueError("Requested actions lack committed verdicts")
    groups = GroupEvidence()
    rows = [cost_row(public, row, groups=groups) for row in actions[:steps]]
    assigned = {v for v in groups.receipts.values() if v is not None}
    return dict(version=2, manifest=progress["receipt_verification"]["manifest"], group_evidence=groups.report(),
                confirmed_at_snapshot=len(actions), profiled_actions=steps,
                distinct_confirmation_groups=len(assigned),
                ungrouped_actions=sum(v is None for v in groups.receipts.values()),
                queries=sum(r["queries"] for r in rows), actions=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--public", required=True, type=Path)
    parser.add_argument("--steps", type=int)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    result = profile(args.public, steps=args.steps)
    args.output.write_text(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2) + "\n")
    print(result["profiled_actions"], result["queries"])
