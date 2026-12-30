"""Profile frozen declarations, their actual receipts and bounded scalar work.

Run with python -m scripts.v19_query_cost --public ... --output ...
Counts of projections are neither cache hits nor independent interventions.
"""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path

from scripts.v22_ranking_attempts import expand_ranking_attempts
from scripts.v19_execution import checkpoint_timings, read_execution
from tddesc_tools.resource_watch import checkpoint_reviews
from tddesc_tools.review_catalog import ReviewCatalog
from scripts.v14_public_prefix import coverage_triples, effect_declaration_rows, expand_effect_verdicts, live_cognitive_progress, read_public_file
from scripts.v18_scalar_work import check_scalar_stream, check_scalar_summary
from scripts.v19_meter_roles import meter_input_sources
from tests.bench.v14_computation_process import canonical


def wire(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def channel_family(channel):
    return channel.partition("-")[0].partition(":")[0]


class PortExpansion:
    """Measure actual occupied cells, including withdrawn gaps and repeated cells."""
    def __init__(self, role_sets=None):
        self.ports = {}
        self.role_sets = role_sets

    def observe(self, q, expression, operand):
        key = (q["definition_version"], q["port"], q["channel"], q["context"], operand, q["phase"], q["window"])
        if key not in self.ports:
            self.ports[key] = dict(guards=set(), expressions={}, cells=set(), semantics=set(), values=set(),
                                   queries=0, role_inputs=0, role_guards=0, role_input_queries=0)
        port = self.ports[key]
        expressions = port["expressions"]
        if expression not in expressions:
            syntax = q["expression"]
            roles = ()
            if isinstance(syntax, dict):
                roles = tuple(sorted({name for name in syntax.get("ports") or ()
                                      if isinstance(name, str) and name.startswith("definition-role/")}))
                port["role_inputs"] += bool(roles)
                port["role_guards"] += any(isinstance(atom, (list, tuple)) and atom
                                          and isinstance(atom[0], str) and atom[0].startswith("definition-role/")
                                          for atom in syntax.get("guard") or ())
            expressions[expression] = (len(expressions), roles)
        index, roles = expressions[expression]
        port["role_input_queries"] += bool(roles)
        if self.role_sets is not None and roles and channel_family(q["channel"]) == "count":
            self.role_sets[roles] += 1
        port["queries"] += 1
        port["semantics"].add(q["semantics"])
        port["guards"].add(q["predicate"])
        port["values"].add(wire(q["value"]))
        port["cells"].add((q["predicate"], index, q["semantics"]))

    def report(self):
        rows = []
        for key, port in self.ports.items():
            guards, expressions, semantics = (len(port[k]) for k in ("guards", "expressions", "semantics"))
            values = port["values"]
            rows.append(dict(version=key[0], port=key[1], channel=key[2], scope=canonical(key),
                             guards=guards, expressions=expressions, semantics=semantics, values=len(values),
                             single_prediction=len(values) == 1 and "null" not in values,
                             role_inputs=port["role_inputs"], role_guards=port["role_guards"],
                             role_input_queries=port["role_input_queries"],
                             grid=guards * expressions * semantics, occupied=len(port["cells"]), queries=port["queries"]))
        rows.sort(key=lambda r: (-r["queries"], r["scope"]))
        return dict(scoped_ports=len(rows), scoped_expressions=sum(r["expressions"] for r in rows),
                    grid=sum(r["grid"] for r in rows), occupied=sum(r["occupied"] for r in rows),
                    single_prediction_queries=sum(r["queries"] for r in rows if r["single_prediction"]),
                    ports=rows)


class GroupEvidence:
    """Retain conflicting and unread answers for each scoped claim and receipt group."""
    fields = ("definition", "definition_version", "semantic_digest", "qualification", "port", "channel",
              "action", "operand", "binding", "context", "predicate", "semantics", "phase", "window")
    bits = {"supported": 1, "refuted": 2, "unknown": 4, "inapplicable": 8}

    def __init__(self):
        self.receipts = {}
        self.answers = defaultdict(dict)
        self.sources = Counter()
        self.boundaries = {}
        self.by_origin = Counter()
        self.by_family = defaultdict(Counter)
        self.by_event = defaultdict(Counter)
        self.by_reset = Counter()
        self.by_missing = Counter()
        self.catalog = ReviewCatalog()
        self.pairs = self.catalog.request("paired_source", assessment=self._assessment)
        self.reader = self.pairs.reader
        self.generation = 0

    def register_reset(self, event, kind):
        if (not event or event in self.receipts or event in self.boundaries
                or kind not in ("initial_reset", "reset", "session_reset")):
            raise ValueError("Invalid or conflicting confirmed reset")
        self.boundaries[event] = kind
        self.generation += 1

    def classify(self, group, refs):
        status, reason, resets, unknown = self.pairs.classify(group, refs, self.generation)
        self.by_reset.update(resets)
        self.by_missing.update(unknown)
        return status, reason

    def _assessment(self, key):
        group, refs = key
        # Keep the original conservative overlap count. Explain the evidence
        # needed for each unresolved answer without making RESET a trial.
        known, boundaries, missing, ungrouped = set(), set(), set(), set()
        for ref in refs:
            if ref in self.boundaries:
                boundaries.add(ref)
            elif ref not in self.receipts:
                missing.add(ref)
            elif self.receipts[ref] is None:
                ungrouped.add(ref)
            else:
                known.add(self.receipts[ref])
        result = self._label(group, known, boundaries, missing, ungrouped)
        return *result, frozenset(boundaries), frozenset(missing | ungrouped)

    @staticmethod
    def _label(group, known, boundaries, missing, ungrouped):
        if group is None:
            return "ungrouped", "current_ungrouped"
        if group in known:
            return "overlap", "same_group"
        if missing or ungrouped:
            return "unresolved", "unregistered_read" if missing else "ungrouped_action"
        if boundaries:
            return "unresolved", "reset_and_separate_actions" if known else "reset_only"
        if not known:
            return "unresolved", "empty_reads"
        return "disjoint_recorded_reads", "separate_actions"

    def register(self, event, group):
        if event in self.receipts or event in self.boundaries or (
                group is not None and (not isinstance(group, str) or not group)):
            raise ValueError("Malformed confirmation group or repeated receipt")
        self.receipts[event] = group
        self.generation += 1

    def observe(self, event, q, verdict):
        group = self.receipts[event]
        status, reason = self.classify(group, q["reads"])
        self.sources[status] += 1
        self.by_origin[reason] += 1
        self.by_event[event][reason] += 1
        self.by_family[channel_family(q["channel"])][reason] += 1
        if group is None:
            return
        key = hashlib.sha256(wire([q[k] for k in self.fields]).encode()).digest()
        groups = self.answers[key]
        groups[group] = groups.get(group, 0) | self.bits[verdict]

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
        return dict(reader=dict(version=self.reader.version, **self.reader.stats),
                    claim_fields=list(self.fields), claims=len(self.answers), groups_per_claim=dict(frequencies),
                    claim_groups=sum(patterns.values()), verdict_sets=labels, claims_with_both_answers=conflicting,
                    query_read_overlap=dict(self.sources),
                    direct_read_reasons=dict(self.by_origin), reasons_by_family=dict(self.by_family),
                    reasons_by_event=dict(self.by_event), missing_action_reads=dict(self.by_missing),
                    reset_reads={k: dict(kind=self.boundaries[k], queries=n) for k, n in self.by_reset.items()})


def query_counts(declarations, check, before, action, event, *, evidence=None, role_sets=None, decision_sha256=None, comparison=None):
    coverage = check["coverage"]
    if (check["event_ref"] != event or coverage["before"] != before or coverage["action"] != action):
        raise ValueError("Query costs belong to a different intervention")
    if evidence is not None:
        evidence.register(event, coverage["confirmation_group"])
    fields = ("definition", "definition_version", "predicate", "qualification", "semantic_digest",
              "context", "channel", "expression", "binding", "source_slice", "operand", "reads")
    distinct = {key: set() for key in fields}
    sources, refs, groups, commitments = set(), set(), set(), set()
    expansion = PortExpansion(role_sets)
    statuses, families, breakdown = Counter(), Counter(), defaultdict(Counter)
    for q, outcome, unit in coverage_triples(declarations, check, decision_sha256):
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
        if comparison is not None:
            comparison.observe(q)
        encoded = {k: wire(q[k]) for k in ("expression", "binding", "source_slice", "operand", "reads", "value")}
        for key in fields:
            distinct[key].add(encoded.get(key, q[key]))
        expansion.observe(q, encoded["expression"], encoded["operand"])
        sources.add(frozenset(q["reads"]))
        group = q["channel"], encoded["operand"], q["phase"], q["window"]
        groups.add(group)
        commitments.add((group, encoded["binding"], encoded["value"]))
        family = channel_family(q["channel"])
        statuses[outcome["status"]] += 1
        if evidence is not None:
            evidence.observe(event, q, outcome["status"])
        families[family] += 1
        breakdown[family][outcome["status"]] += 1
    return dict(queries=len(refs), distinct={k: len(v) for k, v in distinct.items()},
                receipt_sets=len(sources), channel_operands=len(groups),
                channel_operand_binding_values=len(commitments), families=families,
                statuses=statuses, family_statuses=dict(breakdown), expansion=expansion.report())


def verified_bytes(public, name, expected):
    raw, _ = read_public_file(public, name)
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("File changed since verification")
    return raw


def motion_evidence(decision, check, event):
    """Separate a same-command forecast from the arbitration winner and from missing feedback."""
    offer = decision.get("spatial_experiment") or {}
    feedback = check.get("spatial_feedback") or {}
    if feedback and feedback.get("event") != event:
        raise ValueError("Spatial feedback belongs to a different intervention")
    same_command = decision["action"] == {"id": offer.get("id")} and offer.get("id") != 6
    forecast = offer.get("destination") if same_command else None
    landing = feedback.get("after")
    matched = None
    if forecast is not None and landing is not None:
        matched = forecast == landing
    return dict(destination=forecast, landing=landing, matched=matched,
                spatial_primary=check["coverage"]["decision_source"] == "spatial")


def check_query_composition(decision, counts):
    if "query_composition" not in decision:
        return
    roles = sum(p["role_input_queries"] for p in counts["expansion"]["ports"]
                if channel_family(p["channel"]) == "count")
    expected = dict(queries=counts["queries"], count_queries=counts["families"].get("count", 0),
                    role_count_queries=roles, translations=counts["families"].get("translation", 0))
    observed = decision["query_composition"]
    if observed != expected or any(type(v) is not int for v in observed.values()):
        raise ValueError("Dispatch query composition differs from frozen declarations")


def checkpoint_profile(public, event):
    """Report graph work, separate from real actions and from declared query volume."""
    from scripts.v14_public_prefix import public_blob
    result = {}
    if not isinstance(event, str) or Path(event).name != event or not event.startswith("e-"):
        raise ValueError("Invalid checkpoint event")
    for phase in ("source_semantics", "event_fit", "settled", "dispatch"):
        path = Path("learning/cognitive-journal") / f"{event}-{phase}.json"
        try:
            raw, _ = read_public_file(public, path)
        except FileNotFoundError:
            continue
        journal = json.loads(raw)
        ref = journal["manifest"]
        manifest = json.loads(public_blob(public, ref))
        change = manifest.get("changes")
        if change is None:
            continue  # Earlier graph revisions did not count examined nodes.
        if manifest["event"] != event or change["phase"] != phase:
            raise ValueError("Checkpoint belongs to a different event or phase")
        examined, reachable = change.get("examined"), change.get("reachable")
        if examined is None or reachable is None:
            continue
        if (type(examined) is not int or type(reachable) is not int or
                not 0 <= examined <= reachable <= manifest["graph"]["nodes"]):
            raise ValueError("Inconsistent checkpoint traversal")
        # These timers are worker observations. They need not be disjoint.
        timing = journal.get("timing") or {}
        total = timing.get("total_before_publication_ns")
        stages = timing.get("stages_ns", {})
        if (not isinstance(stages, dict) or any(type(v) is not int or v < 0 for v in stages.values())
                or (total is not None and (type(total) is not int or total < 0))):
            raise ValueError("Invalid checkpoint timers")
        # Dispatch under this watermark belongs to the NEXT action.
        key = "next_dispatch" if phase == "dispatch" else phase
        result[key] = dict(manifest=ref, examined=examined, reachable=reachable,
                             **({"incremental": change["incremental"]} if "incremental" in change else {}),
                             reported_before_publication_ns=total, reported_stages_ns=stages)
    return result


def candidate_pressure(ranking, action):
    """Count the logical rows consumed by ranking, including discarded candidates."""
    from scripts.v18_scalar_work import action_key
    votes = ranking.get("competition", ())
    picked = [v for v in votes if tuple(v["action"]) == action_key(action)]
    selected = picked[0] if len(picked) == 1 else None
    total = sum(v["total"] for v in votes)
    projected = [v["projection"] for v in votes if v.get("projection")]
    aliases = sum(p["aliases"] for p in projected)
    unseen = None if selected is None else total - selected["total"]
    peak = max(votes, key=lambda v: v["total"], default=None)
    dormant = sum(v.get("meter_activation", {}).get("dormant", 0) for v in votes)
    withdrawn = sum(g["withdrawn"] for v in votes for g in v.get("attempts", ()))
    return dict(candidates=len(votes), total=total, bodies=total-aliases, aliases=aliases,
                dormant=dormant, before_filter=total+dormant+withdrawn,
                withdrawn=withdrawn if votes and all("attempts" in v for v in votes) else None,
                selected_dormant=None if selected is None else selected.get("meter_activation", {}).get("dormant", 0),
                expanded=sum(v["expanded"] for v in votes), deferred=sum(v["deferred"] for v in votes),
                selected=None if selected is None else selected["total"], other_candidates=unseen,
                largest=None if peak is None else dict(action=peak["action"], total=peak["total"]),
                projection_rows_verified=sum(p.get("verified", 0) for p in projected),
                projection_rows_reused=sum(p.get("reused_rows", 0) for p in projected))


def supplement_pressure(decision):
    extra = decision.get("scalar_supplement")
    if extra is None:
        return None
    work = extra["work"]
    checked = check_scalar_summary(work, check_scalar_stream(work["rows"], work["version"]))
    candidates = candidate_pressure(checked, decision["action"])
    if work["before"] != decision["before_ref"] or candidates["candidates"] != 1 or candidates["selected"] is None:
        raise ValueError("Unbound supplemental work")
    return dict(elapsed_ns=extra["elapsed_ns"], candidates=candidates, physical=checked["physical"])


def declaration_pressure(row):
    """Identify a candidate for factorization without folding different evidence or grants."""
    from scripts.v18_scalar_work import action_key
    queries = row["queries"]
    grid = Counter()
    for port in row["expansion"]["ports"]:
        if channel_family(port["channel"]) != "count":
            continue
        # A product is an explanation only if every cell is present exactly once.
        if port["occupied"] == port["queries"] == port["grid"]:
            grid[port["guards"], port["semantics"]] += port["expressions"]
    products = [dict(guards=g, semantics=s, scoped_expressions=x, queries=g*s*x)
                for (g, s), x in sorted(grid.items())]
    results = dict(queries=queries, count_products=products,
                   non_product_count_queries=row["families"].get("count", 0) - sum(p["queries"] for p in products),
                   observable_binding_values=row.get("channel_operand_binding_values"),
                   source_sets=row.get("distinct", {}).get("reads"))
    ranking = row.get("scalar_ranking", {})
    results.update(supplement=row.get("scalar_supplement"), sealed=queries)
    if "competition" in ranking:
        results["all_candidates"] = candidate_pressure(ranking, row["action"])
    matched = [p for p in ranking.get("competition", ()) if tuple(p["action"]) == action_key(row["action"])]
    if len(matched) == 1:
        forecast = matched[0]
        results["ranking"] = dict(total=forecast["total"], expanded=forecast["expanded"],
                                  deferred=forecast["deferred"], projection=forecast.get("projection"))
        results["ranking_total_matches"] = forecast["total"] == queries
    if "physical" in ranking:
        results["all_candidates_scalar_work"] = ranking["physical"]
    return results


def phase_restoration(before, frames, regions, observed, readable):
    """Identify a restored public footprint. Occlusion never proves object identity."""
    if not readable:
        return dict(status="incomparable", returned=None, phases=None, regions=None)
    from tests.bench.v14_numeric_process import components
    final = frames[-1]
    restored = set()
    phases = []
    for frame, phase in zip(frames, observed["phases"], strict=True):
        hits = {(x, y) for y, (a, b, c) in enumerate(zip(before, frame, final, strict=True))
                for x, (i, j, k) in enumerate(zip(a, b, c, strict=True)) if i != j and i == k}
        if len(hits) != phase["returned_by_final"]:
            raise ValueError("Frame cost disagrees with the indexed receipt")
        restored.update(hits)
        phases.append(dict(phase=phase["phase"], returned=len(hits)))
    end = set(components(final))
    matches = []
    for color, cells in regions:
        recovered = cells & restored
        if recovered:
            matches.append(dict(color=color, anchor=min(cells), size=len(cells), returned=len(recovered),
                                correspondence="same_footprint" if (color, cells) in end else "unresolved"))
    status = "none" if not restored else "full" if before == final else "partial"
    return dict(status=status, returned=len(restored), phases=phases,
                regions=sorted(matches, key=lambda r: r["anchor"]))


def action_frame_cost(event, prior, response):
    """One actual intervention. Indexed frames share this intervention's evidence."""
    from scripts.v14_public_prefix import window_public_observation
    from tests.bench.v14_numeric_process import components, shape
    observed = window_public_observation(event, response, prior, include_residuals=True)
    status = observed["indexed_residuals"]["status"]
    if status == "readable" and response["state"] != "NOT_FINISHED":
        status = "terminal"
    before, after = prior["frame"][-1], response["frame"][-1]
    regions = components(before)
    # A missing comparison must not look like zero motion or a stable object.
    changes = [p["changed"] if status == "readable" else None for p in observed["phases"]]
    return dict(status=status, width=len(before[0]), height=len(before), frames=len(changes),
                colors=len({c for c, _ in regions}), before_regions=len(regions),
                before_shapes=len({shape(c, cells) for c, cells in regions}),
                after_regions=len(components(after)), changed_from_before=changes,
                restoration=phase_restoration(before, response["frame"], regions, observed, status == "readable"),
                final_changed_pixels=changes[-1],
                max_changed_over_predecessor=max(changes) if status == "readable" else None)


def frame_evidence(public, row):
    """Reopen only the two content-addressed responses in the verified ledger."""
    from scripts.v14_public_prefix import check_event_names, public_blob
    event = json.loads(read_public_file(public, Path("events") / (row["event"] + ".json"))[0])
    check_event_names(event)
    prior = json.loads(read_public_file(public, Path("events") / (row["before"] + ".json"))[0])
    check_event_names(prior)
    seal = row["evidence"]["seal"]
    if (event["event_id"] != row["event"] or event["command_ref"] != row["command"]
            or event["action"] != row["evidence"]["action"] or event["response_blob"] != row["response"]
            or event["before_ref"] != row["before"] or prior["event_id"] != row["before"]
            or seal is not None and seal["before_response"] != prior["response_blob"]):
        raise ValueError("Frame comparison left the verified intervention")
    before = json.loads(public_blob(public, prior["response_blob"]))
    after = json.loads(public_blob(public, row["response"]))
    if [len(after["frame"]), event["frame_shapes"]] != [event["frame_count"], row["evidence"]["frame_shapes"]]:
        raise ValueError("Frame count or dimensions changed")
    return dict(before_response=prior["response_blob"], response=row["response"],
                **action_frame_cost(event, before, after))


def diagnose_expansion(rows):
    """Rank actual work and route it for review. A repeated value cannot authorize merging claims."""
    findings = []
    previous = 0
    previous_frame = None
    for step, row in enumerate(rows, 1):
        queries = row["queries"]
        expansion = row["expansion"]
        counts = [p for p in expansion["ports"] if channel_family(p["channel"]) == "count"]
        role_grid = sum(p["role_input_queries"] for p in counts if p["guards"] > 1 and p["semantics"] > 1)
        review = []
        if role_grid * 2 > queries:
            review.append("role_input_guard_semantics_product")
        sources = row.get("count_role_sources") or {}
        display = sources.get("queries", {}).get("display", 0)
        if display * 2 > queries:
            review.append("review_meter_and_discrete_count_overlap")
        absent = sources.get("absent_display_queries", 0)
        if absent * 2 > queries:
            review.append("review_repeated_zero_counts_of_prior_meter_shapes")
        frame = row.get("frame_evidence")
        if frame and frame["status"] == "readable":
            if frame["final_changed_pixels"] == 0 and frame["max_changed_over_predecessor"] > 0:
                review.append("verify_transient_return")
            elif frame.get("restoration", {}).get("status") == "partial":
                review.append("verify_partial_return")
            if (previous_frame and previous_frame["status"] == "readable"
                    and previous_frame["response"] == frame["before_response"]
                    and previous > 0 and queries > previous and absent * 2 > queries
                    and queries * previous_frame["before_regions"] > previous * frame["before_regions"]):
                review.append("trace_absent_inputs_growing_faster_than_regions")
        previous_frame = frame
        if expansion["single_prediction_queries"] * 2 > queries:
            review.append("check_exact_frozen_inputs_before_sharing")
        elif queries:
            review.append("retain_distinct_or_unread_predictions")
        motion = row["motion"]
        if motion["matched"] is False:
            review.append("check_role_binding_and_motion_conditions")
        elif motion["destination"] is not None and motion["landing"] is None:
            review.append("inspect_missing_spatial_feedback")
        pressure = declaration_pressure(row)
        candidates = pressure.get("all_candidates", {})
        if candidates.get("selected") is not None and candidates["largest"]["total"] > candidates["selected"]:
            review.append("inspect_larger_unselected_candidates")
        ranking = pressure.get("ranking", {})
        projection = ranking.get("projection")
        if projection and projection["aliases"] > projection["bodies"]:
            review.append("factor_aliases_keep_withdrawal_keys")
        checkpoints = row.get("checkpoints", {})
        source = checkpoints.get("source_semantics")
        if source and queries and source["examined"] > queries and display * 2 > queries:
            review.append("measure_shared_counterexample_partitions")
        if source:
            duration = source.get("reported_before_publication_ns")
            walk = source.get("reported_stages_ns", {}).get("walk_and_evidence_refs_ns")
            review.extend(checkpoint_reviews(source["examined"], queries, duration, walk, row.get("decision_seconds")))
        findings.append(dict(step=step, event=row["event"], queries=queries, change=queries-previous,
                             declaration_pressure=pressure,
                             families=row["families"], role_grid_queries=role_grid, display_input_queries=display,
                             count_expressions=sum(p["expressions"] for p in counts),
                             count_role_inputs=sum(p["role_inputs"] for p in counts),
                             single_prediction_queries=expansion["single_prediction_queries"],
                             motion=motion, review=review))
        previous = queries
    return sorted(findings, key=lambda r: -r["queries"])


def compared_work(reader):
    counts = reader.counts
    return dict(pairs=counts["pairs"], same=counts["same"], assertion=counts["assertion"],
                unresolved_total=counts["unresolved_total"], evaluations=counts["evaluations"],
                status="verified" if counts["pairs"] else "no_opportunity")


def cost_row(public, row, *, groups=None, predecessors=None):
    evidence = row["evidence"]
    name = row["command"] + ".json"
    raw = verified_bytes(public, Path("decisions") / name, evidence["decision_sha256"])
    decision = expand_ranking_attempts(json.loads(raw))
    check = verified_bytes(public, Path("checks") / name, evidence["check_sha256"])
    size = len(check)
    check = expand_effect_verdicts(json.loads(check), effect_declaration_rows(public, decision, verdict_only=True), evidence["decision_sha256"])
    if (decision["command_id"] != row["command"] or decision["action"] != evidence["action"]
            or decision["before_ref"] != row["before"]):
        raise ValueError("Cost row changed its sealed command")
    from tddesc_tools.generation_diagnosis import decision_demand
    demand = decision.get("count_branch_demand_version") == 1
    comparison = ((groups.catalog if groups is not None else ReviewCatalog()).request("comparison")
                  if demand else None)
    role_sets = Counter()
    counts = query_counts(effect_declaration_rows(public, decision), check,
                          row["before"], evidence["action"], row["event"], evidence=groups, role_sets=role_sets,
                          decision_sha256=evidence["decision_sha256"], comparison=comparison)
    if demand:
        counts.update(generation=decision_demand(decision), comparison=compared_work(comparison))
    check_query_composition(decision, counts)
    if role_sets and predecessors is not None:
        counts["count_role_sources"] = meter_input_sources(public, row, role_sets, predecessors)
    storage = decision.get("effect_declarations_storage")
    chunks = storage["chunks"] if storage else []
    work = decision["scalar_work"]
    stream = check_scalar_stream(work["rows"], work["version"])
    stream.update(check_scalar_summary(work, stream))
    if work["before"] != row["before"]:
        raise ValueError("Unverified scalar ranking totals")
    return dict(event=row["event"], before=row["before"], action=evidence["action"],
                frame_evidence=frame_evidence(public, row),
                motion=motion_evidence(decision, check, row["event"]),
                decision_sha256=evidence["decision_sha256"], check_sha256=evidence["check_sha256"],
                checkpoints=checkpoint_profile(public, row["event"]),
                source=check["coverage"]["decision_source"], confirmation_group=check["coverage"]["confirmation_group"],
                file_bytes=dict(check=size, decision=len(raw),
                                declaration_chunks=sum((public / "blobs" / c["sha256"]).stat().st_size for c in chunks),
                                expanded_chunks=sum(c["bytes"] for c in chunks)),
                decision_seconds=decision["decision_seconds"], timing_seconds=decision["timing_seconds"],
                scalar_supplement=supplement_pressure(decision),
                scalar_ranking=dict(stream, bypassed=work["bypassed"]), **counts)


def ranking_profile(public, progress, actions):
    """Use the committed action receipts, without decoding declaration or verdict columns."""
    rows = []
    for step, row in enumerate(actions, 1):
        evidence = row["evidence"]
        name = row["command"] + ".json"
        decision = expand_ranking_attempts(json.loads(verified_bytes(public, Path("decisions") / name, evidence["decision_sha256"])))
        work = decision["scalar_work"]
        if (work["before"] != row["before"] or decision["action"] != evidence["action"] or
                decision["command_id"] != row["command"]):
            raise ValueError("Ranking differs from committed action")
        stream = check_scalar_stream(work["rows"], work["version"])
        ranking = check_scalar_summary(work, stream)
        if "competition" not in ranking:
            raise ValueError("No candidate accounting for this execution")
        counts = candidate_pressure(ranking, evidence["action"])
        rows.append(dict(step=step, event=row["event"], decision_sha256=evidence["decision_sha256"],
                         frame_evidence=frame_evidence(public, row),
                         action=evidence["action"], decision_seconds=decision["decision_seconds"],
                         timing_seconds=decision["timing_seconds"], candidates=counts, physical=ranking["physical"],
                         supplement=supplement_pressure(decision), sealed=decision.get("query_composition", {}).get("queries"),
                         checkpoints=checkpoint_profile(public, row["event"])))
    checkpoint_timings(public, rows, progress["receipt_verification"]["manifest"])
    return dict(version=1, scope="committed_ranking_only", execution=read_execution(public, actions), manifest=progress["receipt_verification"]["manifest"],
                profiled_actions=len(rows), candidate_rows=sum(x["candidates"]["total"] for x in rows),
                peak_step=max(rows, key=lambda x: x["candidates"]["total"])["step"], actions=rows)


def profile(public, *, steps=None, ranking_only=False):
    progress = live_cognitive_progress(public, verify_receipts=True)
    if progress is None or not progress["committed_counts_match"]:
        raise ValueError("No consistent committed receipt snapshot")
    actions = progress["confirmed_actions"]
    if steps is None:
        steps = len(actions)
    if not 0 < steps <= len(actions) or any(a["source"] != "committed_verdict" for a in actions[:steps]):
        raise ValueError("Requested actions lack committed verdicts")
    if ranking_only:
        return ranking_profile(public, progress, actions[:steps])
    groups = GroupEvidence()
    rows, predecessors = [], {}
    resets = iter(progress["confirmed_resets"])
    boundary = next(resets, None)
    for row in actions[:steps]:
        while boundary is not None and boundary["sequence"] < row["sequence"]:
            groups.register_reset(boundary["event"], boundary["kind"])
            boundary = next(resets, None)
        if rows and row["before"] != rows[-1]["event"]:
            predecessors.clear()
        rows.append(cost_row(public, row, groups=groups, predecessors=predecessors))
        predecessors[row["event"]] = row["before"]
    assigned = {v for v in groups.receipts.values() if v is not None}
    checkpoint_timings(public, rows, progress["receipt_verification"]["manifest"])
    return dict(version=4, execution=read_execution(public, actions[:steps]), manifest=progress["receipt_verification"]["manifest"], group_evidence=groups.report(),
                review_methods=groups.catalog.report(),
                confirmed_at_snapshot=len(actions), profiled_actions=steps,
                distinct_confirmation_groups=len(assigned),
                ungrouped_actions=sum(v is None for v in groups.receipts.values()),
                queries=sum(r["queries"] for r in rows), actions=rows, expansion_review=diagnose_expansion(rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--public", required=True, type=Path)
    parser.add_argument("--steps", type=int)
    parser.add_argument("--ranking-only", action="store_true", help="Inspect candidate work without a per-claim audit")
    parser.add_argument("--inspect-checkpoints", nargs="+", type=int, metavar="STEP",
                        help="Decode public source pages for these ordinary actions and count reachable answer owners")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    result = profile(args.public, steps=args.steps, ranking_only=args.ranking_only)
    if args.inspect_checkpoints:
        from scripts.v19_checkpoint_pressure import inspect_checkpoints
        result["checkpoint_pressure"] = inspect_checkpoints(args.public, result["actions"], args.inspect_checkpoints)
    args.output.write_text(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2) + "\n")
    print(result["profiled_actions"], result["candidate_rows" if args.ranking_only else "queries"])
