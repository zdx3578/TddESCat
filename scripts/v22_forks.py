"""Prospective paired public HTTP queries. The solver has no access to the answers."""
from collections import Counter, defaultdict
from contextlib import ExitStack
import gzip
from hashlib import sha256
from importlib.metadata import version
import json
from math import ceil
from pathlib import Path
from random import Random
from time import time_ns

import requests

from scripts.v14_public_prefix import ordered_event_paths, public_blob
from scripts.v21_capture_identity import file_digest
from scripts.v21_collect import save
from scripts.v22_receipts import binding, observation, digest
from tests.bench.v21_issued_http import CONFIG, SERVER, normalize, official
from tests.bench.v21_quotient_live import grid_to_screen
from tests.bench.v21_unseen_protocol import Issue, RESET, canonical, require, validate_reply


def timeline(public, game):
    prefix = digest([game])
    history = []
    prior = None
    n = 0
    for path in ordered_event_paths(public):
        event = json.loads(path.read_bytes())
        full = json.loads(public_blob(public, event["response_blob"]))
        require(event["completion"] == "confirmed" and game == full["game_id"], "different public attempt")
        cmd = tuple(binding(event["action"]))
        if cmd != RESET:
            n += 1
            require(grid_to_screen(cmd, prior) == cmd, "original screen basis changed")
        issue = Issue(n, cmd, {})
        reply = observation(full)
        header, frames = normalize(full, list(cmd), game)
        prior = validate_reply(dict(header, frame=frames), issue, prior)
        history.append(dict(step=n, action=cmd, event=event["event_id"], prefix=prefix, response=reply,
                            command=event["command_ref"], decision=(event.get("dispatch") or {}).get("decision_sha256")))
        prefix = digest([prefix, cmd, reply])
    require(history and history[0]["action"] == RESET, "missing opening reset")
    return history


def fixtures(game, history, plans):
    index = {r["command"]: i for i, r in enumerate(history)}
    require(len(index) == len(history) and len({p["id"] for p in plans}) == len(plans), "duplicate command or plan")
    pairs = defaultdict(list)
    for p in plans:
        i = index[p["command"]]
        r = history[i]
        require(i and r["decision"] == p["decision_sha256"] and r["step"] == p["step"] and
                r["prefix"] == p["prefix"] and history[i-1]["event"] == p["before"] and
                list(r["action"]) == p["selected"] != p["alternative"] and p["horizon"] == "endpoint",
                "plan consumed a different command, receipt or prefix")
        initial = history[i-1]["response"]["frame"][-1]
        points = set()
        require(p["goals"] and p["reasons"] and p["suppliers"], "empty obligation")
        for x, y, old, new in p["goals"]:
            require(x >= 0 and y >= 0 and initial[y][x] == old != new and (x, y) not in points,
                    "stale or repeated goal")
            points.add((x, y))
        for x, y, old in p["holds"]:
            require(x >= 0 and y >= 0 and initial[y][x] == old and (x, y) not in points, "unlicensed hold")
            points.add((x, y))
        if 7 in (p["selected"][0], p["alternative"][0]):
            require(p["excluded"] == "isolated", "unisolated control")
            continue
        require(not p["excluded"] and 1 <= p["alternative"][0] <= 6, "excluded eligible pair")
        pairs[i, tuple(p["alternative"])].append(p)
    for (i, alternative), tasks in pairs.items():
        yield dict(game=game, index=i, step=history[i]["step"], prefix=history[i]["prefix"],
                   selected=list(history[i]["action"]), alternative=list(alternative), tasks=tasks)


def route(game, card, guid, command):
    action, x, y = command
    body = dict(game_id=game)
    if not action:
        body["card_id"] = card
    if guid is not None:
        body["guid"] = guid
    if action == 6:
        body.update(x=x, y=y)
    return "/api/cmd/"+("ACTION"+str(action) if action else "RESET"), body


