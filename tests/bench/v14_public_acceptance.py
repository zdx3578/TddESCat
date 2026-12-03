"""Run P43 and P44 through the same public capture, replay and campaign gate."""

import argparse
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
import fcntl
import hashlib
import json
import os
import time
from pathlib import Path
import subprocess
import tomllib
from types import SimpleNamespace

from scripts.evaluate_public25 import campaign_registries, official_bundle, public_run_roots, shared_public_campaign, sha256_file
from scripts.v14_public_prefix import choose_prefix, freeze_prefix
from tests.bench.check_real_public import public_scorecard_win
from tests.bench.check_public25 import source_manifest
from tddesc_tools.suite import learning_build_identity
from tddesc_tools.isolation import NativeAccessUnavailable, validate_public_access
from scripts.v14_public_validation import audit, audit_game, diagnostic_report_path, read_diagnostic_report, same_public_projection
from scripts.check_v13_process import audit_case
from tddesc_tools.run import M2_PROCESS_IDS, STATUS_EXIT, aggregate_status, append_status, julia_command, julia_environment, read_task, runtime_paths, write_json


def matching_campaign(root, template, build, official, external=None):
    candidates = [external] if external else []
    if not external:
        profile = sha256_file(template)
        for registry in campaign_registries(root):
            for p in sorted(registry.glob("*/location.json")):
                record = json.loads(p.read_bytes())
                if record["context"]["build"] == build and record["context"]["profile"] == profile:
                    candidates.append(Path(record["directory"]))
    for p in candidates:
        manifest = p / "manifest.json"
        if not manifest.is_file():
            continue
        record = json.loads(manifest.read_bytes())
        if (record.get("execution_mode") == "native_host" and record.get("learning_build") == build and record.get("official_sources") == official
                and record.get("agent_sha256") == sha256_file(template)
                and record.get("ordinary_action_budget") == record.get("command_budget") == "unlimited"):
            return p
    if external:
        raise ValueError("The supplied P44 campaign does not match the fixed build, agent and official sources")


def prefix_source(campaign, game, budget):
    if campaign is None:
        return None, None, False
    ledger = campaign / "public25.json"
    if not ledger.is_file():
        return None, None, False
    rows = {r["game_id"]:r for r in json.loads(ledger.read_bytes())["games"]}
    case = campaign / game
    attempt = rows[game].get("selected_attempt")
    if attempt not in (None,"transport-retry"):
        raise ValueError("Unknown public attempt")
    public = (case/attempt/"public") if attempt else (case/"public")
    selected=choose_prefix(public,budget)
    if selected:
        n=sum(bool(e["action"]["id"]) for e in selected)
        if n < budget:
            final=json.loads((public/"blobs"/selected[-1]["response_blob"]).read_bytes())
            if not public_scorecard_win(public,game,final)[0]:
                selected=None
    active = rows[game].get("verdict")=="PENDING" and (case/"grade/campaign-dispatch").exists()
    return public, selected, active


