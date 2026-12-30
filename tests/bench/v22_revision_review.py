"""Reconstruct archived revision trials from the original multiple-frame receipts."""
from collections import Counter
import gzip
import json
from pathlib import Path

from scripts.v21_capture_identity import file_digest
from scripts.v22_finite_capabilities import FiniteAudit
from scripts.v22_generated_methods import MethodReview, method_totals
from scripts.v22_generated_reads import GeneratedReadAudit
from scripts.v22_method_clients import clients
from scripts.v22_operational import digest, require
from scripts.v22_revision_links import RevisionLinks
from scripts.v22_revision_schedules import review_schedules
from scripts.v22_revision_study import check_renamed, independent_ablation, verify_tickets
from tests.bench.v21_common_online import classify
from tests.bench.v22_task_cut import archive


ISSUE = ("clients_ns", "clients_bytes", "schedule_ns", "schedule_bytes",
         "freeze_ns", "freeze_bytes", "withdrawal_ns")
SETTLE = ("settle_ns", "settle_bytes", "client_payment_ns", "client_payment_bytes",
          "recovery_ns", "recovery_bytes", "requests", "bridge_ns")
# Process-level counters are only available in the sealed report.
REPORTED = {"sent", "received", "restore_ns", "independent_settlement_ns"}


def meter(work, row, fields):
    require(all(type(row.get(k)) is int and row[k] >= 0 for k in fields), "invalid observed method cost")
    work.update({k: row[k] for k in fields})


def lifetimes(review):
    delayed = review.library.delayed
    refs = {e for t in review.active.values() if review.version >= 4 or t["method"] or t.get("sensors") for e in t["events"]}
    refs.update(e for t in delayed.gaps.values() for e in t["events"])
    return dict(snapshots=len(refs), pixels=sum(len(delayed.history[e][1]) for e in refs), pending=len(delayed.gaps))


