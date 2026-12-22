"""Independent physical accounts, separate from semantic eligibility and action adoption."""
from bisect import bisect_right
from collections import Counter, defaultdict
from functools import lru_cache
import json
import re

from scripts.v14_public_validation import semantic_digest
from scripts.v14_public_prefix import read_public_decision, read_public_file
from tests.bench.v14_computation_process import checked_literal_model_evaluation, digest


def require(condition, message):
    if not condition:
        raise ValueError(message)


def natural(n):
    return type(n) is int and n >= 0


def paired(n):
    return natural(n) and n > 0 and n & (n - 1) == 0


def duration_union(intervals):
    """Measure the union of active intervals of one monotonic clock."""
    end = total = 0
    for start, stop in sorted(intervals):
        require(natural(start) and natural(stop) and start <= stop, "Malformed physical interval")
        total += max(0, stop - max(end, start))
        end = max(end, stop)
    return total


def phases(sample, names):
    rows = sample["phases"]
    require([p["name"] for p in rows] == names and
            all(natural(p[field]) for p in rows for field in ("ns", "allocated")) and
            all(natural(sample[k]) for k in ("start_ns", "stop_ns", "wall_ns", "allocated", "process_peak_bytes")) and
            sample["stop_ns"] - sample["start_ns"] == sample["wall_ns"] == sum(p["ns"] for p in rows) and
            sample["allocated"] == sum(p["allocated"] for p in rows),
            "Physical phases changed their order, overlapped or omitted charged work")
    return {p["name"]: p["ns"] for p in rows}


def literal_bindings(arbitration, cutoff):
    """Derive the output and all five wire digests from the actual voted comparison."""
    bindings = {}
    for key, result in (arbitration.get("literal_comparisons") or {}).items():
        record = arbitration["scientific_questions"][key]
        required = checked_literal_model_evaluation(record)
        require(digest(record) == key and record["before_ref"] == cutoff and required is not None and
                digest({k:v for k,v in result.items() if k not in ("backend", "computation")}) == digest(required),
                "Literal cost lost the frozen hypotheses or an obligatory count")
        expected = []
        proof = result["computation"]
        if result["backend"] == "factor_kernel":
            compiled = proof["compiled"]
            handles = [row["handle"] for row in compiled]
            batch = dict(value=handles[0], target=handles[1], semiring="natural_count",
                         bits=[x["bit"] for x in required["literals"]], weights=[])
            for row, value in zip(compiled, required["compile_inputs"], strict=True):
                expected.append(("compile_bool", value, digest(row["handle"]), row["scope"]))
            expected.append(("count_literals", digest(batch), digest(required["values"]), proof["scope"]))
            expected.extend(("release", digest(dict(value=h)), digest(True), None) for h in handles)
        else:
            require(result["backend"] == "finite_rows" and proof is None, "Unknown literal cost route")
        bindings[cutoff, key, digest(result)] = (expected, digest(required["values"]),
                                                 len(required["domain"]["census"]), len(required["literals"]))
    for key, attempt in arbitration.get("literal_routes", {}).items():
        if attempt["status"] == "delivered":
            continue
        from scripts.v21_literal_routes import check_literal_route
        record = arbitration["scientific_questions"][key]
        expected = checked_literal_model_evaluation(record)
        require(digest(record) == key and record["before_ref"] == cutoff and expected is not None and
                key not in arbitration["literal_comparisons"], "Spurious unscored count")
        check_literal_route(key, cutoff, expected, attempt, None)
        bindings[cutoff, key, digest(attempt)] = attempt
    return bindings