def grade_prefix(root, verifier_root, runtime, task, directory, game, original, selected, build, official, reused, *, cpu=None):
    budget=task["actions_per_game"]
    agent=task["agent_config"]
    taking=json.loads((original/"supervision.json").read_bytes())
    assert taking["learning_build"]==build and taking["config_sha256"] == sha256_file(original/"agent.toml")
    if taking.get("execution_mode") != "native_host":
        raise ValueError("P43 requires an original native capture")
    validate_public_access(json.loads((original/"native-access.json").read_bytes()), root=root, public=original)
    assert same_public_projection(agent,original,game,ordinary_cap=None if reused else budget)
    source=json.loads((original/"arc-source.json").read_bytes())
    check=official["games"][game]
    assert source["environment"]=="official_offline_http" and source["game_id"]==game
    assert (source["catalog_sha256"],source["game_source_sha256"],source["metadata_sha256"]) == (
        official["catalog_sha256"],check["source_sha256"],check["metadata_sha256"])
    assert all(source[k]==official[k] for k in ("toolkit","engine"))
    public=directory/"prefix"
    identity=freeze_prefix(original, public, selected)
    identity["capture_kind"]="shared_unbounded_campaign" if reused else "independent_bounded_session"
    verification = julia_command(root,runtime,root/"scripts/run.jl","--replay",str(public))
    replay_env = julia_environment(runtime)
    with (directory/"offline-replay.log").open("wb") as stream:
        subprocess.run(verification,env=replay_env,cwd=root,stdout=stream,stderr=subprocess.STDOUT,check=True)
    ledger=audit_case(public,game,{})
    assert ledger["replay_verified"] and ledger["states"].get("decisions_checked",0)==identity["ordinary_actions"]>0
    raw=audit_game(public,game)
    comparison=directory/"physical-replay"
    cmd=[runtime["python"]["executable"],"-m","scripts.v14_public_replay","--public",str(public),
         "--output",str(comparison),"--warm-repeats","1","--controller","--solver-root",str(root),"--native-source",str(original)]
    if cpu is not None:
        cmd.extend(("--cpu",str(cpu)))
    # Import the independent verifier from its own checkout; the Julia child
    # and the observed build are always sourced from the explicit solver root.
    subprocess.run(cmd,cwd=verifier_root,check=True)
    result=json.loads((comparison/"comparison.json").read_bytes())
    assert result["build"]==build and result["H1_workload_equivalence"] and result["frozen_build"] and result["integration_tree_stable"]
    assert result["production_feedback_and_frozen_arbitration"]
    assert all(r["replayed_decisions"]==raw["ordinary_actions"] for r in result["arms"].values())
    assert "supervisor_lock_to_first_confirmed_action_seconds" in raw["startup"]
    assert all(s["durable_receipt_to_receipt_seconds"] is not None for s in raw["per_action"])
    out={"game":game,"identity":identity,"source":source,"cold_supervisor_start":raw["startup"],
         "per_action":raw["per_action"],"online_stages":raw["timing_seconds"],"learning_and_control":ledger,"physical_replay":result}
    write_json(directory/"game.json",out)
    return out


def bounded_source(root,runtime,task,bundle,game,build,official):
    budget=task["actions_per_game"]
    identity={"build":build,"profile":sha256_file(task["agent_config"]),"budget":budget,
              "catalog":official["catalog_sha256"],"game":official["games"][game]}
    key=hashlib.sha256(json.dumps(identity,sort_keys=True).encode()).hexdigest()
    relative=Path("v14-bounded-public-prefixes")/key/game
    shared,*historical=public_run_roots(root)
    cache=next((p/relative for p in historical if (p/relative/"capture").exists()),shared/relative)
    cache.mkdir(parents=True,exist_ok=True)
    with (cache/"capture.lock").open("a+b") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        captured=cache/"capture"
        if not diagnostic_report_path(captured).is_file():
            if captured.exists():
                raise RuntimeError(f"An interrupted independent session already owns {captured}")
            cmd=[runtime["python"]["executable"],"-m","scripts.v14_public_validation","diagnostic","--game",game,
                 "--budget",str(budget),"--output",str(captured),"--agent",str(task["agent_config"]),"--bundle",str(bundle)]
            subprocess.run(cmd,cwd=root,check=True)
        report=read_diagnostic_report(captured)
        capture=json.loads((captured/"identity.json").read_bytes())
        assert capture["solver_sources"]==report["solver_sources_at_end"]==build["source_sha256"]
        assert capture["agent_template"]==identity["profile"] and capture["game"]==game and capture["ordinary_action_budget"]==budget
        row=report["environment_run"]
        assert row.get("verified") is True and row["worker_exit"]==row["capture_exit"]==row["replay_exit"]==0
        original=captured/game/row.get("selected_attempt","")/"public"
        selected=choose_prefix(original,budget)
        assert selected
        return original, selected


