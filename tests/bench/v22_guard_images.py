"""Audit numeric guard rebuilds. PYTHONPATH=python/src python -m tests.bench.v22_guard_images
PUBLIC OLD NEW [OLD NEW ...] for ordered prefixes, --scope PUBLIC OLD NEW for one scope fit,
--contrasts PUBLIC OLD NEW ROUNDS for scoped readout revisions, --seeds PUBLIC OLD NEW ROUNDS
for a work-preserving refit, or --signed PUBLIC EVENT for one dispatch.
"""

from collections import Counter
from functools import lru_cache
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
from statistics import median
import sys

from scripts.check_v13_process import check_dispatch_seal, check_receipt_command
from scripts.v14_public_prefix import (
    check_event_names,
    checked_source_epoch,
    confirmed_public_response,
    read_public_file,
)
from scripts.v22_health import History, identity, require
from scripts.v22_step_readings import boundary


PREFIX = "numeric_guard_image_"
COSTS = ("bytes", "heap_growth", "time", "gctime", "compile_time")
FIELDS = ("opportunities", "builds", "reuses", "incomplete", "invalid_base", "rows", "evaluations_saved")


def read_receipt(public, ref):
    event = json.loads(read_public_file(public, f"events/{ref}.json")[0])
    require(event["event_id"] == ref, "different receipt")
    check_event_names(event)
    command = json.loads(read_public_file(public, f"commands/{event['command_ref']}.json")[0])
    check_receipt_command(command, event, event["version_refs"]["game"])
    return event, confirmed_public_response(public, event, command)


def read_prefix(public, name, digest):
    """Independently bind the benchmark to its settled receipt and verified source."""
    ref = name.removesuffix("-settled.json")
    event, current = read_receipt(public, ref)
    prior, previous = read_receipt(public, event["before_ref"])
    raw = read_public_file(public, f"grounding/{ref}.json")[0]
    path, pointer = checked_source_epoch(public, event, raw)
    require(path.name == name and digest == pointer["manifest"], "different source")
    raw = read_public_file(public, f"predictions/{event['command_ref']}.json")[0]
    require(event["dispatch"]["prediction_sha256"] == sha256(raw).hexdigest(), "changed frozen prediction")
    ticket = json.loads(raw)
    require(prior["sequence"] + 1 == event["sequence"] and ticket["action"] == event["action"] and
            boundary(event, previous, current, ticket) == "continuous", "incomparable prefix")
    return event


def checked_counts(values, label):
    require(values.keys() <= set(FIELDS) and all(type(n) is int and n >= 0 for n in values.values()),
            f"invalid guard counters at {label}")
    c = Counter(values)
    done = c["builds"] + c["reuses"]
    require(done + c["incomplete"] + c["invalid_base"] == c["opportunities"] and
            c["evaluations_saved"] <= c["rows"] and (not done or "evaluations_saved" in values),
            f"inconsistent guard counts at {label}")
    return c


def accounting(meters, tables):
    total = Counter()
    for i, (meter, table) in enumerate(zip(meters, tables, strict=True), 1):
        values = {k.removeprefix(PREFIX): v for k, v in meter.items() if k.startswith(PREFIX)}
        c = checked_counts(values, f"table {i}")
        require(i == table["i"] and c["opportunities"] <= table["guards"] and
                c["rows"] == (c["builds"] + c["reuses"]) * table["rows"],
                f"inconsistent guard counts at table {i}")
        total.update(c)
    return {field: total[field] for field in FIELDS}