def literal_cost(detail, cutoff, sample, bindings, workers, transactions):
    times = phases(sample, ["generate", "worker", "finite", "verify_and_score", "seal"])
    worker, calls = detail["worker"], detail["calls"]
    require((worker is None) == (not calls) and detail["backend"] in ("finite_rows", "factor_kernel") and
            all(natural(c["elapsed_ns"]) for c in calls) and sum(c["elapsed_ns"] for c in calls) <= times["worker"],
            "Bridge time exceeds the measured factor request")
    work = Counter(bridge_ns=sum(c["elapsed_ns"] for c in calls))
    if worker is not None:
        origin = {k:v for k,v in worker.items() if k != "peak_bytes"}
        require(natural(worker["startup_ns"]) and natural(worker["startup_allocated"]) and
                all(re.fullmatch("[0-9a-f]{64}",worker[k]) for k in ("pin","config_digest")) and
                (worker["peak_bytes"] is None or natural(worker["peak_bytes"])) and
                workers.setdefault(worker["generation"], origin) == origin,
                "Inconsistent startup or process memory for a factor generation")
        if worker["peak_bytes"] is not None:
            work["worker_peak_bytes"] = worker["peak_bytes"]
        last = 0
        for call in calls:
            scope = call["scope"]
            serial = scope["request_id"]
            require(scope["protocol"] == "compute/v2" and scope["snapshot"] == detail["request"] and
                    call["execution_status"] in ("completed","incomplete","unsupported","invalid_input","failed","invalidated"),
                    "A literal batch read another request")
            if serial is None:
                require(call["execution_status"] in ("invalidated","unsupported"), "Missing compute serial")
                continue
            identity = (worker["generation"], serial)
            require(natural(serial) and serial > last and identity not in transactions and
                    scope["evidence_cutoff"] == cutoff and scope["backend_pin"] == worker["pin"] and
                    scope["config_digest"] == worker["config_digest"], "Reused factor transaction or foreign generation")
            transactions.add(identity)
            last = serial
            work[scope["operation"]+"_ns"] += call["elapsed_ns"]
    computed = detail["backend"] == "factor_kernel"
    if "failure" in detail:
        attempt = bindings.get((cutoff, detail["request"], detail["output"]))
        require(computed and detail["trial"] is None and detail["values"] is None and detail["reference"] is None,
                "Failed literal count claimed a price comparison")
        if attempt is None:
            return "unbound", work, None, "no_confirmed_vote"
        require(isinstance(attempt, dict) and attempt["status"] == detail["failure"] and attempt["calls"] == calls,
                "Uncharged or modified literal failure")
        return "unscored", work, None, attempt["status"]
    if "verified" in detail:
        require(detail["verified"] is computed and (computed or not calls),
                "An unverified worker answer or undeclared local substitution entered ranking")
    matched = detail.get("verified") is True or paired(detail["trial"])
    require((detail["reference"] is not None) == matched and
            (not matched or detail["reference"] == detail["values"]) and
            (computed or detail["trial"] is None), "Missing or spurious full literal comparison")
    if computed:
        require([c["scope"]["operation"] for c in calls] ==
                ["compile_bool","compile_bool","count_literals","release","release"] and
                all(c["execution_status"] == "completed" for c in calls[:3]),
                "A delivered factor batch omitted compilation, evaluation or cleanup")
    elif calls:
        failed = next((idx for idx,c in enumerate(calls) if c["execution_status"] != "completed"), None)
        require(failed in (0,1,2) and [c["scope"]["operation"] for c in calls] ==
                ["compile_bool","compile_bool","count_literals"][:failed+1]+["release"]*failed,
                "A fallback dropped failed work or falsely replaced a completed batch")
    binding = bindings.get((cutoff, detail["request"], detail["output"]))
    if binding is None:
        return "unbound", work, None, "no_confirmed_vote"
    expected, values, models, bits = binding
    require(detail["values"] == values and bool(expected) == computed, "Literal cost has a different output")
    work.update(models=models, required_bits=bits, required_measurements=2*bits+1)
    if not computed:
        return ("finite_rows" if "verified" in detail else "fallback"), work, None, "finite_only"
    complete = True
    for call, (op, inp, out, frozen) in zip(calls, expected, strict=True):
        scope = call["scope"]
        if op == "release" and call["execution_status"] != "completed":
            complete = False
            continue
        require(scope["operation"] == op and scope["input_digest"] == inp and call["result"] == out and
                (frozen is None or frozen == scope), "Factor call did not serve the frozen compilation handles")
    comparison = (times["finite"], times["worker"]) if matched and complete else None
    return ("first" if detail["trial"] == 1 else "continued"), work, comparison, (
        None if comparison else "not_paired" if complete else "cleanup_incomplete")


def count_key_pattern(rows, width):
    """Canonical incidence pattern, assigning labels independently in each column."""
    from tests.bench.v14_program_process import key
    labels = [{} for _ in range(width)]
    return semantic_digest([[column.setdefault(value,len(column)+1) for column,value in zip(labels,row,strict=True)]
                            for row in sorted(rows,key=key)])


def count_topology(ordered, layout, encoding):
    """Two partitions of canonical row positions. No values, proofs or zero groups cross frames."""
    def classes(columns):
        result = defaultdict(list)
        for pos,row in enumerate(ordered,1):
            result[tuple(row[i] for i in columns)].append(pos)
        return list(result.values())

    return classes(layout["groups"] + layout["distinct"]), classes(encoding["determinant"])


def count_topology_digest(program, topology):
    return semantic_digest(["count-topology/v1",program,*topology])


