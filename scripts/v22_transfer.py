"""Pre-registered, paired fresh starts from sealed Public300 evidence."""
from collections import Counter
from itertools import zip_longest
from pathlib import Path
from time import time_ns

from scripts.v21_capture_identity import file_digest
from scripts.v21_collect import save
from scripts.v22_forks import read, select
from scripts.v22_receipts import aggregate
from scripts.v22_generated_methods import method_totals
from scripts.v22_revision_study import target_methods, verified_methods
from scripts import v22_window_archive as archive
from scripts.v22_transfer_seal import extract, public_stream
from scripts.v22_transfer_target import prepare_target, run_target, check_case
from tests.bench.v22_transfer_audit import digest, family, require, verify_frozen
from tests.bench.v22_transfer_evidence import collection, recorded_case, terminal, verify_receipt_files
from tests.bench.v22_transfer_receipts import audit_target

ARMS = ("cold", "sealed")


def schedule(games, seed):
    require(games and len({family(g) for g in games}) == len(games), "repeated target family")
    # The same pre-registered schedule can be reconstructed without any
    # outcome or timing. Every job runs the two arms successively, each
    # under a fresh game process and a different solver directory.
    ordered = sorted(games, key=lambda g: digest([seed, g]))
    reverse = int(digest([seed, "order"]), 16) & 1
    return [{"game": g, "arms": list(ARMS[::-1] if (i + reverse) % 2 else ARMS)}
            for i, g in enumerate(ordered)]


def upstream(context, requested, manifest):
    if requested is None:
        home = context.settings.parent/"v22"
        candidates = [p for p in home.glob("*-public300") if (p/"status.json").is_file()
                      and read(p/"status.json").get("complete") is True
                      and read(p/"manifest.json")["verifier"]["commit"] == manifest["verifier"]["commit"]]
        require(candidates, "Specify a complete public300 from this build with --source")
        requested = max(candidates, key=lambda p: read(p/"status.json")["ended_ns"])
    folder = requested.resolve(strict=True)
    output = context.output.resolve()
    require(not output.is_relative_to(folder) and not folder.is_relative_to(output), "nested target and source")
    status, source = read(folder/"status.json"), read(folder/"manifest.json")
    require(status["schema"] == 22 and status["complete"] is True and status["stage"] == source["stage"] == "public300"
            and status["manifest"] == file_digest(folder/"manifest.json")
            and status["started_ns"] < status["ended_ns"] < read(output/"status.json")["started_ns"],
            "unsealed or retrospective public300")
    rows = collection(folder, source, status, manifest)
    require(source["games"] == context.games and source["config"] == context.config,
            "different registered transfer cohort")
    return folder, source["launch"], rows


def check_source(work):
    folder, seal, row, protocol = work
    game = row["game"]
    status = read(folder/"status.json")
    require(read(folder/"checks"/game/"status.json") == row, "changed public300 result")
    path, _ = recorded_case(folder, seal, row, after=status["started_ns"], before=status["ended_ns"])
    # select() checks a live absolute path. Rebase a private view only after
    # verifying the unchanged historical command paths and original records.
    public, ledger = select(folder, seal, dict(row, public=str(path)))
    census = read(folder/"checks/batch"/(game+".json"))
    original = row["original"]
    attempts = original["attempts"]
    paid = terminal(public, original, census, game, seal["budget"])
    receipt = row["receipts"]
    require(public == path and receipt == read(folder/"checks"/game/"receipts/summary.json")
            and receipt["protocol"] == protocol and receipt["partial"] is False
            and receipt["last_prefix"] == ledger.prefix and receipt["game"] == game
            and census["actions"] == receipt["actions"] and census["template"] == seal["agent"],
            "changed original payment or partial audit")
    verify_receipt_files(folder/"checks"/game, seal, receipt)
    methods = verified_methods(receipt, read(folder/"checks"/game/"receipts/steps.json"), ledger.rows)
    return dict(game=game, public=str(public), selected=original["selected"], paid=paid, generated_methods=methods,
                actions=row["receipts"]["actions"], attempts=attempts, original=digest(original),
                prefix=ledger.prefix, commitments=row["receipts"]["commitments"])