def capture_arm(base, game, prefix, command, dest, seal):
    """No resubmission on uncertain receipt. Each arm gets its own scorecard and GUID."""
    with requests.Session() as session, gzip.open(dest, "xb", compresslevel=2) as stream:
        session.trust_env = False
        def submit(path, body):
            line = dict(request=body, path=path, seal=seal, started_ns=time_ns())
            stream.write(canonical(line)+b"\n")
            stream.flush()
            result = session.post(base+path, json=body, timeout=(15, 60), allow_redirects=False)
            stream.write(canonical(dict(body=result.content.decode("utf-8"), status=result.status_code,
                                        sha256=sha256(result.content).hexdigest(), received_ns=time_ns()))+b"\n")
            stream.flush()
            require(result.status_code == 200, "failed physical request")
            return result.json()
        card = submit("/api/scorecard/open", {})["card_id"]
        guid = prior = None
        try:
            for i in range(len(prefix)+int(command is not None)):
                historical = i < len(prefix)
                cmd = prefix[i]["action"] if historical else tuple(command)
                if cmd != RESET:
                    require(prior and prior.current[0] == "NOT_FINISHED" and grid_to_screen(cmd, prior) == cmd,
                            "out-of-domain command")
                data = submit(*route(game, card, guid, cmd))
                require(data["guid"] and guid in (None, data["guid"]), "changed public instance")
                guid = data["guid"]
                header, frames = normalize(data, list(cmd), game)
                actual = observation(data)
                prior = validate_reply(dict(header, frame=frames), Issue(i, cmd, {}), prior)
                if historical and canonical(actual) != canonical(prefix[i]["response"]):
                    break
        finally:
            submit("/api/scorecard/close", dict(card_id=card))


def read_arm(game, prefix, command, dest, seal):
    """Re-read request and raw response bytes; no in-memory verdict or selected outcome as input."""
    with gzip.open(dest, "rb") as stream:
        def take(path, body):
            request, receipt = json.loads(next(stream)), json.loads(next(stream))
            require(request["seal"] == seal and request["path"] == path and canonical(request["request"]) == canonical(body)
                    and receipt["status"] == 200 and sha256(receipt["body"].encode()).hexdigest() == receipt["sha256"],
                    "missing seal, crossed arm or altered raw response")
            return json.loads(receipt["body"])
        card = take("/api/scorecard/open", {})["card_id"]
        prior = guid = response = None
        result = dict(verified=0, sha256=file_digest(dest), card=card)
        for i in range(len(prefix)+int(command is not None)):
            old = i < len(prefix)
            cmd = prefix[i]["action"] if old else tuple(command)
            if cmd != RESET:
                require(prior.current[0] == "NOT_FINISHED" and grid_to_screen(cmd, prior) == cmd, "illegal branch")
            raw = take(*route(game, card, guid, cmd))
            require(raw["game_id"] == game and raw["guid"] and guid in (None, raw["guid"]), "misbound arm")
            guid = raw["guid"]
            header, frames = normalize(raw, list(cmd), game)
            value = observation(raw)
            prior = validate_reply(dict(header, frame=frames), Issue(i, cmd, {}), prior)
            if not old:
                result.update(status="aligned" if prior.aligned else "boundary", receipt=digest(value))
                response = value
            elif canonical(value) != canonical(prefix[i]["response"]):
                fields = [k for k, v in value.items() if canonical(v) != canonical(prefix[i]["response"][k])]
                result.update(status="divergent", first=i, fields=fields)
                break
            else:
                result["verified"] += 1
        result["guid"] = guid
        take("/api/scorecard/close", dict(card_id=card))
        require(not stream.read(1), "duplicate exchange")
        if command is None and result["verified"] == len(prefix):
            result["status"] = "prefix_only"
        return result, response


def effect(plan, reply):
    last = reply["frame"][-1]
    changes = [last[y][x] == new for x, y, old, new in plan["goals"]]
    steady = [last[y][x] == old for x, y, old in plan["holds"]]
    return dict(hit=all(changes) and all(steady), changes=changes, holds=steady)