def audit_case(game, source, trace, version, *, strict_regions=True, strict_projection=True, strict_availability=True):
    """Recover both the live and the ancestor-deleted branch at the first real use."""
    review, renamed = MethodReview(version), MethodReview(version)
    links, finite = RevisionLinks(), FiniteAudit()
    reads = GeneratedReadAudit(strict_regions=strict_regions, strict_projection=strict_projection,
                               strict_availability=strict_availability)
    work, rows = Counter(), []
    before = prior = shadow = None
    blocked, fresh, seen = set(), set(), set()
    withdrawal = dict(republished={}, reapplied={})
    peak = dict(snapshots=0, pixels=0, pending=0)
    for i, item in enumerate(archive(game, source)):
        event, cmd = digest([source, i]), item["action"]
        data = dict(game_id=game, guid=source) | item["response"]
        if not cmd[0]:
            reads.reset()
            prior, before = data, event
            continue
        entry = next(trace, None)
        require(entry and entry["event"] == event and cmd[0] in prior["available_actions"],
                "out-of-order, invalid or missing paid method trial")
        issue, answer = entry["issue"], entry["closed"]
        plan, ticket = issue["plan"], issue["ticket"]
        frame, frames = prior["frame"][-1], data["frame"]
        operands = clients(ticket, before, cmd, frame, bounded=version >= 5)
        require(plan == review.forecast(i, before, cmd, frame, *operands),
                "pre-action projection uses foreign data")
        work.update(review_schedules(seen, review, plan, issue["schedules"]))
        for label, key, level in (("initial", "initial", 1), ("descendant", "withdrawal", 2)):
            if label in withdrawal:
                require(issue[key] is None, "repeated ablation")
                continue
            branch = independent_ablation(review, plan, issue[key], minimum=level, inputs=(frame, *operands))
            if branch:
                withdrawal[label] = dict(issue[key], sequence=i, prefix=before)
                if level == 1:
                    shadow = branch
                    blocked.update(issue[key]["disabled"])
                    require(issue["other"] and issue["other"]["seal"] == issue[key]["after"],
                            "wrong alternative ticket")
        expected = shadow.forecast(i, before, cmd, frame, *operands) if shadow else None
        require(issue["other"] == expected, "altered projected rule after withdrawal")
        action = dict(id=cmd[0])
        if cmd[0] == 6:
            action.update(x=cmd[1], y=cmd[2])
        raw = dict(event_id=event, before_ref=before, sequence=i, action=action)
        boundary = classify(prior, raw, data)
        require(boundary == answer["boundary"], "different payment boundary")
        check, paid = answer["check"], answer["receipt"]
        verify_tickets(ticket, check, raw, prior, data, boundary, reads, finite)
        continuous = boundary == "continuous"
        args = (i, before, event, event, cmd, frame, frames, continuous)
        actual = review.verify(*args, plan, paid, ticket, check)
        require(digest(entry["checked"]) == digest(actual), "changed independent revision result")
        rows.append(actual)
        links.note(review, plan, paid)
        check_renamed(renamed, i, cmd, prior, data, continuous, ticket, check, plan, paid)
        if version >= 2:
            live = lifetimes(review)
            require(live == answer["retained"], "unbound or unaccounted retained evidence")
            peak = {k: max(peak[k], v) for k, v in live.items()}
        else:
            require("retained" not in answer, "shifted historical method protocol")
        if shadow:
            other = answer["alternative"]
            require(other is not None, "missing ancestor-deletion receipt")
            shadow.verify(*args, expected, other, ticket, check)
            for use in other["uses"]:
                require(use["method"] not in blocked, "revived a withdrawn rule")
                if use["method"] in fresh and use["status"] != "unknown":
                    work["after_rebuild"] += len(use["members"])
                    work["rebuilt_" + use["status"]] += len(use["members"])
                    withdrawal["reapplied"].setdefault(use["status"], dict(use, sequence=i, event=event))
            old = {review.library.methods[t]["definition"] for t in blocked}
            for p in other["publications"]:
                if p["definition"] in old:
                    require(p["id"] not in blocked and event in p["support"], "reused old authorization")
                    fresh.add(p["id"])
                    withdrawal["republished"].setdefault(p["id"], dict(p, sequence=i))
        else:
            require(answer["alternative"] is None, "unrequested extra method payment")
        meter(work, issue, ISSUE)
        meter(work, answer["paid"], SETTLE)
        work.update(windows=len(frames), renamed_checks=1)
        prior, before = data, event
    witnesses = links.finish()
    work.update(initial_ablations=int("initial" in withdrawal), ablations=int("descendant" in withdrawal),
                rebuilt=len(fresh), after_cross_purpose=witnesses["after_cross_purpose"])
    chain = dict(witnesses, withdrawal=withdrawal)
    if version >= 2:
        chain["peak"] = peak
    return rows, work, chain


def legacy_argument(parser, *, flag="--legacy-source"):
    parser.add_argument(flag, nargs=2, metavar=("COMMIT", "REPORT_SHA256"),
                        help="Original pre-availability build and separately recorded report.json SHA256")


def standalone_regions(directory, legacy=None):
    if legacy is None:
        return True
    from scripts.v22_phase_contract import availability_at, contract_at
    require(not (directory.parent/"manifest.json").is_file(), "cannot override a signed trial's producer")
    commit, seal = legacy
    require(file_digest(directory/"report.json") == seal, "different independent historical receipt")
    strict = contract_at(commit)
    require(not strict or not availability_at(commit), "new producer supplied for legacy evidence")
    return strict