def compare(left, right):
    require(left["arm"] == "cold" and right["arm"] == "sealed" and left["game"] == right["game"],
            "foreign target comparison")
    aligned = Counter()
    examples = []
    groups = {"cold": Counter(), "sealed": Counter()}
    increments = Counter()
    reason = None
    for i, (cold, sealed) in enumerate(zip_longest(left["rows"], right["rows"])):
        if cold is None or sealed is None:
            reason = dict(index=i, kind="end")
            break
        require(cold["prefix"] == sealed["prefix"], "wrong predecessor on a paired prefix")
        if cold["command"] != sealed["command"]:
            reason = dict(index=i, step=cold["step"], kind="command", cold=cold["command"],
                          sealed=sealed["command"], prefix=cold["prefix"])
            break
        if cold["after"] != sealed["after"]:
            reason = dict(index=i, step=cold["step"], kind="response", prefix=cold["prefix"],
                          cold=cold["after"], sealed=sealed["after"])
            break
        if cold["command"][0] == 0:
            aligned["resets"] += 1
            continue
        aligned["actions"] += 1
        require(cold["valid"] == sealed["valid"] and cold["step"] == sealed["step"], "misaligned receipt")
        aligned["continuous"] += int(cold["valid"])
        if cold["valid"]:
            for arm, row in (("cold", cold), ("sealed", sealed)):
                groups[arm].update(row.get("counts", {}))
            if "predicted" in cold and "predicted" in sealed:
                aligned["forecast"] += 1
                a, b = [set(map(tuple, row["predicted"])) for row in (cold, sealed)]
                u, v = [set(map(tuple, row["correct"])) for row in (cold, sealed)]
                require(u <= a and v <= b and u & b == v & a and cold["changed"] == sealed["changed"],
                        "different truth for one shared receipt")
                increments.update(added_correct=len(v-u), lost_correct=len(u-v),
                                  added_wrong=len((b-a)-v), removed_wrong=len((a-b)-u))
            if sealed.get("groups"):
                examples.append(dict(step=cold["step"], before=cold["prefix"], command=cold["command"],
                                     signatures=[cold["decision"], sealed["decision"]], usage=sealed["groups"]))
    return dict(game=left["game"], aligned=aligned, first_difference=reason, same_prefix=groups,
                usage=examples, forecast_change=increments, unmatched={s["arm"]: s["counts"]["actions"] - aligned["actions"]
                                           for s in (left, right)})


def launch_pair(work):
    jobs, bundle, seal = work
    results = []
    ended = seal
    for job in jobs:
        game, arm = job["game"], job["arm"]
        require(file_digest(job["packet"]) == job["checksum"]
                and file_digest(job["agent"]) == job["seal"]["agent"]
                and read(job["agent"].with_name("launch.json")) == job["seal"],
                "post-registration target change")
        print("opening", game, arm, flush=True)
        status = run_target(job, bundle)
        check = job["checks"]/game
        launched = read(check/"diagnostic.command.json")
        require(ended < launched["start_ns"] < launched["end_ns"] and launched["returncode"] == 0,
                "target started early or out of order")
        _, ended = recorded_case(job["cases"].parent, job["seal"], status, arm=arm, after=ended)
        results.append(dict(game=game, arm=arm, status=file_digest(check/"target.json"),
                            review=status["review"], census=status["census"],
                            command=file_digest(check/"diagnostic.command.json")))
    return results


def recheck(job, pin):
    game, arm = job["game"], job["arm"]
    directory = job["checks"]/game
    require(pin["game"] == game and pin["arm"] == arm
            and file_digest(directory/"target.json") == pin["status"]
            and file_digest(directory/"transfer.json") == pin["review"]
            and file_digest(directory/"census.json") == pin["census"]
            and file_digest(directory/"diagnostic.command.json") == pin["command"],
            "changed target result")
    status = read(directory/"target.json")
    public = check_case(job, status)
    archive.verify(directory, job["seal"], status)
    audit = audit_target(public, game, job["packet"], job["checksum"])
    census = read(directory/"census.json")
    require(digest(audit) == digest(read(directory/"transfer.json")) and audit["arm"] == arm
            and status["receipts"] == read(directory/"receipts"/"summary.json")
            and census["template"] == job["seal"]["agent"] and census["state"] == audit["terminal"]
            and census["actions"] == audit["counts"]["actions"] == status["receipts"]["actions"],
            "changed receipt summary")
    verify_receipt_files(directory, job["seal"], status["receipts"])
    attempts = status["original"]["attempts"]
    paid = terminal(public, status["original"], census, game, job["seal"]["budget"])
    # Raw command receipts may include a discarded transport attempt.
    audit["generated_methods"] = target_methods(public, directory, status["receipts"])
    audit["charges"] = dict(charged_actions=paid, earlier_actions=paid-audit["counts"]["actions"],
                            resets=sum(a["resets"] for a in attempts), attempts=len(attempts))
    audit["official"] = {k: census[k] for k in ("state", "levels", "target_levels", "win", "scorecard_sha256")}
    return audit