def outcomes(item, arms, replies):
    require(arms["selected"]["guid"] != arms["alternative"]["guid"] and
            arms["selected"]["card"] != arms["alternative"]["card"], "reused treatment environment")
    aligned = all(r["status"] == "aligned" for r in arms.values())
    pairs = []
    for p in item["tasks"]:
        case = dict(game=item["game"], step=item["step"], plan=p, verdict="incomparable")
        if aligned:
            case["effects"] = {k: effect(p, reply) for k, reply in replies.items()}
            left, right = (case["effects"][k]["hit"] for k in ("selected", "alternative"))
            case["verdict"] = ("both" if right else "selected_only") if left else (
                               "alternative_only" if right else "neither")
        pairs.append(case)
    return pairs


def compare(bundle, output, game, history, plans):
    items = list(fixtures(game, history, plans))
    output.mkdir(exist_ok=False, parents=True)
    save(output/"scheduled.json", items)
    seal = file_digest(output/"scheduled.json")
    record = dict(seal=seal, game=game, servers=dict(config=file_digest(CONFIG), code=file_digest(SERVER)),
                  sdk={pkg: version(pkg) for pkg in ("arc-agi", "arcengine")}, cases=[], arms=[],
                  excluded=[p for p in plans if p["excluded"]])
    save(output/"start.json", record)
    if not items:
        save(output/"summary.json", record)
        return record
    with ExitStack() as stack:
        services = {}
        for name in ("selected", "alternative"):
            root = output/name
            root.mkdir()
            services[name] = stack.enter_context(official(bundle, root))
        for i, task in enumerate(items):
            prefix = history[:task["index"]]
            labels, replies = {}, {}
            for name, base in services.items():
                require(file_digest(output/"scheduled.json") == seal, "plan changed during collection")
                wire = output/name/(str(i)+".jsonl.gz")
                capture_arm(base, game, prefix, task[name], wire, seal)
                labels[name], replies[name] = read_arm(game, prefix, task[name], wire, seal)
            record["cases"].extend(outcomes(task, labels, replies))
            record["arms"].append(dict(index=i, selected_reproduced=replies["selected"] ==
                                       history[task["index"]]["response"], evidence=labels))
            save(output/"progress.json", record)
    require(len(record["cases"])+len(record["excluded"]) == len(plans), "dropped comparisons")
    save(output/"summary.json", record)
    return record


def intervals(cases, seed, repeats):
    """Cluster bootstrap by complete game, with replacement and all dependent pairs intact."""
    counts = Counter(c["verdict"] for c in cases)
    groups = defaultdict(Counter)
    for c in cases:
        if c["verdict"] != "incomparable":
            groups[c["game"]][c["verdict"]] += 1
    by_game = [(r["selected_only"]-r["alternative_only"], r["both"], sum(r.values()))
               for _, r in sorted(groups.items())]
    n = len(by_game)
    total = sum(row[2] for row in by_game)
    result = dict(counts=counts, games=n, comparable=total, delta=None, joint=None, interval95=None,
                  seed=seed, replicates=0, unit="game")
    if not total:
        return result
    result.update(delta=sum(row[0] for row in by_game)/total, joint=counts["both"]/total)
    if n == 1:
        return result
    rng = Random(seed)
    values = []
    for _ in range(repeats):
        num, den = 0, 0
        for _ in range(n):
            score, _, size = by_game[rng.randrange(n)]
            num += score
            den += size
        values.append(num/den)
    values.sort()
    result.update(interval95=[values[ceil(q*repeats)-1] for q in (.025, .975)], replicates=repeats)
    return result


