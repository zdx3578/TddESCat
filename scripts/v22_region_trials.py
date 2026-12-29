"""Precommit Cartesian holes and separately probe the boundaries of learned response regions."""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess

from scripts.v21_capture_identity import file_digest
from scripts.v22_command_regions import discover, measure, signature, withdraw
from scripts.v22_operational import digest, require
from scripts.v22_reader_isolation import load
from scripts.v22_sdk_branches import TrialEnvironments, versions
from scripts.v22_whole_evidence import actuals, verify as review_source
from scripts.v22_whole_trials import ROOT, charge, compile_plan, native, seal, source_prefix


def prior(source, previous, certificate):
    audit = json.loads(certificate.read_bytes())
    summary = load(previous, "summary")
    meta, prefix, _, request = source_prefix(source)
    identity = file_digest(previous/"summary.json")
    require(identity == audit["projection"] and all(summary[k] == v for k, v in meta.items()),
            "changed history or certified program")
    taken = set(map(tuple, request["exclude"]))
    arms = []
    for name in ("study", "held"):
        stage = previous/name
        paid = summary[name]["paid"]
        require(paid["schedule"] == file_digest(stage/"plan.json") and
                paid["receipts"] == file_digest(stage/"receipts.json"), "unsigned branch history")
        outcomes = actuals(stage, meta["game"], prefix)
        require(taken.isdisjoint(outcomes), "reused historical command")
        taken.update(outcomes)
        arms.extend(dict(command=list(c), frames=frames) for c, frames in outcomes.items() if frames is not None)
    request["exclude"] = list(map(list, sorted(taken)))
    panel = dict(frame=request["frame"], arms=arms)
    return dict(meta, previous=identity, audit=file_digest(certificate)), prefix, panel, request, summary["held"]["paid"]


def scores(issued, frame, answers):
    roles = {tuple(r["command"]): r for r in issued["proposals"]}
    occupied = sorted({roles[k]["kind"] for k in answers})
    split = {kind: measure(issued, frame, {k: v for k, v in answers.items() if roles[k]["kind"] == kind})
             for kind in occupied}
    by_id = {r["id"]: r for r in issued["classes"]}
    examples = {}
    for c, frames in answers.items():
        if frames is None:
            continue
        end, windows = signature(frame, frames)
        case = roles[c]
        group = by_id[case["program"]]
        quality = ("exact" if windows == group["windows"] else
                   "same_endpoint" if end == group["endpoint"] else "contradicted")
        examples.setdefault(quality, dict(**case, actual=digest(windows), endpoint=len(end), phases=list(map(len, windows))))
    return dict(total=measure(issued, frame, answers), by_kind=split, examples=examples)


def challenges(issued, commands):
    lookup = {g["id"]: g for g in issued["classes"]}
    events = issued["events"]
    counts = Counter()
    examples = {}
    for row in issued["proposals"]:
        if tuple(row["command"]) not in commands:
            continue
        members = lookup[row["program"]]["members"]
        for i in row["witness"]:
            removed = [events[i-1]]
            proof = withdraw(issued, row, removed)
            counts[proof["status"]] += 1
            examples.setdefault(proof["status"], dict(proposal=row, removed=removed, after=proof))
        require(withdraw(issued, row, [events[i-1] for i in members])["status"] == "closed",
                "an unsupported command survived")
        counts["all_withdrawn"] += 1
    return dict(checks=dict(counts), examples=examples)


def stage(root, compiler, sdk, game, prefix, panel, request, context, dependency, *, interior):
    if sdk is not None:
        root.mkdir()
    program, files = compile_plan(root, compiler, panel, request, generate=discover)
    commands = [row["command"] for row in program["proposals"] if (row["kind"] != "neighbor") == interior]
    require(commands and set(map(tuple, commands)).isdisjoint(map(tuple, request["exclude"])),
            "missing or previously attempted commands")
    paid, arms, _ = charge(root, sdk, game, prefix, commands, dict(context, previous=dependency, **files),
                           dependency["end"])
    require(all(file_digest(root/(key+".json")) == value for key, value in files.items()), "changed assignment")
    actual = {tuple(c): None for c in commands}
    actual.update({tuple(a["command"]): a["frames"] for a in arms})
    effect = scores(program, panel["frame"], actual)
    require(scores(program, panel["frame"], {c: None for c in actual})["total"]["unknown"] == len(commands),
            "absent evidence counted as a reply")
    report = dict(files=files, paid=paid, scores=effect, dependence=challenges(program, actual),
                  classes=Counter(r["status"] for r in program["classes"]), conflicts=program["quotient"]["conflicts"],
                  disputed=len(program["disputed"]))
    return report, arms, commands, program


def collect(source, previous, certificate, out, compiler, sdk):
    fresh = compiler is not None
    require(fresh == (sdk is not None), "incomplete invocation")
    history, prefix, panel, request, paid = prior(source, previous, certificate)
    game = history["game"]
    commit = (subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
              if fresh else load(out, "intent")["generator"])
    intent = dict(history=history, generator=commit, sdk=versions(), authority=False, ordinary_credit=False)
    header = dict(intent=seal(out/"intent.json", intent, fresh))
    first, arms, commands, old = stage(out/"interior", compiler, sdk, game, prefix, panel, request,
                                       header, paid, interior=True)
    panel = dict(panel, arms=[*panel["arms"], *arms])
    request = dict(request, exclude=sorted([*request["exclude"], *commands]))
    second, replies, _, new = stage(out/"boundary", compiler, sdk, game, prefix, panel, request,
                                    header, first["paid"], interior=False)
    issued = {tuple(r["command"]): r["program"] for r in old["proposals"]}
    changed = {tuple(r["command"]): r["program"] for r in new["proposals"] if r["kind"] == "neighbor"}
    delivered = {tuple(arm["command"]): arm["frames"] for arm in replies}
    current = set(map(tuple, commands))
    created = {k: delivered.get(k) for k in changed if k not in issued}
    feedback = dict(new=len(created), results=scores(new, panel["frame"], created),
                    altered=sum(c in issued and issued[c] != program for c, program in changed.items()),
                    withdrawn=sum(c not in changed and c not in current for c in issued))
    require(file_digest(previous/"summary.json") == history["previous"] and
            file_digest(certificate) == history["audit"] and source_prefix(source)[0]["prefix"] == history["prefix"],
            "changed trial authority")
    result = dict(**intent, interior=first, boundary=second, feedback=feedback)
    seal(out/"summary.json", result, fresh)
    return result


def run(source, previous, certificate, out):
    from scripts.v22_acceptance import plan, verify_bundle

    games, bundle = plan()
    verify_bundle(bundle, games)
    require(not subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT), "uncommitted trial inputs")
    out.mkdir(parents=True)
    with native(out, program="v22_command_regions.jl") as compiler, TrialEnvironments(bundle, out) as sdk:
        return collect(source, previous, certificate, out, compiler, sdk)


def inspect(source, previous, certificate, out):
    seal(certificate, review_source(source, previous), False)
    return collect(source, previous, certificate, out, None, None)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--previous", required=True, type=Path)
    parser.add_argument("--certificate", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--inspect", action="store_true")
    args = parser.parse_args()
    result = (inspect if args.inspect else run)(args.source, args.previous, args.certificate, args.output)
    print(json.dumps([result[name]["scores"]["total"] for name in ("interior", "boundary")]))