def review_pair(work):
    jobs, chain, directory, window = work
    require(len(chain) == len(jobs) == 2, "incomplete pair")
    audits = {j["arm"]: recheck(j, pin) for j, pin in zip(jobs, chain, strict=True)}
    game = jobs[0]["game"]
    paired = compare(audits["cold"], audits["sealed"])
    details = {}
    for arm in ARMS:
        study = audits[arm]
        actions = [r for r in study["rows"] if r["command"][0]]
        require([r["step"] for r in actions] == list(range(1, len(actions)+1)), "lost target action")
        windows = []
        for start in range(0, len(actions), window):
            batch = actions[start:start+window]
            counts = sum((Counter(r.get("counts", {})) for r in batch), Counter())
            windows.append(dict(start=start+1, end=start+len(batch), tail=len(batch)<window,
                                continuous=sum(bool(r["valid"]) for r in batch), counts=counts))
        by_action = {}
        for action in range(1, 8):
            items = [r for r in actions if r["command"][0] == action]
            by_action[action] = dict(actions=len(items), continuous=sum(bool(r["valid"]) for r in items),
                                     counts=sum((Counter(r.get("counts", {})) for r in items), Counter()))
        reasons = Counter(reason for r in actions for reason in r.get("reasons", []))
        details[arm] = {k: v for k, v in study.items() if k != "rows"}
        details[arm].update(windows=windows, by_action=by_action, reasons=reasons)
    from scripts.v22_transfer_effects import verify_transfer
    effects = verify_transfer(directory.parent, game, {arm: study["rows"] for arm, study in audits.items()}, window)
    result = dict(game=game, order=[j["arm"] for j in jobs], comparison=paired, targets=details,
                  transfer_effects=effects)
    save(directory/(game+".json"), result)
    return result