def review_revisions(directory, pop, build, *, strict_regions=True, strict_projection=True, strict_availability=True,
                     legacy=None):
    frozen, ledger, links = (directory/name for name in ("frozen.json", "review.jsonl.gz", "lineages.json"))
    path = directory/"report.json"
    contents = path.read_bytes()
    if legacy is not None:
        from hashlib import sha256
        require(strict_regions is True and strict_projection is True and strict_availability is True
                and sha256(contents).hexdigest() == legacy[1],
                "inconsistent independent historical source")
        strict_regions = standalone_regions(directory, legacy)
        from scripts.v22_phase_contract import projection_at
        strict_projection = strict_regions and projection_at(legacy[0])
        strict_availability = False
    report = json.loads(contents)
    version = report.get("method_protocol", 2 if "peak" in report else 1)
    require(file_digest(frozen) == report["seal"] and file_digest(ledger) == report["trace"]
            and file_digest(links) == report["lineages"], "substituted method trial sources")
    registration = json.loads(frozen.read_bytes())
    # The supplied file cannot decide how strictly it should be checked.
    # Formal studies bind the reader to their independently verified producer.
    from scripts.v22_phase_contract import verify_version
    verify_version(registration, strict_regions)
    registration.pop("phase_region_version", None)
    verify_version(registration, strict_projection, field="phase_projection_version")
    registration.pop("phase_projection_version", None)
    verify_version(registration, strict_availability, field="phase_availability_version")
    registration.pop("phase_availability_version", None)
    if "method_protocol" in report:
        require(type(version) is int and version == registration.pop("method_protocol") and version in (3, 4, 5, 6, 7, 8),
                "wrong projection-discovery protocol")
    cmd = registration.pop("command")
    require(Path(cmd[0]).is_absolute() and Path(cmd[0]).name == "julia"
            and cmd[1:] == ["--startup-file=no", "--project="+str(build/"julia/TddESCat"),
                           "-O0", str(build/"scripts/v22_revision_trials.jl")]
            and registration == dict(captures=pop["captures"], source=pop["archive"],
                scope="paid_receipts_only", answers="all_public_windows_after_issue",
                clients=["generated_reads", "capability"], reset_per_capture=True, authority="pure_calculation",
                early_withdrawal="first_use", ancestor_withdrawal="first_descendant", schedules="first_issue_per_shape"),
            "changed case membership, source timing, scope or authority")
    proof = json.loads(links.read_bytes())
    require(sorted(proof) == sorted(report["costs"]) == sorted(pop["captures"]), "unregistered method cases")
    results, expenses = {}, Counter()
    with gzip.open(ledger, "rt", encoding="utf-8") as stream:
        trace = map(json.loads, stream)
        for game, source in sorted(pop["captures"].items()):
            rows, work, chain = audit_case(game, source, trace, version, strict_regions=strict_regions,
                                           strict_projection=strict_projection, strict_availability=strict_availability)
            require(len(rows) == 50 and digest(proof[game]) == digest(chain),
                    "different trial horizon, actual consumption or generation")
            charges = report["costs"][game]
            require(all(type(v) is int and v > 0 for v in charges.values())
                    and {k: v for k, v in charges.items() if k not in REPORTED} == dict(+work)
                    and REPORTED <= charges.keys(), "inconsistent method computation or costs")
            results[game] = rows
            expenses.update(charges)
        require(next(trace, None) is None, "additional method trial")
    if version >= 2:
        require(report["peak"] == {k: max(v["peak"][k] for v in proof.values())
                                    for k in ("snapshots", "pixels", "pending")}, "wrong evidence peak")
    metrics = method_totals(results)
    total = metrics["totals"]
    require(digest(report["metrics"]) == digest(metrics) and report["total_cost"] == expenses
            and report["scope"] == "paid_receipts_only" and report["automatic_promotion"] is False
            and report["without_macros"] == "closed_set_of_observed_rules" and len(results) == 25
            and total["payments"] == 1250 and all(total[k] > 0 for k in
                ("published", "used", "unseen", "revised", "successor", "cross_purpose"))
            and all(expenses[k] > 0 for k in ("ablations", "requests", "rebuilt", "after_rebuild", "after_cross_purpose"))
            and expenses["schedules"] == 9*expenses["schedule_programs"] > 0, "missing independent method result")
    return dict(totals=total, ablations=expenses["ablations"], report=file_digest(path),
                after_cross_purpose=expenses["after_cross_purpose"], after_rebuild=expenses["after_rebuild"],
                schedules=expenses["schedules"], scope=report["scope"], control=False)