def run_replay(root, task, run, bundle, *, campaign=None, workers=1):
    verifier_root=Path(__file__).resolve().parents[2]
    if campaign is not None:
        campaign=campaign.resolve()
    cores=sorted(os.sched_getaffinity(0))
    if not 1<=workers<=len(cores):
        raise ValueError("P43 needs one available native CPU per concurrent replay")
    free=cores[:workers]
    suite=read_task(root/"config/acceptance/arc_public25.toml")
    games=suite["game_ids"]
    assert len(games)==len(set(games))==25
    runtime=runtime_paths(root)
    build=learning_build_identity(root,runtime)
    official=source_manifest(bundle/"offline_public_games_manifest.json",bundle/"environment_files",games)
    inputs = [*sorted((verifier_root/"tests/bench").glob("*.py")), verifier_root/"tests/julia/v14_public_replay.jl",
              *sorted((verifier_root/"scripts").glob("*.py")), *sorted((verifier_root/"python/src/tddesc_tools").glob("*.py"))]
    def judge_digest():
        sha=hashlib.sha256()
        for path in inputs:
            sha.update(str(path.relative_to(verifier_root)).encode()+b"\0"+hashlib.sha256(path.read_bytes()).digest())
        return sha.hexdigest()
    judge=judge_digest()
    completed={}
    failures={}
    files=[]
    waiting=list(games)
    active={}
    write_json(run/"public/replay-campaign.json", {"controller":str(root),"fixed_build":build,"public_catalog":official,
        "verifier_sha256":judge,"action_budget_per_game":task["actions_per_game"],"games":games,
        "worker_cpus":free.copy(),
        "existing_unbounded_campaign":str(campaign) if campaign else None})

    def grade(game,original,selected,cpu):
        directory=run/"grade/public-games"/game
        reused=bool(selected)
        if not reused:
            original,selected=bounded_source(root,runtime,task,bundle,game,build,official)
        return grade_prefix(root,verifier_root,runtime,task,directory,game,original,selected,build,official,reused,cpu=cpu)

    with ThreadPoolExecutor(max_workers=workers) as executor:
        while waiting or active:
            if waiting and free:
                source=matching_campaign(root,task["agent_config"],build,official,external=campaign)
                available={g:prefix_source(source,g,task["actions_per_game"]) for g in waiting}
                ready=[g for g,(_,selected,_) in available.items() if selected]
                if completed or failures or all(not row[2] for row in available.values()):
                    ready.extend(g for g,(_,selected,live) in available.items() if not selected and not live)
                for game in ready[:len(free)]:
                    original,selected,_=available[game]
                    cpu=free.pop(0)
                    (run/"grade/public-games"/game).mkdir(parents=True)
                    future=executor.submit(grade,game,original,selected,cpu)
                    active[future]=game,cpu
                    waiting.remove(game)
            if not active:
                time.sleep(20)
                continue
            done,_=wait(active,timeout=20,return_when=FIRST_COMPLETED)
            for future in done:
                game,cpu=active.pop(future)
                directory=run/"grade/public-games"/game
                free.append(cpu)
                try:
                    completed[game]=future.result()
                    files.append((directory/"game.json").relative_to(run).as_posix())
                except (AssertionError,OSError,KeyError,RuntimeError,ValueError,subprocess.SubprocessError) as exc:
                    failures[game]={"type":type(exc).__name__, "detail":str(exc),
                                    "status":"BLOCKED" if isinstance(exc, NativeAccessUnavailable) else "FAIL"}
                    write_json(directory/"failed.json",failures[game])
                    files.append((directory/"failed.json").relative_to(run).as_posix())
            if done:
                pending=[g for g in games if g not in completed and g not in failures]
                write_json(run/"grade/P43.json",{"fixed_build":build,"games":{g:v["identity"] for g,v in completed.items()},
                    "failures":failures,"pending":pending,"action_budget_per_game":task["actions_per_game"]})
    stable=learning_build_identity(root,runtime)==build and judge_digest()==judge
    covered=any(x["physical_replay"]["association_ablation"]=="exercised" for x in completed.values())
    if not stable:
        status, reason = "FAIL", "replay_build_or_verifier_changed"
    elif failures:
        status = aggregate_status(row["status"] for row in failures.values())
        reason = "original_prefix_verification_incomplete"
    elif set(completed) != set(games):
        status, reason = "NOT_RUN", "original_prefixes_not_executed"
    elif not covered:
        status, reason = "UNCOVERED", "no_original_prefix_exercised_association_ablation"
    else:
        status, reason = "PASS", None
    return status, reason, ["public/replay-campaign.json", "grade/P43.json", *sorted(files)]