def compare_sample(old, new):
    """Reject a wrong source, queue, proof, read order, first error or unrelated cost change."""
    for key in ("name", "digest"):
        require(old[key] == new[key], f"different {key}")
    identity = old["identity"] | {"measurement": new["identity"]["measurement"]}
    require(identity == new["identity"] and identity != old["identity"], "unmatched builds")
    left, right = old["proof"], new["proof"]
    tables = right["tables"]
    for i, (a, b) in enumerate(zip(left["tables"], tables, strict=True), 1):
        require(a == b, f"changed semantics or qualification at table {i}")
    seal = sha256("".join(t["scoped_digest"] for t in tables).encode()).hexdigest()
    require(left == right and right["checkpoints"] == seal, "changed source, order or revision")
    for r in right["revisions"]:
        require(1 <= r["i"] <= len(tables) and r["parent"] == tables[r["i"] - 1]["scoped_digest"]
                and r["first_event"] != r["second_event"] and r["conflict"] != r["repaired"],
                "unbound or self-confirming revision")
    for i, (a, b) in enumerate(zip(old["meters"], new["meters"], strict=True), 1):
        require(a == {k: v for k, v in b.items() if not k.startswith(PREFIX)},
                f"unrelated work changed at table {i}")
    counts = accounting(new["meters"], tables)
    before, after = old["trial"], new["trial"]
    for trial in (before, after):
        require(all(isfinite(trial[k]) for k in COSTS) and trial["tables"] == len(tables)
                and trial["guards"] == sum(t["guards"] for t in tables)
                and trial["answers"] == sum(t["guards"] * t["rows"] for t in tables)
                and trial["guards"] == sum(right[k] for k in ("old_absent", "old_partial", "old_complete")),
                "missing or inconsistent sample")
    logical = [{k: v for k, v in sample.items() if k not in (*COSTS, "images", "peak_bytes")}
               for sample in (before, after)]
    require(logical[0] == logical[1] and before["images"] - after["images"] == counts["reuses"],
            "logical results or verified storage savings differ")
    # A refit can decline a partial parent before calling a batched producer.
    require(counts["opportunities"] <= before["images"] <= before["guards"], "unknown fresh source")
    counts["outside_batch"] = before["images"] - counts["opportunities"]
    counts["prior_copies"] = before["guards"] - before["images"]
    return counts


def measure(old, new, refit, rounds):
    trials = []
    for i in range(rounds + 1):
        name = f"trial-{i}-{str(refit).lower()}.json"
        pair = [json.loads((folder / name).read_text()) for folder in (old, new)]
        counts = compare_sample(*pair)
        for record in pair:
            sample = record["trial"]
            require(sample["round"] == i and sample["refit"] is refit, "duplicate or mislabeled measurement")
        if not i:
            warm = pair
            original = counts
            continue
        for record, first in zip(pair, warm, strict=True):
            require(all(record[k] == first[k] for k in ("name", "digest", "identity", "meters"))
                    and record["proof"] == first["proof"] | {"revisions": []},
                    f"non-reproducible run {i}")
        trials.append([record["trial"] for record in pair])
    proof = warm[0]["proof"]
    metrics = {k: [median(s[k] for s in series) for series in zip(*trials, strict=True)] for k in COSTS}
    metrics["images"] = [r["trial"]["images"] for r in warm]
    return dict(refit=refit, rounds=rounds, counts=original, medians=metrics,
                rows=warm[0]["trial"]["answers"], guards=warm[0]["trial"]["guards"],
                qualified=sum(t["qualified"] for t in proof["tables"]), checkpoints=proof["checkpoints"],
                history=proof["history"], revisions=len(proof["revisions"]),
                old_events=proof["old_events"], old_absent=proof["old_absent"], old_partial=proof["old_partial"])


def review(public, folders, rounds=4):
    require(len(folders) >= 2 and len(folders) % 2 == 0 and rounds >= 1, "missing paired run")
    histories = {}
    previous = None
    rows = []
    for old, new in zip(folders[::2], folders[1::2], strict=True):
        require(not any((d / "first-error.json").exists() for d in (old, new)), "recorded guard error")
        warm = [json.loads((d / "trial-0-false.json").read_text()) for d in (old, new)]
        source = warm[0]
        event = read_prefix(public, source["name"], source["digest"])
        for folder, record in zip((old, new), warm, strict=True):
            other = json.loads((folder / "trial-0-true.json").read_text())
            require(all(record[k] == other[k] for k in ("name", "digest", "identity", "proof")),
                    "different refit input")
        scope = (event["version_refs"]["game"], event["intervention_group"], event["action"]["id"],
                 [r["identity"] for r in warm])
        if rows:
            require(event["before_ref"] == rows[-1]["event"] and scope == previous, "changed context or gap")
        previous = scope
        results = [measure(old, new, refit, rounds) for refit in (False, True)]
        for result in results:
            if not result["counts"]["opportunities"]:
                continue
            for k in ("heap_growth", "time", "bytes"):
                history = histories.setdefault(f"{result['refit']}-{k}", History(5))
                before, after = result["medians"][k]
                history.update(event["sequence"], after <= before)
        rows.append(dict(event=event["event_id"], manifest=source["digest"], results=results))
    return dict(scope=previous, samples=rows, trends={k: v.read() for k, v in histories.items()},
                online_control=None, online_prediction=None)


