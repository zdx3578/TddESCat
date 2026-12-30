"""Replay signed scalar expressions once per versioned scope. No solver I/O."""
from collections import Counter, defaultdict
from hashlib import sha256
import json

from scripts.v14_effect_alternatives import source_assessment
from scripts.v14_public_prefix import (
    EFFECT_CLAIM_FIELDS, check_effect_claim_source, expand_effect_claims,
    expand_public_decision, read_public_file,
)
from scripts.v18_revision_readings import direct_experiments, scalar_expression
from scripts.v18_scalar_work import check_scalar_stream, check_scalar_summary, scalar_columns
from scripts.v22_health import identity, require
from scripts.v22_joint_settlement import pending_quantity_refs
from tests.bench.v14_numeric_process import ComponentIndex, compare_numeric, components, integer_program
from tests.bench.v22_guard_images import check_users, revision_links


def prediction(public, event, decision, declarations):
    name = event["command_ref"] + ".json"
    raw = read_public_file(public, "predictions/" + name)[0]
    require(sha256(raw).hexdigest() == event["dispatch"]["prediction_sha256"], "changed numeric prediction")
    ticket = json.loads(raw)
    if "effect_claim_view" in ticket:
        command = json.loads(read_public_file(public, "commands/" + name)[0])
        check_effect_claim_source(ticket, decision, command, event["dispatch"]["decision_sha256"])
        expand_effect_claims(ticket, declarations)
    require(ticket["action"] == event["action"] and ticket["created_before_command"] ==
            dict(command_id=event["command_ref"], sequence=event["sequence"]), "foreign numeric prediction")
    return ticket


def arithmetic(decision, action):
    from scripts.v22_ranking_attempts import expand_ranking_attempts
    decision = expand_ranking_attempts(decision)
    """Only sampled calculations for the issued command can be linked to a signed port."""
    calls = defaultdict(list)
    work = Counter()
    for stage, table in (("ranking", decision.get("scalar_work")),
                         ("supplement", (decision.get("scalar_supplement") or {}).get("work"))):
        if not table:
            continue
        require(table["before"] == decision["before_ref"], "foreign integer ranking")
        totals = check_scalar_stream(table["rows"], table["version"])
        check_scalar_summary(table, totals)
        work.update(totals)
        work["bypassed"] += table["bypassed"]
        for i, candidate in enumerate(table["rows"], 1):
            if candidate["action"] != action:
                continue
            key = (candidate["version"], candidate["port"], candidate["channel"],
                   candidate["code"], tuple(candidate["ports"]))
            calls[key].append((stage, i, candidate))
        for contender in table.get("competition", ()):
            if contender["action"] == action:
                for group in contender.get("attempts", ()):
                    demand = group.get("demand")
                    if demand and demand.get("forms"):
                        work["demand_forms"] += demand["forms"]
    return calls, dict(work)


def bounded_value(expression, primary, state, capacity):
    value = integer_program(int(expression["code"]), iter(expression["ports"]), primary, state["slots"])
    if value is not None and (value < 0 or capacity is not None and value > capacity):
        return None
    return value


def provenance(groups, ref, reads):
    # Without a confirmation ledger a new event name cannot establish independence.
    assessment = source_assessment(groups, ref, reads)
    if not reads or any(k not in groups or groups[k] is None for k in [ref, *reads]):
        return "overlap" if assessment["overlapping_sources"] else "unknown"
    return assessment["source_status"]


def binding(call, scope, primary, state, expr):
    if not call:
        return None
    names = scalar_columns(expr["code"], expr["ports"])
    values = [state["slots"].get(k) if k else primary for k in names]
    matches = [(stage, i, row["source"]) for stage, i, row in call
               if row["capacity"] == scope["capacity"] and row["values"] == values]
    require(matches, "changed scalar input values or units")
    return list(matches[0]) if len(matches) == 1 else None


def revised_read(parent, row, state, primary, capacity, group, origins):
    """A linked, comparable child gets an independent test before any later reuse."""
    if (parent is None or parent["event"] not in row["training"] or
            row["status"] != "compared" or not row["independent"] or
            row["syntax"] not in parent["added"] or row["unit"] != parent["unit"]):
        return None
    expr = parent["expression"]
    if not all(state["features"].get(k) == v for k, v in expr["guard"]):
        return dict(failure=parent["event"], state="outside_parent")
    prior = bounded_value(expr, primary, state, capacity)
    if prior is None:
        return dict(failure=parent["event"], state="parent_unread")
    earlier = parent.get("admission")
    change = dict(failure=parent["event"], parent=parent["version"], parent_value=prior,
                  parent_hit=prior == row["actual"], child_hit=row["expected"] == row["actual"])
    if earlier and earlier["syntax"] == row["syntax"] and earlier["group"] not in {group, *origins}:
        stage = "reused" if change["child_hit"] else "reopened"
        if stage == "reopened":
            parent.pop("admission")
        return dict(change, state=stage, admission=earlier)
    if not earlier and change["child_hit"]:
        parent["admission"] = dict(event=row["event"], group=group, syntax=row["syntax"])
        return dict(change, state="independent_check")
    return dict(change, state="awaiting_separate_check")


