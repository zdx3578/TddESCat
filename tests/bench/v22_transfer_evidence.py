"""Check public launch identities, original command paths and terminal payments from disk."""
from hashlib import sha256
import json
from pathlib import Path

from scripts.v14_public_prefix import ordered_event_paths, public_blob, read_public_file
from scripts.v22_collection_io import check_reference_contract, read_health, referenced
from scripts import v22_window_archive as windows
from tests.bench.v22_transfer_audit import digest, require
from tests.bench.v22_transfer_receipts import signed


def load(directory, relative, checksum=None):
    data, observed = signed(directory, relative)
    require(checksum is None or observed == checksum, "changed " + str(relative))
    return data


def verify_receipt_files(checks, launch, receipt):
    """Reopen the signed public300 or target files, preserving the writer's order."""
    if "receipt_evidence" not in receipt:
        if receipt["protocol"] < 57:
            return
        # V57 predated file seals. Only a pinned older writer may omit them.
        import re
        import subprocess
        commit = launch.get("commit", "")
        require(receipt["protocol"] == 57 and re.fullmatch("[0-9a-f]{40}", commit),
                "missing receipt evidence")
        writer = subprocess.check_output(["git", "show", commit+":scripts/v22_receipts.py"],
                                         cwd=Path(__file__).resolve().parents[2])
        require(sha256(writer).hexdigest() == launch["verifier"]["scripts"]["v22_receipts.py"]
                and b"def receipt_evidence(" not in writer, "missing or unbound receipt evidence")
        return
    names = ("steps.json", "uses.json", "deletions.json", "law_history.json", "handoffs.json")
    observed = [[name, read_public_file(checks, Path("receipts")/name, digest=True)[0]] for name in names]
    require(digest(observed) == receipt["receipt_evidence"], "changed receipt files")


def public_review_keys(config, stage, launch):
    """Bounded public collectors alone issue completion and self-review proofs."""
    if config["solver_protocol"] < 57:
        return set()
    from scripts import v22_health_review, v22_reflection
    from scripts.v22_health_catalog import load_catalog
    required = dict(review_verification=v22_reflection.VERSION, step_health_version=v22_health_review.VERSION,
                    effect_review_version=1, category_progress_version=1, read_health_version=1,
                    step_health_contract=load_catalog()["digest"])
    if stage == "public300":
        check_reference_contract(launch)
        if referenced(launch):
            required["health_reference_version"] = 1
    else:
        require("health_reference_version" not in launch, "Target cannot claim public health checks")
    present = {k: launch[k] for k in required if k in launch}
    require(stage in ("public300", "transfer") and digest(present) == digest(required if stage == "public300" else {}),
            "missing, shifted or changed public review authority")
    return set(present)


def public_reviews(folder, rows, report, batch, seal):
    """Reopen the selected horizon separately from all charged attempts."""
    from scripts.v22_receipts import batch_horizon
    from scripts.v22_reflection import aggregate
    from scripts.v22_review_timing import checked

    games = seal["games"]
    horizon = batch_horizon(games, seal["budget"], {
        g: dict(selected=r["actions"], earlier=r["diagnostic"]["earlier_charges"], win=r["win"])
        for g, r in batch["games"].items()})
    require(not horizon["incomplete"] and report["lengths"] == horizon and
            report["full_horizon"] is horizon["full_horizon"] and
            horizon["charged"] == report["actual"] and horizon["selected"] == report["selected"],
            "unverified charges or crossing of target horizons")
    audit = load(folder, "checks/collection-evidence.json", report["collection_evidence"])
    health = load(folder, "checks/health.json", report["step_health"])
    timings = load(folder, "checks/review-latency.json", report["review_latency"])
    overview = aggregate([r["reflection"] for r in rows])
    attempts = [(r, u) for r in rows for u in r["original"]["attempts"]]
    require(len(attempts) == len(audit["attempts"]), "lost transport attempt")
    proofs = {}
    for row in rows:
        game = row["game"]
        dossier = folder/"checks"/game
        evidence = read_health(folder, row, seal)
        require(evidence["game"] == game and evidence["version"] == health["version"]
                and health["games"][game]["chain"] == evidence["chain"]
                and health["games"][game]["steps"] == evidence["actions"] == row["receipts"]["actions"],
                "changed step-health record")
        checked(dossier/"review-latency.json", row["review_latency"], evidence)
        proofs[game] = digest(evidence["evidence"])
    for item, (row, attempt) in zip(audit["attempts"], attempts, strict=True):
        selected = attempt["selected"]
        require(all(item[k] == v for k, v in attempt.items())
                and item["traced_actions"] == attempt["charged_actions"] and not item["unconfirmed"]
                and item["complete"] is selected and item["verifier"] == digest(seal["verifier"])
                and item["proof"] == (proofs[row["game"]] if selected else None),
                "changed billed or independently reviewed attempt")
    require(audit["batch"] == digest(seal) and audit["status"] == "verified"
            and len([u for u in audit["attempts"] if u["complete"]]) == len(games)
            and sum(u["charged_actions"] for u in audit["attempts"]) == horizon["charged"]
            and health["version"] == seal["step_health_version"] and set(health["games"]) == set(games)
            and timings["games"] == {r["game"]: r["review_latency"] for r in rows}
            and overview == report["reflection"] and not overview["statuses"].get("violated")
            and not overview["counts"]["missing_windows"] and not overview["counts"]["terminal_pending"]
            and overview["counts"]["actions"] == horizon["selected"]
            and load(folder, "checks/reflection.json") == dict(summary=overview, missing=[],
                 games={r["game"]: r["reflection"] for r in rows}), "changed public300 review")