def scope_sample(before, after):
    """A later observation may have split a shared image. Compare each final port directly."""
    require(before["run"] == after["run"] and before["work"] == after["work"], "different scope work")
    counters = {k: v for k, v in after["counters"].items() if not k.startswith(PREFIX)}
    require(before["counters"] == counters, "other scope work changed")
    counts = {k.removeprefix(PREFIX): v for k, v in after["counters"].items() if k.startswith(PREFIX)}
    activity = checked_counts(counts, "scope")
    require(all(isfinite(t[k]) for t in (before, after) for k in COSTS), "invalid scope costs")
    summary = Counter()
    hasher = sha256()
    for i, (a, b) in enumerate(zip(before["signature"], after["signature"], strict=True), 1):
        require(a["id"] == b["id"], f"rule {i} changed")
        hasher.update(json.dumps((a, b), sort_keys=True).encode())
        summary["rules"] += 1
        for x, y in zip(a["effects"], b["effects"], strict=True):
            require(x | {"images": y["images"]} == y, f"changed scope at rule {i} port {x['slot']}")
            require(all(0 <= port["images"] <= port["claims"] for port in (x, y)), "invalid image count")
            summary.update({k: x[k] for k in ("claims", "queue", "answers", "qualified")})
            summary.update(ports=1, images_before=x["images"], images_after=y["images"])
    require(summary["ports"] > 0, "no numeric scope")
    # A shared column can later split into several shared branches. Compare
    # actual storage separately from the number of initial reuses.
    require(summary["images_before"] <= summary["images_after"] or activity["reuses"],
            "scope savings without corresponding sharing")
    return dict(counts=counts, summary=summary, seal=hasher.hexdigest(), counters=counters)


def review_scope(public, old, new, rounds=4):
    before, after = (json.loads((p / "identity.json").read_text()) for p in (old, new))
    require(before | {"measurement": after["measurement"]} == after and before != after,
            "different scope input or unchanged build")
    read_prefix(public, before["ref"] + "-settled.json", before["digest"])
    samples = []
    work_by_round = []
    first = None
    for index in range(1, rounds + 1):
        a, b = (json.loads((p / f"scope-{index}.json").read_text()) for p in (old, new))
        require(a["run"] == index and a["work"] == before["work"], "mislabeled scope")
        summary = scope_sample(a, b)
        # The first full pass may populate the trial-frame cache. Each
        # pair must do identical work, including cold reads and later hits.
        work_by_round.append(summary.pop("counters"))
        require(first is None or first == summary, f"unstable scope in round {index}")
        first = summary
        samples.append((a, b))
    require(samples, "missing scope samples")
    medians = {k: [median(s[k] for s in series) for series in zip(*samples, strict=True)] for k in COSTS}
    return dict(source=before, candidate=after["measurement"], rounds=rounds,
                work_by_round=work_by_round, medians=medians, online_control=None, online_prediction=None, **first)


# Scope refits also use an incremental contrast index. It has a different
# intervention from guard-image sharing. Require the same storage, queue,
# work on unrelated stages and all scoped checkpoint digests on both arms.
CONTRAST = {"contrast_rows_indexed", "contrast_fields_indexed", "contrast_revision_fields",
            "contrast_revision_probes", "contrast_revision_columns"}