def summarize(rows, launch, root):
    require(len(rows) == len(launch["games"]) and {r["game"] for r in rows} == set(launch["games"]),
            "incomplete transfer cohort")
    result = dict(planned_per_arm=launch["budget"]*len(rows), games=len(rows), arms={}, order={})
    measured = "v22_transfer_effects.py" in launch.get("verifier", {}).get("scripts", {})
    require(all(("transfer_effects" in row) == measured for row in rows), "incomplete transfer effect review")
    if measured:
        from scripts.v22_transfer_effects import transfer_batch
        require(all(row["game"] == row["transfer_effects"]["game"] for row in rows), "swapped transfer cohort")
        result["transfer_effects"] = transfer_batch([row["transfer_effects"] for row in rows])
    for arm in ARMS:
        cases = [r["targets"][arm] for r in rows]
        require(all(row["game"] == case["game"] for row, case in zip(rows, cases, strict=True)),
                "different target game")
        receipts = []
        for case in cases:
            summary = read(root/arm/"checks"/case["game"]/"receipts"/"summary.json")
            # Balance each signed case before adding counters. Otherwise one
            # game's missing rejection can be hidden by an unrelated repeat.
            evidence = Counter(case["counts"])
            paid = case["charges"]
            require(summary["game"] == case["game"]
                    and evidence["actions"] == summary["actions"] == paid["charged_actions"]-paid["earlier_actions"]
                    and evidence["correct"] + evidence["wrong"] == evidence["added"]
                    and evidence["groups"] == evidence["exact"] + evidence["failed"] + evidence["unknown"]
                    and 0 <= evidence["continuation_questions"] <= evidence["trials"],
                    "unbalanced target payments")
            for label in ("game", "level"):
                side = Counter(case["providers"][label])
                trials = evidence["trials"] - (evidence["continuation_questions"] if label == "game" else 0)
                require(all(type(n) is int and n >= 0 for n in side.values())
                        and side["queries"] == side["misbinding_rejected"] == side["empty_rejected"] == trials
                        and side["used"] == side["failed"]+side["exact"] == side["shared"]+side["exclusive"],
                        "unbalanced prior or ablation")
            action_keys = summary["by_action"]
            summary["by_action"] = {int(k): v for k, v in action_keys.items()}
            receipts.append(summary)
        totals = aggregate(receipts)
        if any(s.get("protocol", 0) >= 57 for s in receipts):
            require(all("generated_methods" in c for c in cases), "incomplete target method coverage")
            totals["generated_methods"] = method_totals({c["game"]: [c["generated_methods"]] for c in cases})
        counts = sum((Counter(r["counts"]) for r in cases), Counter())
        costs = sum((Counter(r["charges"]) for r in cases), Counter())
        providers = {key: sum((Counter(r["providers"][key]) for r in cases), Counter())
                     for key in ("game", "level")}
        for side in providers.values():
            for key in ("queries", "misbinding_rejected", "empty_rejected", "withheld", "applicable", "used",
                        "exact", "failed", "unknown", "exclusive", "shared", "added", "correct", "wrong"):
                side.setdefault(key, 0)
            side["evidence"] = ("compared" if side["used"] else "unsettled" if side["unknown"]
                                else "no_use" if side["queries"] else "no_opportunity")
        if arm == "cold":
            require(not (counts["groups"] or counts["added"] or counts["proposed"]), "nonempty cold run")
        result["arms"][arm] = dict(counts=counts, costs=costs, providers=providers, solver=totals,
                                  wins=sum(c["official"]["win"] for c in cases),
                                  reasons=sum((Counter(c["reasons"]) for c in cases), Counter()))
        if archive.report_name(launch) == archive.ARCHIVE:
            published = [read(root/arm/"checks"/case["game"]/"target.json") for case in cases]
            result["arms"][arm]["window_archives"] = archive.summary(published)
        cohort = [r for r in rows if r["order"][0] == arm]
        result["order"][arm+"_first"] = dict(games=len(cohort), **{
            a: dict(actions=sum(r["targets"][a]["counts"]["actions"] for r in cohort),
                    peak=sum(r["targets"][a]["peak"] for r in cohort),
                    wins=sum(r["targets"][a]["official"]["win"] for r in cohort))
            for a in ARMS})
    result["aligned"] = sum((Counter(r["comparison"]["aligned"]) for r in rows), Counter())
    result["forecast_change"] = sum((Counter(r["comparison"]["forecast_change"]) for r in rows), Counter())
    result["divergence"] = Counter((r["comparison"]["first_difference"] or {}).get("kind", "none") for r in rows)
    result["unmatched"] = {a: sum(r["comparison"]["unmatched"][a] for r in rows) for a in ARMS}
    result["order_balance"] = abs(result["order"]["cold_first"]["games"]-result["order"]["sealed_first"]["games"])
    require(result["order_balance"] <= 1 and all(result["unmatched"][a] + result["aligned"]["actions"]
            == result["arms"][a]["counts"]["actions"] for a in ARMS), "wrong order or shared-prefix accounting")
    return result


def verify_plan(plan, root, jobs, manifest, official):
    spec = manifest["config"]["stages"]
    launch = manifest["launch"]
    require(plan["schedule"] == schedule(launch["games"], spec["bootstrap_seed"])
            and plan["source"] == official
            and plan["target_sha"] == file_digest(root/"manifest.json")
            and plan["horizon"] == spec["transfer"] == launch["budget"]
            and plan["publication"]["sealed_ns"] < plan["signed_ns"]
            and plan["profiles"] == {g: {a: job["seal"] for a, job in row.items()} for g, row in jobs.items()},
            "changed assignment, population or budget")
    for game in launch["games"]:
        arms = jobs[game]
        require(set(arms) == set(ARMS), "missing assignment")
        for arm in ARMS:
            job = arms[arm]
            expected = plan["publication"]["packets"][game][arm]
            template = root/arm/"profiles"/game/job["agent"].name
            packet = root/"sources"/(game+"-"+arm+".json")
            require(job["agent"] == template and job["packet"] == packet and job["game"] == game
                    and job["arm"] == arm and job["checksum"] == expected == file_digest(packet)
                    and job["cases"] == root/arm/"captures" and job["checks"] == root/arm/"checks"
                    and read(template.with_name("launch.json")) == job["seal"]
                    == dict(launch, agent=file_digest(template), transfer=dict(arm=arm, library=expected)),
                    "changed solver, shifted source packet, or reused target directory")