def rebound_count_state(proofs, domain, layout, encoding, topology):
    """Apply old positions to the new rows, including every proof for a repeated member."""
    from tests.bench.v14_program_process import key, reconstructed_count_state
    ordered = sorted(proofs,key=key)
    require(topology == count_topology(ordered,layout,encoding),
            "Count topology changed a member, alternative or decoder class")
    supports, entries = topology
    grouped, decoder = defaultdict(list), {}

    def select(positions, columns):
        row = ordered[positions[0]-1]
        return tuple(row[i] for i in columns)

    for positions in supports:
        group, value = select(positions,layout["groups"]), select(positions,layout["distinct"])
        require(group in domain, "Rebound support is outside the current domain")
        grouped[group].append([value, sorted(proofs[ordered[i-1]] for i in positions)])
    for positions in entries:
        decoder[select(positions,encoding["determinant"])] = (select(positions,encoding["residual"]),len(positions))
    classes = sorted(([group,sorted(values,key=key)] for group,values in grouped.items()),key=key)
    state = reconstructed_count_state(proofs,classes,encoding,bound_decoder=decoder)
    return state, {group + (len(grouped.get(group,())),) for group in domain}


def count_frame_proofs(proofs, cutoff):
    # A union of sources for a whole operation could hide one unsupported proof.
    require(all(valid is True and events == [cutoff] for valid,events in proofs),
            "Count topology needs every live proof from the current frame")


def count_rebind_eligibility(status, reusable, change, n, groups):
    check_sources = status == "reused" and n + groups <= 4096
    return check_sources, check_sources and reusable is False and change is None


def checked_count_rebind(detail, body, old, status):
    from tests.bench.v14_program_process import key
    update, search = body["count_update"], detail["key_search"]
    derived = update["derivation"]
    if derived["status"] != "lossless":
        return None
    record = search.get("rebind")
    require(isinstance(record,dict) and all(natural(record.get(k)) for k in ("version","supports","entries","rows")),
            "Missing or malformed count topology record")
    operand, domain = body["inputs"]
    proofs = {tuple(row["values"]):row["witness"] for row in operand["rows"]}
    layout, encoding = body["layout"], derived["layout"]
    check_sources, attempt = count_rebind_eligibility(status,detail["reusable"],update["change"],
                                                       len(proofs),len(domain["rows"]))
    outcome = record.get("status")
    require(outcome in (("rebound","fallback") if attempt else ("built",)),
            "Count topology attempted outside an eligible cross-frame initialization or dropped its result")
    if check_sources:
        for table in (operand,domain,body["output"]):
            count_frame_proofs([(table["completion_valid"],table["completion_sources"]),
                               *((r["valid"],r["sources"]) for r in table["rows"])],body["scope"][1])
    if outcome == "rebound":
        ordered = sorted((r["values"] for r in old["inputs"][0]["rows"]),key=key)
        topology = count_topology(ordered,old["layout"],old["count_update"]["derivation"]["layout"])
        groups = {tuple(row["values"]) for row in domain["rows"]}
        state, values = rebound_count_state(proofs,groups,layout,encoding,topology)
        require(state == update["state_digest"] and values == {tuple(r["values"]) for r in body["output"]["rows"]}
                and update["delivery"]["carried"] == 0 and update["delivery"]["rebuilt"] == len(groups),
                "Rebound count changed a proof, current-domain zero or delivered state")
    else:
        topology = count_topology(sorted(proofs,key=key),layout,encoding)
    program = body["count_method"]["program"]["ref"]
    return dict(version=1,status=outcome,topology=count_topology_digest(program,topology),
                supports=len(topology[0]),entries=len(topology[1]),rows=len(proofs))


def count_key_material(body, cutoff):
    # checked_count_snapshot already regenerated both covers, the program,
    # support and all outputs from this particular operation's full inputs.
    scope, query = body["scope"],body["count_query"]
    request, update = query["request"],body.get("count_update")
    tables = body["inputs"]
    width, rows = len(tables[0]["columns"]),tables[0]["rows"]
    n = len(rows)
    require(len(scope) == 5 and scope == ["visible-frame",cutoff,"components-exact",scope[3],"before"] and
            request["scope"] == scope and type(request["binding"]) is int and request["binding"] == 0 and
            request["slots"] == ["SceneBefore"] and all(x is None for x in request["range"]+query["range"]) and
            all(table["role"] == "observation" for table in tables) and
            body["sources"] == [cutoff] and update and update["evidence_version"] == 4 and
            update.get("count_dependency_version") in (1,2) and update.get("count_synthesis_version") == 2 and
            update["delivery"]["available"] is True and
            update["omitted"] and 2 <= n <= 4096 and width <= 16 and n*width <= 32768,
            "Count key search escaped the complete, bounded, visible-frame operand")
    family = semantic_digest(["count-key-template/v1",scope[0],*scope[2:],request["binding"],request["slots"],
                              request["purpose"],request["program"],request["range"],query["term"],query["range"],
                              body["layout"],[[t["columns"],t["role"]] for t in tables]])
    proofs = {proof for t in [*tables,body["output"]]
              for proof in [t["completion_ref"],*(r["witness"] for r in t["rows"])]}
    return dict(family=family,pattern=count_key_pattern([r["values"] for r in rows],width),
                derivation=update["derivation"],method=body["count_method"]["program"]["ref"],proofs=proofs)