def contrast_sample(before, after, index):
    require(before["run"] == after["run"] == index and before["work"] == after["work"],
            f"mislabeled contrast round {index}")
    a, b = before["counters"], after["counters"]
    require("contrast_rows_indexed" in a and not (set(a) & (CONTRAST-{"contrast_rows_indexed"}))
            and CONTRAST <= b.keys(), "incomplete contrast comparison")
    for c in (a, b):
        require(all(type(c[k]) is int and c[k] >= 0 for k in CONTRAST & c.keys()), "invalid contrast counts")
    require({k: v for k, v in a.items() if k not in CONTRAST} ==
            {k: v for k, v in b.items() if k not in CONTRAST}, "unrelated work changed in contrast replay")
    require(b["contrast_revision_columns"] <= b["contrast_revision_fields"]
            and b["contrast_rows_indexed"] <= a["contrast_rows_indexed"], "impossible contrast work")
    require(all(type(t[k]) in (int, float) and isfinite(t[k]) and (k == "heap_growth" or t[k] >= 0)
                for t in (before, after) for k in (*COSTS, "peak_bytes")), "invalid contrast costs")
    totals = Counter()
    for i, (left, right) in enumerate(zip(before["signature"], after["signature"], strict=True), 1):
        require(left["id"] == right["id"], f"contrast rule {i} changed")
        totals["rules"] += 1
        for x, y in zip(left["effects"], right["effects"], strict=True):
            require(x == y and x["scoped_digest"] and x["readings"], f"changed contrast rule {i} slot {x['slot']}")
            require(0 <= x["qualified"] <= x["claims"] and 0 <= x["images"] <= x["claims"],
                    "invalid contrast qualifications")
            totals.update({k: x[k] for k in ("claims", "queue", "images", "answers", "qualified")})
            totals["ports"] += 1
    require(totals["ports"] and totals["answers"], "empty contrast refit")
    return dict(summary=dict(totals), seal=identity(before["signature"]),
                old_rows=a["contrast_rows_indexed"], revised={k: b[k] for k in sorted(CONTRAST)})


def verify_scope_origin(public, original, label):
    raw = read_public_file(public, f"learning/{original['name']}/batch.json")[0]
    require(sha256(raw).hexdigest() == original["raw_batch"]
            and json.loads(raw)["inputs"][-1][1] == original["ref"], f"unbound {label} job")
    read_prefix(public, original["ref"]+"-settled.json", original["digest"])


def review_contrasts(public, old, new, rounds):
    original, revised = (json.loads((folder/"identity.json").read_bytes()) for folder in (old, new))
    require(type(rounds) is int and rounds >= 1 and
            original | {k: revised[k] for k in ("measurement", "relevance")} == revised
            and original["relevance"] != revised["relevance"], "different contrast input or unchanged build")
    verify_scope_origin(public, original, "contrast")
    measures, first = [], None
    for i in range(1, rounds+1):
        pair = [json.loads((folder/f"scope-{i}.json").read_bytes()) for folder in (old, new)]
        require(pair[0]["work"] == original["work"], "changed refit budget")
        summary = contrast_sample(*pair, i)
        require(first is None or first == summary, f"unstable contrast refit {i}")
        first = summary
        measures.append([{k: v[k] for k in (*COSTS, "peak_bytes")} for v in pair])
    medians = {k: [median(s[k] for s in side) for side in zip(*measures, strict=True)]
               for k in (*COSTS, "peak_bytes")}
    return dict(source=original, candidate=revised, rounds=rounds, medians=medians, measures=measures,
                online_prediction=None, online_control=None, **first)