def build_identity(data, stage):
    """Only deployment addresses and predeclared phase budgets may differ."""
    launch, config = data["launch"], data["config"]
    build, verifier = launch["launch_build"], data["verifier"]
    runtime, versions = build["runtime_config"], config["versions"]
    budget = config["stages"][stage]
    require(data["stage"] == stage and launch["scope"] == "bounded_diagnostics"
            and type(budget) is int and budget > 0 and type(launch["budget"]) is int and launch["budget"] == budget
            and launch["budget_source"] == "config/v22_public25.toml#stages."+stage
            and verifier["dirty"] is False and verifier == launch["verifier"]
            and launch["commit"] == verifier["commit"]
            and all(data[key] == launch[key] for key in ("games", "profile", "suite", "agent", "build_root"))
            and all(Path(addr).is_absolute() for addr in (launch["bundle"], data["build_root"], runtime["path"]))
            and data["source_sha256"] == build["source_sha256"] and data["runtime"] == runtime["sha256"]
            and data["tools"] == {k: build["toolchains"][k] for k in ("python", "julia", "rustc", "cargo")}
            and data["backend"] == launch["native_action_category"]
            and data["backend"]["versions"] == [versions[k] for k in ("gap", "cap", "finsets_for_cap")]
            and len(set(data["games"])) == len(data["games"]) == 25
            and set(launch["official"]["games"]) == set(data["games"]), "inconsistent "+stage+" build")
    machine = {"stage", "machine", "uid", "build_root", "launch"}
    phase = {"budget", "budget_source", "bundle", "build_root", "launch_build"}
    phase.update(public_review_keys(config, stage, launch))
    return digest([{k: v for k, v in data.items() if k not in machine},
                   {k: v for k, v in launch.items() if k not in phase},
                   dict(build, runtime_config={k: v for k, v in runtime.items() if k != "path"})])


def collection(folder, source, status, target):
    """Read the published census, including all retries and any early wins."""
    require(build_identity(source, "public300") == build_identity(target, "transfer"), "different source build")
    seal = source["launch"]
    start = load(folder, "captures/collection-start.json")
    final = load(folder, "captures/collection-end.json")
    batch = load(folder, "checks/batch/summary.json")
    rows = load(folder, "checks/collection.json")
    checks = load(folder, "checks/receipts.json")
    report = status["summary"]
    reviewed = source["config"]["solver_protocol"] >= 57
    original = {r["game"]: dict(original=r["original"], stages=r["stages"]) for r in rows}
    earlier = sum(r["original"]["origin"]["earlier_charges"] for r in rows)
    selected = sum(r["receipts"]["actions"] for r in rows)
    wins = sum(r["win"] for r in batch["games"].values())
    planned = len(rows)*seal["budget"]
    require(status["schema"] == 22 and status["stage"] == "public300" and status["complete"] is True
            and seal == start == final["ending"] == batch["launch_identity"]
            and seal["budget"] == batch["budget"] == 300
            and seal["games"] == [r["game"] for r in rows] and rows == final["rows"]
            and batch["collection_sealed"] is True and batch["complete"] is True
            and set(batch["games"]) == set(seal["games"])
            and batch["collection_rows"] == {r["game"]: r for r in rows}
            and batch["original_publications"] == original and batch["verification"] == seal["verifier"]
            and batch["commit"] == seal["commit"] and batch["template"] == seal["agent"]
            and batch["verified"] == batch["required"] == report["games"] == len(rows)
            and not any(batch[k] for k in ("missing", "unsealed", "errors"))
            and checks["planned"] == report["planned_actions"] == planned and checks["unverified"] == []
            and checks["verified"]["actions"] == batch["actions"] == report["selected"] == selected
            and batch["earlier_charges"] == earlier
            and selected+earlier == batch["charged_actions"] == report["actual"] <= planned
            and report["full_horizon"] is ((selected if reviewed else report["actual"]) == planned)
            and wins == report["wins"] == batch["wins"], "broken long collection identity")
    if reviewed:
        public_reviews(folder, rows, report, batch, seal)
    if windows.report_name(seal) == windows.ARCHIVE:
        require(batch["window_archives"] == report["window_archives"] == windows.summary(rows),
                "changed public300 window summary")
    origins = {recorded_root(r) for r in rows}
    require(len(origins) == 1, "mixed public300 capture roots")
    return rows