def count_key_transition(current, prior):
    if prior is None:
        return "cold", None
    derived = prior["derivation"]
    require(prior["family"] == current["family"] and derived["status"] == "lossless" and
            prior["proofs"].isdisjoint(current["proofs"]),
            "Count transfer used a different role, rejected key or old frame proof")
    statuses = {derived[k]["status"] for k in ("identity","decoder")}
    require(statuses <= {"covered","no_conflict"}, "Unresolved collision in transferred count key")
    collision = "covered" in statuses
    if prior["pattern"] != current["pattern"]:
        return "changed", collision
    require(current["method"] == prior["method"] and semantic_digest(current["derivation"]) == semantic_digest(derived),
            "Count transfer changed a rederived key, necessity witness or executable program")
    return "reused", collision


class CountKeyHistory:
    """Recover the last visible lossless key at each lookup, including overlapping calls."""

    def __init__(self, version=2):
        self.version = version
        self.publications = [0]
        self.active = {}
        self.changes = defaultdict(list)

    def publish(self, ordinal, publication_start_ns, stop_ns):
        require(natural(ordinal) and ordinal == len(self.publications) and natural(publication_start_ns) and
                natural(stop_ns) and max(stop_ns,self.publications[-1]) <= publication_start_ns,
                "Query publication time precedes completion or an earlier publication")
        self.publications.append(publication_start_ns)

    def check(self, family, previous, previous_ordinal, issued_after, lookup_ns, start_ns, stop_ns):
        require(natural(issued_after) and issued_after+1 < len(self.publications) and natural(lookup_ns) and
                start_ns <= lookup_ns <= stop_ns and
                self.publications[issued_after] <= lookup_ns <= self.publications[issued_after+1],
                "Count key lookup is outside generation or its publication prefix")
        changes = self.changes.get(family,())
        index = bisect_right(changes,issued_after,key=lambda change: change[0])
        latest = changes[index-1] if index and changes[index-1][1] is not None else (None,None)
        require((previous_ordinal is None or natural(previous_ordinal)) and (previous_ordinal,previous) == latest,
                "Count key source is not the latest available publication at lookup")

    def remember(self, family, operation):
        ordinal = len(self.publications)-1
        # Refresh on publication, never on read. Keep an eviction marker so
        # an in-flight call can still identify the entry it actually read.
        if family in self.active:
            del self.active[family]
        elif len(self.active) >= 32:
            oldest = next(iter(self.active))
            del self.active[oldest]
            self.changes[oldest].append((ordinal,None))
        self.active[family] = ordinal
        self.changes[family].append((ordinal,operation))


def checked_count_key_search(detail, body, cutoff, original, seen, sequence, outputs, *, history=None, sample=None):
    search = detail["key_search"]
    bind = history is not None and history.version == 3
    current = count_key_material(body,cutoff)
    previous = search["previous"]
    prior = earlier = old = None
    if previous is not None:
        require(isinstance(previous,str) and previous in seen, "Count template was not timed earlier in this generation")
        old, earlier = original(previous,kinds=("CountDistinct",))
        require(sequence[earlier] < sequence[cutoff], "Count template did not come from an earlier frame")
        prior = count_key_material(old,earlier)
    status, collision = count_key_transition(current,prior)
    expected = dict(version=1,family=current["family"],pattern=current["pattern"],previous=previous,status=status)
    if history is not None:
        start = sample["start_ns"] + sample["phases"][0]["ns"]
        stop = start + sample["phases"][1]["ns"]
        expected.update(version=history.version,previous_ordinal=search.get("previous_ordinal"),
                        issued_after=search.get("issued_after"),lookup_ns=search.get("lookup_ns"))
        history.check(current["family"],previous,expected["previous_ordinal"],expected["issued_after"],
                      expected["lookup_ns"],start,stop)
    if bind:
        expected["rebind"] = checked_count_rebind(detail,body,old,status)
    require(type(search["version"]) is int and search == expected,
            "Incorrect count key transfer status, family or incidence pattern")
    if history is not None and current["derivation"]["status"] == "lossless":
        history.remember(current["family"],detail["operation"])
    return dict(operation=detail["operation"],cutoff=cutoff,previous=previous,previous_cutoff=earlier,status=status,
                family=current["family"],pattern=current["pattern"],method=current["method"],collision=collision,
                previous_consumed=previous is not None and ("count_distinct",earlier,previous) in outputs,
                consumed=("count_distinct",cutoff,detail["operation"]) in outputs,
                **({"rebind":expected["rebind"]} if bind else {}))