def statistics(reports, options):
    seed = options["bootstrap_seed"]
    repeats = options["bootstrap_replicates"]
    cases = [c for r in reports for c in r["cases"]]
    distinct = {}
    for case in cases:
        p = case["plan"]
        key = digest([case["game"], p["prefix"], p["family"], p["goals"], p["holds"],
                      p["selected"], p["alternative"]])
        require(key not in distinct or case["verdict"] == distinct[key]["verdict"], "conflicting duplicate")
        distinct.setdefault(key, case)
    observations = list(distinct.values())
    primary = [c for c in observations if "early" in c["plan"]["reasons"]]
    labels = [v for r in reports for arm in r["arms"] for v in arm["evidence"].values()]
    return dict(trials=len(reports), evaluations=len(cases), unique=len(observations), arms=len(labels),
                planned=sum(len(r["cases"])+len(r["excluded"]) for r in reports),
                excluded=sum(len(r["excluded"]) for r in reports), verified_prefix=sum(row["verified"] for row in labels),
                divergent_prefix=sum(row["status"] == "divergent" for row in labels),
                selected_reproduced=sum(int(a["selected_reproduced"]) for r in reports for a in r["arms"]),
                all=intervals(observations, seed, repeats), changed=intervals(primary, seed, repeats),
                contrasts={k: intervals([c for c in observations if k in c["plan"]["reasons"]], seed, repeats)
                           for k in ("early", "ranking", "witness", "late", "direct_only", "restored", "adjacent")},
                by_action={a: intervals([c for c in observations if c["plan"]["selected"][0] == a], seed, repeats)
                           for a in range(1, 8)},
                by_game={r["game"]: intervals([c for c in observations if c["game"] == r["game"]], seed, repeats)
                         for r in reports})


def read(path):
    return json.loads(path.read_bytes())


def original(context, requested):
    from scripts.v22_collection_io import check_reference_contract, verify_health_references
    from tests.bench.check_public25 import source_manifest
    if requested is None:
        root = context.settings.parent/"v22"
        eligible = [p for p in root.glob("*-public50") if (p/"status.json").is_file()
                    and read(p/"status.json").get("complete") is True]
        require(eligible, "Specify a sealed public50 attempt using --source")
        requested = max(eligible, key=lambda p: read(p/"status.json")["ended_ns"])
    folder = requested.resolve(strict=True)
    status, source = read(folder/"status.json"), read(folder/"manifest.json")
    require(status["complete"] is True and status["stage"] == source["stage"] == "public50"
            and status["manifest"] == file_digest(folder/"manifest.json"), "unsealed public50")
    seal = source["launch"]
    start = read(folder/"captures/collection-start.json")
    final = read(folder/"captures/collection-end.json")
    batch = read(folder/"checks/batch/summary.json")
    require(seal == start == final["ending"] == batch["launch_identity"] and batch["complete"] is True
            and seal["budget"] == 50 and seal["games"] == context.games == [r["game"] for r in final["rows"]]
            and len(final["rows"]) == 25 and source["suite"] == seal["suite"] and source["agent"] == seal["agent"]
            and source["profile"] == seal["profile"] and seal["commit"] == source["verifier"]["commit"]
            and not source["verifier"]["dirty"], "broken short collection identity")
    pins = source_manifest(context.bundle/"offline_public_games_manifest.json", context.bundle/"environment_files",
                           context.games)
    require(pins == seal["official"], "external game build changed")
    check_reference_contract(seal)
    verify_health_references(folder, final["rows"], seal)
    return folder, seal, final["rows"]


def select(folder, seal, row):
    from scripts.v21_capture_identity import original_case, require_original
    from scripts.v22_receipts import Receipts, audit
    game = row["game"]
    case = folder/"captures"/game
    current = original_case(case, game, seal)
    require_original(current, game, seal["budget"], row)
    require(current == row["original"], "retrospectively changed captures")
    from scripts.v22_window_archive import verify as verify_windows
    verify_windows(folder/"checks"/game, seal, row)
    target = case/game/("transport-retry" if current["selected"] == "transport-retry" else "")/"public"
    require(Path(row["public"]).resolve() == target.resolve() and target.is_dir(), "incorrect selected attempt")
    from scripts.v22_unified_search import verify_launch
    verify_launch(target, seal)
    from scripts.v22_phase_contract import availability_for_launch, contract_for_launch, projection_for_launch
    ledger = Receipts(strict_regions=contract_for_launch(seal), strict_projection=projection_for_launch(seal),
                      strict_availability=availability_for_launch(seal))
    from scripts.v22_fibre_contract import contract_for_launch as method_contract, public_protocol
    ledger.method_protocol = public_protocol(target,commit=seal["commit"],ledger=ledger)
    require(ledger.method_protocol==method_contract(seal),"fork method differs from original launch")
    verified = audit(target, on_receipt=ledger)
    previous = folder/"checks"/game/"receipts"
    require(verified["game"] == game and verified["commitment_sha256"] == row["receipts"]["commitments"]
            and verified["totals"]["actions"] == row["receipts"]["actions"]
            and ledger.pairs == read(previous/"plans.json") and ledger.prefix == row["receipts"]["last_prefix"],
            "post-selection or incomplete decisions")
    if ledger.route_review.issued:
        require(ledger.route_review.scheduled == read(previous/"generated-plans.json"),
                "changed generated comparison or missing pre-action contrast")
        if ledger.route_review.version in (2, 3, 4, 5):
            from scripts.v22_generated_routes import summary
            counts = summary(ledger.rows)
            require(counts == row["receipts"]["generated_route"]
                    and counts["paired"] == len(ledger.route_review.scheduled),
                    "changed public experiment counts or missing handoffs")
    return target, ledger