def observe_second_stage(public, audited):
    from tests.bench import v14_program_process, v14_computation_process, v14_construction_process, v14_control_process
    results = {}
    errors = (AssertionError, KeyError, TypeError, ValueError, RuntimeError, OSError)
    def collect(ids, observe):
        if results.keys() & set(ids):
            raise ValueError("Several checkers claim the same M2 responsibility")
        try:
            group = observe()
            values = {k:group[k] for k in ids}
        except errors as exc:
            status = "BLOCKED" if isinstance(exc, NativeAccessUnavailable) else "FAIL"
            detail = dict(observer=list(ids),reason=type(exc).__name__,message=str(exc))
            results.update({k:(status,detail) for k in ids})
            return None
        results.update(values)
        return group

    program = collect(v14_program_process.M2_IDS,lambda: v14_program_process.observe(public,audited=audited))
    computations = collect(v14_computation_process.IDS,lambda: v14_computation_process.observe(public))
    inherited = {k:("NOT_RUN",{}) for k in v14_computation_process.IDS}
    source_program = {k:("NOT_RUN",{}) for k in v14_program_process.REQUIRED}
    collect(v14_construction_process.IDS,lambda: v14_construction_process.observe(public,
            mechanisms=computations if computations is not None else inherited,
            functions=program if program is not None else source_program))
    if (computations is None or program is None) and results["P42"][0] is not True and type(results["P42"][0]) is bool:
        results["P42"] = "NOT_RUN",dict(results["P42"][1],reason="dependent_compression_checks_interrupted")
    if program is None:
        results.update({k:("NOT_RUN",dict(reason="original_program_observer_unavailable")) for k in v14_control_process.IDS})
    else:
        collect(v14_control_process.IDS,lambda: v14_control_process.observe(public,audited,program))
    if results.keys()!=set(M2_PROCESS_IDS):
        raise ValueError("Configured M2 checker coverage differs from actual observers")
    return results


def run_wins(root, task, run, bundle):
    args = SimpleNamespace(agent=task["agent_config"], output=None, bundle=bundle, workers=task["workers"])
    _, campaign = shared_public_campaign(args)
    report = run / "grade/P44.json"
    audit(root, SimpleNamespace(campaign=campaign, output=report, agent=task["agent_config"], bundle=bundle))
    write_json(run / "public/campaign.json", {"directory":str(campaign), "manifest":"manifest.json",
                                            "scope":"per-game replayed transactions and scorecards"})
    evidence = ["grade/P44.json", "public/campaign.json"]
    audited = json.loads(report.read_bytes())
    reasons = {"P44":"required_25_verified_public_wins","P45":"source_outside_revision_and_adopted_port",
               "P46":"complete_ledgers_and_real_online_resumption"}
    for identifier, reason in reasons.items():
        status = audited[identifier]
        append_status(run,identifier,status,evidence,None if status=="PASS" else reason)
    statuses=[audited[k] for k in reasons]
    ledger=json.loads((campaign/"public25.json").read_bytes())
    attempts={row["game_id"]:row.get("selected_attempt") or "" for row in ledger["games"]}
    from tests.bench.v14_acceptance_verdicts import campaign_gate, sample_status

    completed={k:[] for k in M2_PROCESS_IDS}
    eligible=[]
    if audited["fixed_current_build"]:
        for game,record in audited["games"].items():
            if not all(record.get(k) for k in ("official","build_match","effective_profile_match","independent_replay")):
                continue
            if attempts[game] not in ("","transport-retry"):
                raise ValueError("Unknown campaign attempt")
            public=campaign/game/attempts[game]/"public"
            observations=observe_second_stage(public,record)
            eligible.append(game)
            for key,(passed,details) in observations.items():
                path=f"grade/observations/{game}/{key}.json"
                status = sample_status(passed,details)
                write_json(run/path,dict(details,status=status))
                completed[key].append((game,status,path,details))
    invalid = bool(audited.get("unverified") or not audited["fixed_current_build"] or
                   set(audited["games"])-set(eligible))
    blocked, pending = audited.get("blocked_games",{}), audited.get("pending_games",[])
    verdicts = {key:campaign_gate(key,[(g,s,d) for g,s,_,d in rows],invalid=invalid,blocked=blocked,pending=pending or audited.get("awaiting_campaign_seal",False))
                for key,rows in completed.items()}
    # Aliases inherit all of the constituent gates and any rejected observations of their own.
    for alias, dependencies in (("public_program_revision",("P36",)),("abstract_control",("P33","I14"))):
        if verdicts[alias] not in ("FAIL","BLOCKED","NOT_RUN"):
            verdicts[alias] = aggregate_status(verdicts[k] for k in dependencies)
    for key,rows in completed.items():
        verdict = verdicts[key]
        receipt=f"grade/{key}.json"
        write_json(run/receipt,{"current_build":audited["campaign_manifest"]["learning_build"],
            "qualified_source_games":eligible,"observations":[(g,s,p) for g,s,p,_ in rows],"verdict":verdict,
            "blocked_games":blocked,"pending_games":pending,"rejected_games":audited.get("unverified",{})})
        reason = {"FAIL":"original_verification_rejected","UNCOVERED":"insufficient_original_evidence",
                  "BLOCKED":"external_native_prerequisite","NOT_RUN":"incomplete_verification_scope"}.get(verdict)
        append_status(run,key,verdict,[*evidence,receipt,*(p for _,_,p,_ in rows)],reason)
        statuses.append(verdict)
    return STATUS_EXIT[aggregate_status(statuses)]