def summarize_count_keys(records, sequence):
    """Physical calls, distinct confirmed readers and later-frame use have separate units."""
    first = {}
    followups, collisions = set(), set()
    examples = {}
    summaries = {}
    for status in ("cold","changed","reused"):
        calls = [r for r in records if r["status"] == status]
        stats = dict(calls=len(calls), operations=len({r["operation"] for r in calls}),
                     consumed_operations=len({r["operation"] for r in calls if r["consumed"]}))
        if status != "cold":
            stats.update(collision_calls=sum(r["collision"] for r in calls),
                         constant_calls=sum(not r["collision"] for r in calls),
                         consumed_predecessors=len({r["previous"] for r in calls if r["previous_consumed"]}),
                         both_consumed=len({(r["previous"],r["operation"]) for r in calls
                                            if r["previous_consumed"] and r["consumed"]}),
                         collision_both_consumed=len({(r["previous"],r["operation"]) for r in calls
                                                      if r["collision"] and r["previous_consumed"] and r["consumed"]}))
        summaries[status] = stats
        if status == "reused":
            for row in calls:
                template = row["family"],row["pattern"],row["method"]
                when = sequence[row["cutoff"]]
                examples.setdefault("first_transfer",row)
                if row["collision"]:
                    collisions.add(template)
                if row["consumed"]:
                    examples.setdefault("first_consumed_transfer",row)
                    if template in first and first[template] < when:
                        followups.add(template)
                        examples.setdefault("first_consumed_followup",row)
                first.setdefault(template,when)
    if any("rebind" in row for row in records):
        # A read confirms an immutable operation address. More than one
        # physical call (even via different lanes) can deliver that address.
        topology = {}
        for mode in ("built","rebound","fallback"):
            selected = [r for r in records if (r["rebind"] or {}).get("status") == mode]
            topology[mode] = dict(calls=len(selected),operations=len({r["operation"] for r in selected}),
                                  operations_with_readers=len({r["operation"] for r in selected if r["consumed"]}))
            if mode == "rebound":
                topology[mode].update(collision_calls=sum(r["collision"] for r in selected),
                    both_with_readers=len({(r["previous"],r["operation"]) for r in selected
                                           if r["previous_consumed"] and r["consumed"]}))
                if selected:
                    examples["first_rebound"] = selected[0]
        summaries["topology"] = topology
    return dict(**summaries,transferred_templates=len(first),templates_with_later_consumption=len(followups),
                collision_templates=len(collisions),collision_templates_with_later_consumption=len(collisions & followups),
                **examples)


def decoder_choice(derivation):
    """Expose the verified key and the order used for its one-based deletion proof."""
    family = derivation.get("decoder_family")
    if not family:
        return None
    seed, order = family["seed"], family["order"]
    layout = derivation["layout"]
    entries = derivation["entries"]
    cells = entries * (1 + len(layout["determinant"]) + len(layout["residual"]))
    require(cells <= seed["cells"] and [order[i-1] for i in derivation["decoder"]["selected"]] == layout["determinant"],
            "Decoder search increased its dictionary or changed its proof order")
    return dict(order=order, seed=seed, columns=layout["determinant"], entries=entries, cells=cells,
                selected_smaller=cells < seed["cells"] and derivation["status"] == "lossless")


def decoder_work(derivation, reused):
    """Physical selection alone cannot establish use by a confirmed decision."""
    choice = decoder_choice(derivation)
    if choice is None:
        return {}
    family = derivation["decoder_family"]
    seed, trials, cells = choice["seed"], family["trials"], choice["cells"]
    return dict(decoder_reuses=int(reused), decoder_candidates=0 if reused else len(trials),
                decoder_collisions=0 if reused else sum(t["collision"] is not None for t in trials),
                decoder_limited=int(family["status"] == "work_limit"),
                decoder_smaller=int(cells < seed["cells"]),
                decoder_selected_smaller=int(choice["selected_smaller"]),
                decoder_seed_cells=seed["cells"], decoder_candidate_cells=cells)