def review_seeds(public, old, new, rounds):
    """Only the measurement implementation and physical costs may change.

    Training-frame caches can warm across rounds. Require equal actual work
    within each pair, including the small warm-up, and one full result seal.
    """
    original, revised = (json.loads((folder/"identity.json").read_bytes()) for folder in (old, new))
    require(type(rounds) is int and rounds > 0 and type(original["work"]) is int and original["work"] >= 0
            and {"gap", "batch", "julia", "driver", "relevance", "measurement"} <= original.keys()
            and original["measurement"] != revised["measurement"] and
            identity(original | {"measurement": revised["measurement"]}) == identity(revised),
            "different seed replay or unchanged build")
    verify_scope_origin(public, original, "seed")
    measures, work = [], []
    seal = None
    costs = (*COSTS, "peak_bytes")
    for index in range(rounds+1):
        pair = [json.loads((p/f"scope-{index}.json").read_bytes()) for p in (old, new)]
        for record in pair:
            require(type(record["run"]) is int and record["run"] == index
                    and type(record["work"]) is int and record["work"] == original["work"]
                    and all(type(record[k]) in (int, float) and isfinite(record[k])
                            and (k == "heap_growth" or record[k] >= 0) for k in costs),
                    f"invalid seed budget or cost at round {index}")
        a, b = pair
        require(identity({k: v for k, v in a.items() if k not in costs}) ==
                identity({k: v for k, v in b.items() if k not in costs}),
                f"changed guard work or scope at round {index}")
        counters = a["counters"]
        require(all(type(n) is int and n >= 0 for n in counters.values())
                and {"numeric_refit_singletons_requested", "numeric_refit_singletons_scheduled",
                     "numeric_cover_proof_opportunities", "numeric_cover_guard_visits"} <= counters.keys()
                and counters["numeric_refit_singletons_requested"] >= counters["numeric_refit_singletons_scheduled"]
                and counters["numeric_cover_proof_opportunities"] >= counters["numeric_cover_guard_visits"],
                "invalid guard work")
        checked_counts({k.removeprefix(PREFIX): v for k, v in counters.items() if k.startswith(PREFIX)}, "refit")
        if not index:
            continue
        current = identity(a["signature"])
        require(seal is None or current == seal, f"non-reproducible seed replay {index}")
        seal = current
        measures.append([{k: record[k] for k in costs} for record in pair])
        work.append(counters)
    totals = Counter()
    keys = ("claims", "queue", "images", "answers", "qualified")
    for rule in a["signature"]:
        totals["rules"] += 1
        for port in rule["effects"]:
            require(rule["id"] and port["scoped_digest"] and port["readings"]
                    and type(port["slot"]) is int and port["slot"] > 0
                    and all(type(port[k]) is int and port[k] >= 0 for k in keys)
                    and max(port["qualified"], port["images"]) <= port["claims"], "unverified seed result")
            totals.update({k: port[k] for k in keys})
            totals["ports"] += 1
    require(totals["ports"] and totals["answers"], "no seed result")
    medians = {k: [median(s[k] for s in side) for side in zip(*measures, strict=True)] for k in costs}
    return dict(source=original, candidate=revised, rounds=rounds, summary=dict(totals), seal=seal,
                work_by_round=work, medians=medians, measures=measures, online_prediction=None, online_control=None)