def recorded_root(status):
    game = status["game"]
    capture = Path(status["capture"])
    require(game and Path(game).name == game and game != ".." and capture.is_absolute()
            and ".." not in capture.parts and capture.parts[-2:] == ("captures", game)
            and str(capture) == status["capture"], "unanchored capture")
    return capture.parents[1]


def original_files(folder, seal, status):
    """Bind the launch to the actual immutable report, worker and installed game."""
    original, game = status["original"], status["game"]
    origin = original["origin"]
    case = folder/"captures"/game
    identity = load(case, "identity.json", original["identity"])
    from scripts.v22_search_config import check_pin
    check_pin(seal, identity)
    reports = [path for path in ("diagnostic.json", "diagnostic.json.gz") if (case/path).is_file()]
    require(len(reports) == 1 and read_public_file(case, reports[0], digest=True)[0] == original["report"],
            "changed original diagnostic")
    official = seal["official"]
    game_data = official["games"][game]
    expected = dict(environment="official_offline_http", game_id=game, catalog_sha256=official["catalog_sha256"],
                    game_source_sha256=game_data["source_sha256"], metadata_sha256=game_data["metadata_sha256"],
                    toolkit=official["toolkit"], engine=official["engine"])
    require(identity["game"] == game and identity["git_commit"] == origin["commit"] == seal["commit"]
            and identity["ordinary_action_budget"] == seal["budget"] and not identity.get("diagnostic_overrides")
            and identity["agent_template"] == origin["agent_template"] == seal["agent"]
            and identity["official_source"] == origin["official"] == expected
            and identity["launch_build"] == seal["launch_build"]
            and origin["source_sha256"] == seal["launch_build"]["source_sha256"]
            and origin["replay_verified"] is True and origin["attempt_completed_or_won"] is True
            and origin["attempt"] == original["selected"], "different original worker or game")


def recorded_case(folder, seal, status, *, arm=None, after=0, before=None):
    """Read locally. Treat persisted absolute paths as historical evidence only."""
    game, original = status["game"], status["original"]
    prior = recorded_root(status)
    selected = original["selected"]
    require(selected in ("initial", "transport-retry"), "unknown selected attempt")
    local = Path("captures")/game/game
    if selected == "transport-retry":
        local /= selected
    local /= "public"
    public = folder/local
    require(status["public"] == str(prior/local) and public.is_dir() and public.resolve() == public,
            "incorrect selected path")
    original_files(folder, seal, status)
    require(load(public, "learning/session.json")["native_action_category"] == seal["native_action_category"],
            "different native service")
    profile = prior/"profiles"/game if arm else Path(seal["build_root"])/"config"
    if arm:
        require(prior.name == arm and status["arm"] == arm and seal["transfer"]["arm"] == arm,
                "changed target arm")
    options = {
        "diagnostic": ["--game", game, "--budget", str(seal["budget"]), "--agent",
                       str(profile/"v21_common_public25.toml"), "--bundle", seal["bundle"], "--output",
                       status["capture"]],
        "verify-diagnostic": ["--capture", status["capture"], "--output",
                              str(prior/"checks"/game/"verify-diagnostic.json"), "--check-windows",
                              "--recheck-context", "--recheck-categories", "--recheck-discovery"],
    }
    if "search_config_version" in seal:
        from scripts.v22_unified_search import verify_launch
        from scripts.v22_search_config import fingerprint
        source = profile/"launch.json" if arm else prior/"captures"/"collection-start.json"
        options["diagnostic"] += ["--search-manifest", str(source), "--search-digest", fingerprint(seal)]
        for attempt in original["attempts"]:
            prefix = "" if attempt["attempt"] == "initial" else attempt["attempt"]
            verify_launch(folder/"captures"/game/game/prefix/"public", seal)
    for stage in ("windows", "action-categories"):
        name = windows.report_name(seal) if stage == "windows" else stage+".json"
        extra = ["--seal-windows"] if name == windows.ARCHIVE else []
        if stage == "action-categories" and seal.get("category_progress_version") == 1:
            extra = ["--audit-progress", str(prior/"checks"/game/"action-categories.progress.jsonl")]
        options[stage] = ["--public", status["public"], *extra, "--output", str(prior/"checks"/game/name)]
    require(status["budget"] == seal["budget"] and status["commit"] == seal["commit"]
            and status["status"] == "audited" and set(status["stages"]) == set(options)
            and original["completed"] is True and original["origin"]["status"] == "verified_bounded_launch",
            "incomplete original collection")
    previous, python = after, None
    for stage, args in options.items():
        record = load(folder, Path("checks")/game/(stage+".command.json"))
        argv = record["argv"]
        python = python or argv[0]
        require(Path(python).is_absolute() and argv == [python, "-B", "-u", "-m", "scripts.v14_public_validation",
                                                      stage, *args]
                and type(record["returncode"]) is type(status["stages"][stage]) is int
                and record["returncode"] == status["stages"][stage] == 0
                and previous < record["start_ns"] < record["end_ns"]
                and (before is None or record["end_ns"] < before), "changed command or chronology: "+stage)
        previous = record["end_ns"]
    if seal.get("category_progress_version") == 1:
        from tests.bench.v22_action_category_progress import measured_run
        measured = measured_run(public, folder/"checks"/game, game,
                                recorded=(status["public"], prior/"checks"/game))
        require(measured == status["category_measurements"], "changed category audit in transferred source")
    return public, previous