def count_cost(detail, body, sample, original, cutoff):
    from tests.bench.v14_program_process import three_join_output_digest
    method = body["count_method"]
    update = body.get("count_update")
    require(body["scope"][1] == cutoff and body["count_query"]["ref"] and
            all(type(detail[k]) is bool for k in ("compiled","reusable")) and
            not (detail["compiled"] and detail["reusable"]), "Foreign count scope or contradictory plan costs")
    operand, domain = body["inputs"]
    n, groups = len(operand["rows"]), len(domain["rows"])
    work = Counter(input_rows=n, domain_rows=groups, output_rows=len(body["output"]["rows"]),
                   output_proofs=len(body["output"]["rows"]) + int(body["output"]["completion_ref"] is not None))
    if method.get("reason") == "missing_completion":
        phases(sample, ["read", "publication", "seal"])
        require(update is None and detail["trial"] is None and detail["reference"] is None and
                not detail["compiled"] and not detail["reusable"], "Unread count claimed a speed comparison")
        return "unread", work, None, "missing_completion"
    names = ["read","generate","plan","stage"] + (["acquire_delta"] if detail["reusable"] else [])
    rebind = (detail.get("key_search") or {}).get("rebind")
    mode = rebind["status"] if rebind else None
    names += ["update","verify_update"] + (["rebind"] if mode in ("rebound","fallback") else [])
    names += ["initialize","materialize"]
    eligible = update is not None and n + groups <= 4096
    require((detail["trial"] is not None) == eligible, "Count trial exceeded its bounded comparison domain")
    matched = paired(detail["trial"])
    if matched:
        names += ["isolation","reference","compare"]
    times = phases(sample, names + ["publication","maintenance","seal"])
    require(detail["reference"] == (three_join_output_digest(body["output"]) if matched else None),
            "Full count reference and delivered witness material differ")
    if update is None:
        return "fallback", work, None, "state_certificate"
    work["compiled"] = int(detail["compiled"])
    if rebind:
        work["topology_"+mode] += 1
        if mode == "rebound":
            work.update(rebound_supports=rebind["supports"], rebound_decoder_entries=rebind["entries"],
                        rebound_input_rows=n)
    work.update(decoder_work(update.get("derivation", {}), (detail.get("key_search") or {}).get("status") == "reused"))
    if matched:
        work.update(reference_full_scans=1, reference_rows_read=n)
    change = update["change"]
    if change is None:
        lane = "rebind" if mode == "rebound" else "initial"
        work.update(support_full_scans=1, support_rows_read=n, affected_groups=groups)
    else:
        lane = "update"
        require(detail["reusable"] and update["before_operation"], "Count delta lacks a reusable predecessor")
        old, prefix = original(update["before_operation"], kinds=("CountDistinct",))
        require(prefix == cutoff and old["count_update"]["snapshot"] == update["before_snapshot"],
                "Timed count updates used a foreign predecessor")
        work.update(support_full_scans=2, support_rows_read=change["inspected"], proof_replacements=change["replacements"])
        if update.get("count_synthesis_version",0) < 2:
            left, right = ({tuple(row["values"]):row["witness"] for row in table["rows"]}
                           for table in (old["inputs"][0], operand))
            changed = {tuple(row[i] for i in body["layout"]["groups"]) for row in left.keys() | right.keys()
                       if left.get(row) != right.get(row)}
            work["affected_groups"] = len(changed)
    if update.get("count_synthesis_version") == 2:
        # Operation verification derived the same partition from both full
        # relations. Every domain key is still inspected on a warm update.
        delta = update["delivery"]
        work["affected_groups"] = delta["rebuilt"] + delta["domain_removed"]
        if change is not None:
            work["prior_output_proofs_checked"] = len(old["output"]["rows"])+1
        work.update(domain_rows_read=groups, rebuilt_group_proofs=delta["rebuilt"], retained_group_proofs=delta["carried"],
                    domain_inserted=delta["domain_inserted"], domain_removed=delta["domain_removed"],
                    domain_proof_replacements=delta["domain_replaced"],
                    input_completion_revisions=int(delta["input_completion_changed"]),
                    domain_completion_revisions=int(delta["domain_completion_changed"]))
        if not delta["available"]:
            return lane, work, None, "withdrawn_output_proof"
        work["sealed_group_rows"] = 2*groups
    if not matched:
        return lane, work, None, "not_paired" if eligible else "reference_size_limit"
    # Same count result and proofs. Exclude the reference and its private
    # scratch setup, include the candidate's synthesis, verification and upkeep.
    candidate = sample["wall_ns"] - times["reference"] - times["isolation"] - times["read"]
    return lane, work, (times["reference"], candidate), None


def join_cost(detail, body, sample, generation, plans):
    times = phases(sample, ["prepare","acquire","choice","publication","seal"])
    fragment, charges = body["fragment"], detail["charges"]
    delivery = fragment["delivery"]
    key = (fragment["scope"], semantic_digest(fragment["dependencies"]))
    account = plans[key]
    require(generation == fragment["generation"] and all(natural(n) for n in charges.values()) and
            charges["lookup_ns"] <= times["prepare"] and
            sum(charges[k+"_ns"] for k in ("direct","alternative","verification","record","reuse")) <= times["choice"],
            "Three-input trial charged nested work twice or changed its process")
    require(delivery["ordinal"] == account["calls"] + 1 and
            (charges["reuse_ns"] == charges["reuse_allocated"] == 0 if delivery["paired"] else
             all(charges[k+u] == 0 for k in ("direct","alternative","verification","record")
                 for u in ("_ns","_allocated"))), "Unpaired three-input request claimed both costs")
    account["calls"] += 1
    account["total"].update(charges)
    work = Counter(input_rows=sum(len(t["rows"]) for t in body["inputs"]), output_rows=len(body["output"]["rows"]),
                   output_proofs=len(body["output"]["rows"])+1, **charges)
    lane = "first" if delivery["ordinal"] == 1 else "continued"
    if not delivery["paired"]:
        return lane, work, None, "not_paired"
    operands = delivery["operands"]
    if operands["direct"]["sha256"] != operands["alternative"]["sha256"]:
        return lane, work, None, "different_output"
    return lane, work, (charges["direct_ns"], sample["wall_ns"] - charges["direct_ns"]), None