def intervention(ctx, requested):
    from concurrent.futures import ThreadPoolExecutor
    folder, seal, rows = original(ctx, requested)
    out = ctx.output
    from scripts import v22_generated_forks as generated, v22_search_arms as search
    from scripts.v22_object_history import history_report, pair_chains
    approved, proof = [], {}
    # Rebuild the entire schedule before opening either branch of any game.
    for row in rows:
        target, ledger = select(folder, seal, row)
        proof[row["game"]] = history_report(ledger.uses)
        job = dict(public=str(target), game=row["game"], plans=ledger.pairs)
        if ledger.route_review.issued:
            job["generated"] = ledger.route_review.scheduled
        if seal.get("search_experiment_version") == 1:
            require(ledger.route_review.experiments is not None, "missing signed search trials")
            job["search"] = search.schedule(ledger.rows)
            require(len(job["search"]) == row["receipts"]["search_experiment"].get("all_changed", 0),
                    "dropped binding removal")
        approved.append(job)
    save(out/"schedule.json", dict(source=str(folder), commit=seal["commit"], attempts=approved))
    schedule = file_digest(out/"schedule.json")

    def per_game(job):
        require(file_digest(out/"schedule.json") == schedule, "global schedule changed")
        game = job["game"]
        series = timeline(Path(job["public"]), game) if job["plans"] or job.get("generated") or job.get("search") else []
        legacy = compare(ctx.bundle, out/game, game, series, job["plans"])
        if "generated" in job:
            require(file_digest(out/"schedule.json") == schedule, "changed before generated contrast")
            generated.run(ctx.bundle, out/game, game, series, job["generated"])
        if "search" in job:
            require(file_digest(out/"schedule.json") == schedule, "changed before paired search")
            search.run(ctx.bundle, out/game, game, series, job["search"])
        return legacy

    with ThreadPoolExecutor(max_workers=ctx.jobs) as executor:
        reports = list(executor.map(per_game, approved))
    result = statistics(reports, ctx.config["stages"])
    additions = [read(out/job["game"]/"generated"/"summary.json") for job in approved if "generated" in job]
    if additions:
        result["generated_route"] = generated.statistics(additions, ctx.config["stages"])
        require(result["generated_route"]["counts"]["planned"] == sum(len(job.get("generated", ()))
                for job in approved), "truncated generated plan set")
    paired = [read(out/job["game"]/"search"/"summary.json") for job in approved if "search" in job]
    if paired:
        result["search_experiment"] = search.statistics(paired)
    links = []
    for report in reports:
        game = report["game"]
        path = out/game/"scheduled.json"
        require(file_digest(path) == report["seal"], "changed selected branch order")
        links.append(pair_chains(proof[game], report, read(path)))
    save(out/"object-chains.json", links)
    result.update(connected=sum(r["verified"] for r in links), reissued=sum(r["reissued"] for r in links),
                  connected_games=sum(r["verified"] > 0 for r in links))
    require(result["planned"] == sum(r["receipts"]["plans"] for r in rows), "truncated plan set")
    require(original(ctx, folder)[1:] == (seal, rows) and file_digest(out/"schedule.json") == schedule,
            "mutated source")
    result.update(schedule=schedule, public_commit=seal["commit"], source=str(folder),
                  exercised=result["all"]["comparable"] > 0, causal_credit=False)
    save(out/"summary.json", result)
    return result