def check_users(pairs, proof, observed, seen, *, exclusions=None, deferred=frozenset()):
    require(proof["queries"], "unconsumed guard")
    result = Counter()
    rejected = set()
    first_error = None
    for ref in proof["queries"]:
        q, v = pairs[ref]
        require(ref not in seen and q["query_ref"] == v["query_ref"] == ref and
                q["numeric_scope"] == proof["scope"] and q["expression"] == proof["expression"]
                and v["event"] == proof["event"], "unrelated or duplicate guard use")
        seen.add(ref)
        if ref in deferred:
            require(type(observed) is type(q["value"]) is type(v["actual"]) is type(v["raw_value"]) is int
                    and v["raw_value"] == v["actual"] == observed and v["observable"] is True
                    and v["raw_effect"] is (observed == q["value"]) and v["independent"] is False
                    and v["agreement"] == v["status"] == "unknown" and v["joint_status"] in ("unresolved", "refuted")
                    and ((q["guard"] == "proven" and q["holds"] is True and v["applicability"] == "applicable")
                         or (q["guard"] == "disproven" and q["holds"] is False and q["semantics"] == "total"
                             and v["applicability"] == "inapplicable")), "invalid dependent scalar settlement")
            result["dependent_unknown" if q["holds"] else "exclusion_unknown"] += 1
            continue
        if not v["observable"] or observed is None:
            result["unobserved"] += 1
            continue
        require(v["actual"] == observed, "guard receipt disagrees with public frame")
        if q["guard"] == "disproven" and q["holds"] is False and q.get("semantics") == "total" and q["value"] is not None:
            # The signed exclusion has its own polarity even if a positive
            # alias uses exactly the same scalar expression and public frame.
            same = q["value"] == observed
            expected = "refuted" if same else "supported"
            require(type(observed) is type(q["value"]) is type(v["raw_value"]) is type(v["actual"]) is int
                    and observed == v["raw_value"] and v["raw_effect"] is same
                    and v["agreement"] == v["status"] == expected and v["applicability"] == "inapplicable",
                    "invalid negative guard settlement")
            if expected == "refuted" and exclusions is not None:
                exclusions.add(ref)
            result["exclusion_" + expected] += 1
        elif q["guard"] != "proven" or q["holds"] is not True or q["value"] is None:
            result["unqualified"] += 1
        elif v.get("status") == "unknown":
            raise ValueError("missing independent evidence of a dependent guard")
        elif q["value"] == observed:
            result["confirmed"] += 1
        else:
            result["refuted"] += 1
            rejected.add(ref)
            if first_error is None:
                first_error = dict(ref=ref, projected=q["value"], observed=observed)
    return result, first_error, rejected


def revision_links(event, revisions, pairs, seen, rejected, *, exclusions=frozenset()):
    """Link actual counterexamples to their own version, independent of any later re-use."""
    changes = []
    linked = set()
    require(rejected.isdisjoint(exclusions) and rejected | exclusions <= seen, "mixed guard obligations")
    for row in revisions:
        refs = [ref for ref in row["refuted_queries"] if ref in seen]
        if not refs:
            continue
        require(row["event_ref"] == event and set(refs) <= rejected | exclusions and not linked.intersection(refs)
                and len(set(refs)) == len(refs), "unrelated or repeated guard refutation")
        parent, child = row["parent_meaning"], row["replacement_meaning"]
        require(identity(parent) == row["parent_semantics"] and identity(child) == row["replacement_semantics"],
                "changed guard revision meaning")
        old, new = ({identity(term) for col in side["numeric"] for term in col} for side in (parent, child))
        examples = Counter()
        for ref in refs:
            q, verdict = pairs[ref]
            term = identity(q["expression"])
            require(verdict["event"] == event and verdict["status"] == "refuted"
                    and q["definition_version"] == row["withdrawn"] and q["semantic_digest"] == row["parent_semantics"]
                    and term in old, "guard revision lost the rejected parent")
            if ref in rejected:
                examples[term] += 1
        linked.update(refs)
        refs = [ref for ref in refs if ref in rejected]
        if not refs:
            continue
        # A term that remains in any other column has not provably disappeared.
        absent = examples.keys() - new
        changes.append(dict(first=refs[0], parent=row["withdrawn"], replacement=row["replacement"],
                            before=row["parent_semantics"], after=row["replacement_semantics"],
                            continuous=row["domain_continuous"], linked=len(refs), expressions=len(examples),
                            absent=len(absent), absent_queries=sum(examples[t] for t in absent),
                            all_removed=len(old - new), all_added=len(new - old)))
    result = dict(linked=len(rejected & linked), pending=len(rejected - linked), changes=changes)
    if exclusions:
        result.update(exclusion_links=sorted(exclusions & linked), exclusion_pending=sorted(exclusions - linked))
    return result