def summarize(records):
    intervals = [(p["start_ns"],p["stop_ns"]) for p, *_ in records]
    wall = duration_union(intervals)
    inclusive = sum(p["wall_ns"] for p, *_ in records)
    work, stages, gaps = Counter(), Counter(), Counter()
    pairs = []
    for sample, data, comparison, gap in records:
        stages.update({p["name"]:p["ns"] for p in sample["phases"]})
        work.update({k:v for k,v in data.items() if k != "worker_peak_bytes"})
        if comparison is not None:
            pairs.append(comparison)
        if gap:
            gaps[gap] += 1
    # No extrapolation to unpaired requests, no claim about the total run.
    reference = sum(r for r,_ in pairs)
    candidate = sum(c for _,c in pairs)
    return dict(calls=len(records), active_ns=wall, overlapping_ns=inclusive-wall,
                inclusive_phases_ns=dict(stages), process_peak_bytes=max(p["process_peak_bytes"] for p,*_ in records),
                worker_peak_bytes=max((w["worker_peak_bytes"] for _,w,*_ in records if "worker_peak_bytes" in w), default=None),
                process_allocated_inclusive=sum(p["allocated"] for p,*_ in records),
                work=dict(work), unpaired=dict(gaps), paired_calls=len(pairs),
                paired_reference_ns=reference, paired_candidate_ns=candidate,
                paired_difference_ns=reference-candidate if pairs and wall==inclusive else None)