class Expressions:
    def __init__(self, public):
        self.public = public
        self.first = set()
        self.consumed_groups = set()
        self.children = {}

    def boundary(self):
        self.children.clear()
        self.first.clear()
        self.consumed_groups.clear()

    def inspect(self, event, decision, check, step, prior, data, earlier, groups, previous):
        calls, work = arithmetic(decision, step["action"])
        rows = []
        full = expand_public_decision(self.public, decision) if "effect_declarations_storage" in decision else decision
        claims = full.get("effect_declarations") or []
        if any(scalar_expression(q) and q.get("numeric_scope") for q in claims):
            if "effect_question_storage" in full:
                full = expand_public_decision(self.public, full)
            ticket = prediction(self.public, event, decision, claims)
            rows = self._read(event, full, check, step, prior, data, earlier, groups, previous, claims, ticket, calls)
        used = {tuple(r["call"][:2]) for r in rows if r.get("call")}
        selected = sum(map(len, calls.values()))
        if selected or work.get("requests") or work.get("bypassed") or work.get("demand_forms"):
            rows.append(dict(kind="arithmetic", problem="arithmetic", version=step["decision"],
                             selected=selected, bound=len(used), work=work))
        return rows

    def _read(self, event, decision, check, step, prior, data, earlier, groups, previous, claims, ticket, calls):
        ref = step["event"]
        definitions = {q["query_ref"]: q for q in claims}
        require(len(definitions) == len(claims), "duplicated numeric declaration")
        experiments = direct_experiments(decision, ticket, event, definitions)
        selected = {q for chosen, refs in experiments.values() if chosen for q in refs}
        controlled = {p["query_ref"] for p in decision.get("adopted_proofs", ()) if p["kind"] == "effect"}
        values = ticket["predicted_values"]
        pairs, buckets = {}, defaultdict(list)
        for q, verdict in zip(claims, check["effect_query_checks"], strict=True):
            if not scalar_expression(q) or not q.get("numeric_scope"):
                continue
            query = q["query_ref"]
            require(query == verdict["query_ref"] and verdict["event"] == ref and
                    q["before_ref"] == event["before_ref"] and q["action"] == event["action"] and
                    all(q[k] == verdict[k] for k in ("definition", "definition_version", "semantic_digest",
                        "qualification", "channel", "context", "window", "phase")), "foreign numeric verdict")
            frozen = values["claim-"+query]
            require(all(frozen[k] == q[k] for k in EFFECT_CLAIM_FIELDS) and
                    q["window"] == "final" and type(q["phase"]) is int and q["phase"] == -1 and
                    type(q["port"]) is int and q["port"] > 0 and
                    (q["value"] is None or type(q["value"]) is int) and
                    set(q["reads"]) <= earlier, "future or changed scalar port")
            pairs[query] = (q, verdict)
            key = (q["numeric_scope"], q["semantic_digest"], identity(q["expression"]))
            buckets[key].append(query)
        payments = {r["query_ref"]: r for r in check["effect_query_checks"]}
        deferred = pending_quantity_refs(self.public, event, claims, payments, prior, data, pairs.keys(),
                                         ticket=ticket)
        indexes, local = {}, {}

        def parts(i):
            if i not in indexes:
                f = prior["frame"][-1] if i == -1 else data["frame"][i]
                indexes[i] = ComponentIndex(components(f))
            return indexes[i]

        rows, seen, rejected, exclusions = [], set(), set(), set()
        by_query = {}
        for (key, semantic, syntax), queries in sorted(buckets.items()):
            queries.sort()
            sample, vote = pairs[queries[0]]
            expr = sample["expression"]
            version = sample["definition_version"]
            slot = sample["port"]
            scope = values["numeric-scope-" + key]
            require(all(all(pairs[q][0][k] == sample[k] for k in
                        ("definition_version", "port", "channel", "expression", "value")) for q in queries),
                    "scalar aliases changed definition or value")
            require(key == identity([version, slot, sample["channel"]]), "unbound integer scope")
            require(isinstance(expr["code"], str) and expr["code"].isascii() and expr["code"].isdecimal()
                    and str(int(expr["code"])) == expr["code"] and isinstance(expr["ports"], list)
                    and all(isinstance(p, str) for p in expr["ports"]), "invalid integer syntax")
            # The independent reader caches before/after geometry once per public scope.
            compare_numeric(sample, vote, ticket, earlier, prior, data, event["action"], previous, parts, local)
            primary, state, observed = local[key]
            require(all(not p or p in state["slots"] for p in expr["ports"]) or sample["value"] is None,
                    "unreadable or future integer variable")
            call_key = (version, slot, sample["channel"], expr["code"], tuple(expr["ports"]))
            linked = binding(calls.get(call_key), scope, primary, state, expr)
            proof = dict(scope=key, expression=expr, event=ref, queries=queries)
            votes, first_error, failures = check_users(pairs, proof, observed, seen, exclusions=exclusions,
                                                      deferred=deferred)
            rejected.update(failures)
            sources = set()
            applicable = []
            truth = [state["features"].get(k) == v if k in state["features"] else None for k, v in expr["guard"]]
            for query in queries:
                q, v = pairs[query]
                require(q["guard"] != "proven" or all(x is True for x in truth), "illegal scalar guard")
                sources.update(q["reads"])
                if query in deferred:
                    continue
                if q["guard"] == "proven" and q["holds"] is True and q["value"] is not None and v["observable"]:
                    require(type(v["raw_value"]) is int and v["raw_value"] == observed and
                            v["agreement"] == v["status"] == ("supported" if q["value"] == observed else "refuted")
                            and v["applicability"] == "applicable", "changed scalar settlement")
                    applicable.append(query)
            status = ("boundary" if step["boundary"] != "continuous" else
                      "outside" if False in truth else "no_answer" if not applicable else "compared")
            source = provenance(groups, ref, sorted(sources))
            fully_sourced = all(pairs[q][0]["reads"] for q in applicable)
            independent = source == "separate" and fully_sourced
            problem = identity([sample["channel"], scope["unit"], slot, sample["phase"], step["action"][0]])
            stamp = (problem, version, semantic, syntax)
            group_key = stamp, groups.get(ref)
            repeated = status == "compared" and independent and group_key in self.consumed_groups
            if status == "compared" and independent:
                self.consumed_groups.add(group_key)
            independent = independent and not repeated
            first = status == "compared" and independent and stamp not in self.first
            if first:
                self.first.add(stamp)
            row = dict(kind="expression", problem=problem, event=ref, version=version, semantic=semantic,
                       scope=key, port=slot, unit=scope["unit"], channel=sample["channel"], syntax=syntax,
                       expression=expr, training=sorted(sources), source=source, independent=independent,
                       fully_sourced=fully_sourced, repeated_group=repeated,
                       inputs=identity([primary, state]), status=status, first=first, expected=sample["value"],
                       actual=observed, declarations=len(queries), votes=dict(votes), query=queries[0],
                       query_digest=identity(queries), call=linked, selected=len(selected.intersection(queries)),
                       controlled=len(controlled.intersection(queries)), difference=first_error)
            if first_error:
                row["first_subexpression"] = []  # Only the root has an observed label.
            parent = self.children.get((problem, version, semantic))
            review = revised_read(parent, row, state, primary, scope["capacity"], groups.get(ref),
                                  {groups.get(e) for e in sources})
            if review:
                row["revision"] = review
            rows.append(row)
            for query in failures:
                by_query[query] = row
        linked = revision_links(ref, check.get("revisions", ()), pairs, seen, rejected, exclusions=exclusions)
        changes = {c["first"]: c for c in linked["changes"]}
        for change in check.get("revisions", ()):
            before = change["withdrawn"]
            for k in [k for k in self.children if k[1:] == (before, change["parent_semantics"])]:
                del self.children[k]
            refs = [q for q in change.get("refuted_queries", ()) if q in by_query]
            if not refs:
                continue
            proof = changes[refs[0]]
            old, new = change["parent_meaning"], change["replacement_meaning"]
            if len(old["numeric"]) != 1 or len(new["numeric"]) != 1:
                added = set()
            else:
                added = {identity(t) for t in new["numeric"][0]} - {identity(t) for t in old["numeric"][0]}
            for row in {id(by_query[q]): by_query[q] for q in refs}.values():
                row["withdrawal"] = proof
                if not (added and proof["continuous"] and proof["before"] != proof["after"]
                        and old.get("effect") is not None and old["effect"] == new.get("effect")):
                    continue
                key = row["problem"], proof["replacement"], proof["after"]
                parent = dict(event=ref, version=before, added=added, unit=row["unit"], expression=row["expression"])
                if self.children.setdefault(key, parent) != parent:
                    self.children[key] = None  # Ambiguous parents cannot establish a unique repair.
        return rows