def terminal(public, original, case, game, budget):
    """Count both attempts. An early halt needs a paid WIN and its closed scorecard."""
    attempts, origin, diag = original["attempts"], original["origin"], case["diagnostic"]
    require([a["attempt"] for a in attempts] in (["initial"], ["initial", "transport-retry"])
            and all(a["selected"] is (i == len(attempts)-1) and type(a["charged_actions"]) is int
                    and a["charged_actions"] >= 0 for i, a in enumerate(attempts)), "bad attempt history")
    selected = attempts[-1]
    earlier = sum(r["charged_actions"] for r in attempts[:-1])
    paid = earlier + selected["charged_actions"]
    require(type(budget) is int and type(case["actions"]) is int and type(case["win"]) is bool
            and 0 < case["actions"] == selected["charged_actions"] and paid <= budget
            and case["game"] == game and case["resets"] == selected["resets"] and not selected["unconfirmed"]
            and selected["attempt"] == original["selected"] == diag["attempt"]
            and diag["receipt_chain_sha256"] == origin["receipt_chain_sha256"]
            and earlier == diag["earlier_charges"] == origin["earlier_charges"]
            and budget == diag["budget"] and budget-earlier == diag["remaining_budget"] == origin["remaining_budget"],
            "wrong paid horizon")
    events = ordered_event_paths(public)
    require(events and len(events) == case["actions"]+case["resets"], "missing public responses")
    last = load(public, Path("events")/events[-1].name)
    final = json.loads(public_blob(public, last["response_blob"]))
    won = final["state"] == "WIN"
    require(last["event_id"] == events[-1].stem and last["completion"] == "confirmed"
            and final["game_id"] == game and final["guid"] and final["state"] == case["state"]
            and case["state"] in ("NOT_FINISHED", "WIN", "GAME_OVER")
            and final["levels_completed"] == case["levels"] and final["win_levels"] == case["target_levels"]
            and won is case["win"] and (paid == budget or won), "unsupported truncation or terminal state")
    cards = {}
    for path in sorted((public/"commands").glob("*.json")):
        command = load(public, Path("commands")/path.name)
        if command["kind"] in ("open_scorecard", "close_scorecard"):
            cards[command["kind"]] = command
    # A fully spent run without an acknowledged close is never evidence for a win.
    closed = cards.get("close_scorecard", {})
    if closed.get("completion") != "confirmed" or not closed.get("response_blob"):
        require(not won and case["scorecard_sha256"] is None, "missing scorecard")
        return paid
    require(len(cards) == 2, "missing scorecard")
    start, end = cards["open_scorecard"], cards["close_scorecard"]
    require(all(v["completion"] == "confirmed" and v["http_status"] == 200 and v["path"] == "/api/scorecard/"+k
                for k, v in (("open", start), ("close", end)))
            and start["sequence"] < last["sequence"] < end["sequence"] and end["before_ref"] == last["event_id"]
            and sha256(end["request_body"].encode()).hexdigest() == end["request_sha256"]
            and end["response_blob"] == case["scorecard_sha256"], "inconsistent scorecard closure")
    card = json.loads(public_blob(public, start["response_blob"]))["card_id"]
    score = json.loads(public_blob(public, end["response_blob"]))
    require(card and score["card_id"] == card and json.loads(end["request_body"]) == {"card_id": card},
            "foreign scorecard")
    if won:
        require(case["levels"] == case["target_levels"] > 0 and any(
            env["id"] == game and env["completed"] is True and any(
                run["guid"] == final["guid"] and run["state"] == "WIN" and run["completed"] is True
                and run["levels_completed"] == case["levels"] for run in env["runs"])
            for env in score["environments"]), "unsupported scorecard win")
    return paid