def checked_query_costs(public, refs, original, actions, sequence, outputs, *, decoder_choices=None):
    """Reconcile every generation against the published rolling commitment.

    Windows use the actual confirmed action index of a before_ref. An interrupted
    request without a confirmed decision remains visible in its own bucket.
    """
    base = public / "learning"
    from tests.bench.v14_program_process import public_read_set

    try:
        raw, _ = read_public_file(public, "learning/session.json")
        version = json.loads(raw).get("query_cost_version", 0)
    except FileNotFoundError:
        version = 0
    require(natural(version) and version <= 1, "Unsupported query cost version")
    if not version and not refs:
        return None
    outstanding = set(outputs)

    @lru_cache(maxsize=4)
    def bindings(cutoff):
        if cutoff not in actions:
            return {}
        decision = read_public_decision(public, actions[cutoff][1]+".json")
        require(decision["before_ref"] == cutoff, "A factor batch switched its decision prefix")
        return literal_bindings(decision["task_arbitration"], cutoff)

    reports = []
    workers, transactions = {}, set()
    for path in sorted((base/"compression").glob("*.json")):
        data = json.loads(path.read_bytes())
        summary = data.get("query_costs")
        if summary is None:
            continue
        receipt = base/"compression-publication"/path.name
        if not receipt.is_file():
            continue
        published = json.loads(receipt.read_bytes())
        generation = summary["generation"]
        calls = refs.pop(generation, {})
        require(semantic_digest(data) == path.stem == published["id"] and published["stored_bytes"] == path.stat().st_size and
                natural(published["elapsed_ns"]) and natural(published["allocated"]) and
                summary["version"] == 1 and calls and natural(summary["calls"]) and
                len(calls) == summary["calls"] and sorted(calls) == list(range(1,len(calls)+1)) and
                all(natural(summary[k]) for k in ("publication_ns", "publication_allocated")),
                "Published query cost ledger lost a generation or an ordinary call")
        root = semantic_digest(["query-cost/v1", generation])
        plans = defaultdict(lambda: dict(calls=0, total=Counter()))
        trials, windows, lanes = defaultdict(set), defaultdict(list), defaultdict(list)
        seen_counts, key_searches = set(), []
        key_version = summary.get("count_key_version",1)
        require(type(key_version) is int and key_version in (1,2,3), "Unknown count key ledger version")
        history = CountKeyHistory(key_version) if key_version >= 2 else None
        all_records, first_gap = [], None
        for ordinal in range(1,len(calls)+1):
            ref, kind = calls[ordinal]
            root = semantic_digest([root,ref])
            packet, cutoff = original(ref)
            sample, detail = packet["sample"], packet["detail"]
            require(packet["version"]==1 and packet["generation"]==generation and packet["ordinal"]==ordinal,
                    "Changed physical query position")
            if history is not None:
                history.publish(packet["ordinal"],packet.get("publication_start_ns"),sample["stop_ns"])
            else:
                require("publication_start_ns" not in packet, "Mixed count key ledger versions")
            family = None
            require("key_search" not in detail or kind == "count_distinct", "Count template used by another operator")
            if kind == "literal_batch":
                lane, work, comparison, gap = literal_cost(detail, cutoff, sample, bindings(cutoff), workers, transactions)
                target = (kind,cutoff,detail["request"],detail["output"])
                if detail["backend"] == "factor_kernel" and "failure" not in detail:
                    family = "literal_batch"
            else:
                operation = detail["operation"]
                target = (kind,cutoff,operation)
                require(isinstance(operation,str) and re.fullmatch("[0-9a-f]{64}",operation),
                        "Invalid physical operation address")
                kinds = ("CountDistinct","CountDistinctUnresolved") if kind=="count_distinct" else ("JoinFragment",)
                body, prefix = original(operation, kinds=kinds)
                require(prefix == cutoff, "Physical query paid for a different public prefix")
                if kind == "count_distinct":
                    source = None
                    if "key_search" in detail:
                        search = checked_count_key_search(detail,body,cutoff,original,seen_counts,sequence,outputs,
                                                          history=history,sample=sample)
                        key_searches.append(search)
                        seen_counts.add(operation)
                        if history is not None and search["status"] == "reused":
                            source = (search["previous_cutoff"], search["previous"], search["method"])
                    lane, work, comparison, gap = count_cost(detail, body, sample, original, cutoff)
                    if "key_search" in detail:
                        work["key_search_"+search["status"]] += 1
                    if decoder_choices and "count_update" in body:
                        key = (cutoff, operation, body["count_method"]["program"]["ref"])
                        if key in decoder_choices:
                            # Multiple physical calls may produce one immutable operation.
                            # Keep non-transfer paths as well, even for a repeated address.
                            decoder_choices[key]["sources"].add(source)
                    if detail["trial"] is not None:
                        family = "count_"+lane
                else:
                    require(kind == "three_join", "Unknown ordinary physical query")
                    lane, work, comparison, gap = join_cost(detail, body, sample, generation, plans)
                if not public_read_set(body["sources"], cutoff, sequence):
                    comparison, gap = None, "unread_source"
            if target in outputs:
                work["consumer_matches"] += 1
                outstanding.discard(target)
            elif kind in ("count_distinct","three_join") and comparison is not None:
                comparison, gap = None, "no_confirmed_count_read" if kind == "count_distinct" else "no_confirmed_join_read"
            if family is not None:
                n = detail["trial"]
                require(natural(n) and n>0 and n not in trials[family], "Repeated physical trial")
                trials[family].add(n)
            index = actions.get(cutoff,(None,None))[0]
            if not index:
                comparison, gap = None, "no_confirmed_action"
            if gap and first_gap is None:
                first_gap = dict(cutoff=cutoff, operation=ref, reason=gap)
            record = sample, work, comparison, gap
            all_records.append(record)
            lanes[kind+"/"+lane].append(record)
            windows[0 if not index else 1+(index-1)//5*5].append(record)
        require(root == summary["root"] and summary["trials"]=={k:len(v) for k,v in trials.items()} and
                all(max(v)==len(v) for v in trials.values()), "Broken ordinary cost chain or skipped trial")
        for row in data["decisions"]:
            if row["consumer"] not in ("three-relation-join/v2", "three-relation-join/v3"):
                continue
            account = plans.pop((row["scope"],row["dependency"]),None)
            require(account is not None and account["calls"]==row["uses"] and
                    dict(account["total"])==row["total"] and generation==data["exact_joins"]["generation"],
                    "Three-input charges differ from cumulative physical decisions")
        require(not plans, "Unpublished three-input payment")
        # Keep family units separate. In particular, a count support scan is
        # not a literal measurement and a bridge duration is not extra work.
        results = []
        for start, window in sorted(windows.items()):
            measurements = summarize(window)
            for key in ("paired_difference_ns", "paired_reference_ns", "paired_candidate_ns"):
                del measurements[key]
            results.append(dict(first_action=start or None,last_action=min(start+4,len(actions)) if start else None,
                                **measurements))
        reports.append(dict(**summary,first_gap=first_gap,windows=results,shared_publication=published,
                            active_ns=duration_union([(p["start_ns"],p["stop_ns"]) for p,*_ in all_records]),
                            lanes={name:summarize(rows) for name,rows in sorted(lanes.items())}))
        if key_searches:
            reports[-1]["count_key_search"] = summarize_count_keys(key_searches,sequence)
    # A memoized direct arm can be executed only inside a compression trial.
    # Do not impute an ordinary cost to that read. Unpublished generations
    # (e.g. interrupted runs) cannot support a cost qualification either.
    if version and not refs:
        require(all(row[0]=="count_distinct" for row in outstanding),
                "Missing a delivered literal or three-input physical measurement")
    return dict(scope="ordinary_operator_calls", generations=reports, worker_startups=list(workers.values()),
                unpriced_outputs=dict(Counter(row[0] for row in outstanding)),
                unpublished_calls=sum(map(len,refs.values())), run_net_ns=None)