def review_signed(public, ref):
    """Attribute only proofs carried by the issued ports in their own dispatch."""
    from scripts.v14_public_prefix import (
        checked_payment_seal, committed_action_verdicts, inspect_ledger_work, read_public_check,
        read_public_decision_and_prediction,
    )
    from scripts.v18_numeric_cover import checked_numeric_covers
    from scripts.v18_numeric_dispatch import NumericDispatchAudit
    from tests.bench.v14_numeric_process import ComponentIndex, components, scoped_read

    def read(path):
        return json.loads(read_public_file(public, path)[0])

    @lru_cache(maxsize=64)
    def receipt(key):
        return read_receipt(public, key)

    @lru_cache(maxsize=8)
    def check_at(key):
        packet, _ = receipt(key)
        inspect_ledger_work(public, packet, work[key], committed=True)
        return read(f"checks/{packet['command_ref']}.json")

    name = ref + "-settled.json"
    head = read(f"learning/cognitive-journal/{name}")["manifest"]
    event = read_prefix(public, name, head)
    work = committed_action_verdicts(public, head)
    session = read("learning/session.json")
    filename = event["command_ref"] + ".json"
    check_dispatch_seal(public, event, read(f"commands/{filename}"), receipt(event["before_ref"]))
    ledger = inspect_ledger_work(public, event, work[ref], committed=True)
    decision, prediction = read_public_decision_and_prediction(public, filename)
    checked_payment_seal(public, session, decision, event, ledger["decision_sha256"], ledger["check_sha256"])
    dispatch = NumericDispatchAudit(public, head, {})
    proofs = checked_numeric_covers(decision, prediction, event, receipt, check_at,
        version=session["numeric_guard_cover_version"], dispatch=dispatch, numeric_history=session["numeric_history_version"])
    settlement = read_public_check(public, filename, revision_headers=True)
    require(settlement["event_ref"] == ref, "different guard settlement")
    checks = settlement["effect_query_checks"]
    pairs = {q["query_ref"]: (q, v) for q, v in zip(decision["effect_declarations"], checks, strict=True)}
    require(len(pairs) == len(checks), "duplicate question")
    from scripts.v22_joint_settlement import pending_quantity_refs
    deferred = pending_quantity_refs(public, event, decision["effect_declarations"], {k: v for k, (_, v) in pairs.items()},
                                     receipt(event["before_ref"])[1], receipt(ref)[1],
                                     {q for proof in proofs for q in proof["queries"]}, ticket=prediction)
    frame = receipt(ref)[1]["frame"][-1]
    groups = ComponentIndex(components(frame))
    observed = {}
    seen, rejected, exclusions = set(), set(), set()
    report = []
    for proof in proofs:
        scope = prediction["predicted_values"]["numeric-scope-" + proof["scope"]]
        if proof["scope"] not in observed:
            observed[proof["scope"]] = scoped_read(scope, frame, groups)[0]
        actual = observed[proof["scope"]]
        counts, first_error, errors = check_users(pairs, proof, actual, seen, exclusions=exclusions, deferred=deferred)
        rejected.update(errors)
        report.append(dict(scope=proof["scope"], instance=scope["instance"], actual=actual,
                           sources=proof["training"], anchor=proof["anchor"], negatives=proof["negatives"],
                           first=proof["question"], expression=proof["expression"], counts=counts,
                           first_error=first_error))
    outcomes = Counter(next(iter(r["counts"])) if len(r["counts"]) == 1 else "mixed" for r in report)
    revisions = revision_links(ref, settlement.get("revisions", []), pairs, seen, rejected, exclusions=exclusions)
    return dict(event=ref, action=event["action"], ledger=ledger, proof_uses=report, consumers=len(seen),
                revisions=revisions,
                proof_outcomes=outcomes, audit=dispatch.report(), added_control=None, added_prediction=None)


if __name__ == "__main__":
    if sys.argv[1] == "--signed":
        result = review_signed(Path(sys.argv[2]), sys.argv[3])
    elif sys.argv[1] == "--contrasts":
        result = review_contrasts(*map(Path, sys.argv[2:5]), int(sys.argv[5]))
    elif sys.argv[1] == "--seeds":
        result = review_seeds(*map(Path, sys.argv[2:5]), int(sys.argv[5]))
    elif sys.argv[1] == "--scope":
        result = review_scope(*map(Path, sys.argv[2:]))
    else:
        result = review(Path(sys.argv[1]), list(map(Path, sys.argv[2:])))
    print(json.dumps(result, sort_keys=True, indent=2))