def execute(context, requested):
    from scripts.v22_acceptance import collectors
    out = context.output
    manifest = read(out/"manifest.json")
    games, launch = context.games, manifest["launch"]
    spec = context.config["stages"]
    require(manifest["stage"] == "transfer" and launch["games"] == games and not manifest["verifier"]["dirty"]
            and spec["transfer"] == launch["budget"] and len(games) == 25,
            "missing bounded transfer preflight")
    folder, source, rows = upstream(context, requested, manifest)
    upstream_pin = dict(path=str(folder), status=file_digest(folder/"status.json"),
                        manifest=file_digest(folder/"manifest.json"), launch=digest(source), rows=digest(rows))
    order = schedule(games, spec["bootstrap_seed"])
    save(out/"enrollment.json", dict(source=upstream_pin, schedule=order, horizon=launch["budget"]))

    with collectors(context.jobs) as pool:
        receipts = list(pool.map(check_source, [(folder, source, r, context.config["solver_protocol"]) for r in rows], chunksize=1))
    save(out/"upstream.json", receipts)
    verified = dict(upstream_pin, receipts=file_digest(out/"upstream.json"))
    paths = {r["game"]: Path(r["public"]) for r in receipts}

    def stream(game):
        return public_stream(game, paths[game])

    publication, review = extract(out/"sources", games, games, stream, context.runtime)
    require(review["source"]["actions"] == sum(r["actions"] for r in receipts),
            "source rows do not match the selected paid receipts")
    jobs = {game: {arm: prepare_target(out, game, arm, publication, launch) for arm in ARMS}
            for game in games}
    plan = dict(schedule=order, source=verified, publication=publication, horizon=launch["budget"],
                target_sha=file_digest(out/"manifest.json"),
                profiles={g: {a: job["seal"] for a, job in row.items()} for g, row in jobs.items()},
                signed_ns=time_ns())
    save(out/"schedule.json", plan)
    pin = file_digest(out/"schedule.json")
    verify_plan(read(out/"schedule.json"), out, jobs, manifest, verified)
    verify_frozen(out/"sources", publication, games, games)
    pairs = [[jobs[entry["game"]][a] for a in entry["arms"]] for entry in order]
    chains = []
    # Use bounded waves. A protocol failure prevents later dispatches.
    with collectors(context.jobs) as pool:
        for begin in range(0, len(pairs), context.jobs):
            wave = pairs[begin:begin+context.jobs]
            work = [(pair, context.bundle, plan["signed_ns"]) for pair in wave]
            chains.extend(pool.map(launch_pair, work, chunksize=1))
            save(out/"payments.json", dict(schedule=pin, pairs=chains))
    require(read(out/"payments.json") == dict(schedule=pin, pairs=chains)
            and file_digest(out/"schedule.json") == pin and file_digest(out/"upstream.json") == verified["receipts"]
            and file_digest(folder/"status.json") == upstream_pin["status"]
            and upstream(context, folder, manifest)[1:] == (source, rows), "changed upstream or launch order")
    verify_plan(read(out/"schedule.json"), out, jobs, manifest, verified)
    verify_frozen(out/"sources", publication, games, games, read=stream)
    review_dir = out/"pairs"
    review_dir.mkdir()
    with collectors(context.jobs) as pool:
        work = [(pair, chain, review_dir, spec["diagnosis"]) for pair, chain in zip(pairs, chains, strict=True)]
        checked = list(pool.map(review_pair, work, chunksize=1))
    report = summarize(checked, launch, out)
    report["source_generated_methods"] = method_totals({r["game"]: [r["generated_methods"]] for r in receipts})
    report.update(schedule=pin, payments=file_digest(out/"payments.json"), source=review,
                  pairs={g: file_digest(review_dir/(g+".json")) for g in games})
    save(out/"summary.json", report)
    return dict(games=len(games), source=str(folder), source_actions=review["source"]["actions"],
                summary="summary.json", digest=file_digest(out/"summary.json"),
                window_archives={a: report["arms"][a]["window_archives"] for a in ARMS}, arms={
                    a: dict(planned_actions=report["planned_per_arm"],
                            actual=report["arms"][a]["costs"]["charged_actions"],
                            selected=report["arms"][a]["counts"]["actions"],
                            wins=report["arms"][a]["wins"]) for a in ARMS},
                paired=report["aligned"], unmatched=report["unmatched"], forecast_change=report["forecast_change"],
                usage=report["arms"]["sealed"]["providers"])