def main(config, run, *, solver_root=None, campaign=None, replay_workers=1):
    root = (solver_root or Path(__file__).resolve().parents[2]).resolve()
    task = read_task(config)
    if solver_root:
        installed=root/"config"/task["agent_config"].name
        assert sha256_file(installed)==sha256_file(task["agent_config"])
        task["agent_config"]=installed
    suite = read_task(root / "config/acceptance/arc_public25.toml")
    declared = task["offline_bundle"]
    win = task["kind"] == "v14_public_win"
    identifier = "P44" if win else "P43"
    try:
        bundle = official_bundle(root, suite, declared if declared.is_dir() else None)
        if not (bundle/"offline_public_games_manifest.json").is_file() or not (bundle/"environment_files").is_dir():
            raise NativeAccessUnavailable(f"Official offline game bundle is unavailable at {bundle}")
        if win:
            return run_wins(root,task,run,bundle)
        status, reason, evidence = run_replay(root, task, run, bundle, campaign=campaign, workers=replay_workers)
        append_status(run, identifier, status, evidence, reason)
        return STATUS_EXIT[status]
    except (AssertionError, OSError, KeyError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        path = "grade/verification-error.json"
        write_json(run / path, {"type": type(exc).__name__, "message": str(exc)})
        assertions = run / "grade/assertions.jsonl"
        recorded = {row["id"]: row["status"] for row in map(json.loads, assertions.read_text().splitlines())} if assertions.is_file() else {}
        blocked = isinstance(exc, NativeAccessUnavailable)
        members = ("P44", "P45", "P46", *M2_PROCESS_IDS) if win else ("P43",)
        for member in members:
            if member in recorded:
                continue
            if blocked:
                verdict, reason = "BLOCKED", str(exc)
            elif member == identifier:
                verdict, reason = "FAIL", "independent_public_verification_failed"
            else:
                verdict, reason = "NOT_RUN", "dependent_verification_interrupted"
            append_status(run, member, verdict, [path], reason)
            recorded[member] = verdict
        return STATUS_EXIT[aggregate_status([*recorded.values(), "BLOCKED" if blocked else "FAIL"])]


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config",type=Path)
    parser.add_argument("run",type=Path)
    parser.add_argument("--solver-root",type=Path)
    parser.add_argument("--campaign",type=Path)
    parser.add_argument("--replay-workers",type=int,default=1)
    args=parser.parse_args()
    out=args.run.resolve()
    (out/"grade").mkdir(parents=True,exist_ok=True)
    raise SystemExit(main(args.config.resolve(),out,solver_root=args.solver_root,campaign=args.campaign,
                          replay_workers=args.replay_workers))
