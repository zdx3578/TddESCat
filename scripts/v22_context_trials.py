"""Freeze intervention choices and revisit all selected commands on adjacent, independently verified prefixes."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import subprocess

from scripts.v21_capture_identity import file_digest
from scripts.v22_context_regions import discover, grade, apply
from scripts.v22_operational import digest, require
from scripts.v22_reader_isolation import load
from scripts.v22_region_trials import inspect as review_regions
from scripts.v22_sdk_branches import TrialEnvironments, read_arm, versions
from scripts.v22_whole_evidence import actuals
from scripts.v22_whole_trials import ROOT, charge, compile_plan, native, seal, source_prefix


def source_material(source, previous, certificate, cases):
    """Select an already received predecessor, then bind the exact response in every later SDK instance."""
    summary = load(cases, "summary")
    meta, prefix, history, _ = source_prefix(source)
    evidence = summary["history"]
    require(all(evidence[k] == v for k, v in meta.items()) and file_digest(certificate) == evidence["audit"] and
            file_digest(previous/"summary.json") == evidence["previous"], "different receipt history")
    stage = cases/"boundary"
    report = summary["boundary"]
    require(all(file_digest(stage/(k+".json")) == v for k, v in report["files"].items()) and
            file_digest(stage/"plan.json") == report["paid"]["schedule"] and
            file_digest(stage/"receipts.json") == report["paid"]["receipts"], "changed boundary source")
    program = load(stage, "issued")
    basis = {k: v for k, v in program.items() if k not in ("backend", "training", "application")}
    panel, query = load(stage, "training"), load(stage, "request")
    count = len(panel["arms"])
    responses = actuals(stage, meta["game"], prefix)
    require(count == len(program["commands"]) and all(f is not None for f in responses.values()),
            "unsettled boundary comparison")
    panel["arms"].extend(dict(command=list(c), frames=frames) for c, frames in responses.items())
    baseline = [c for c in program["classes"] if c["status"] == "baseline"]
    require(len(baseline) == 1, "missing common transition")
    origin = min(baseline[0]["members"])-1
    arm = panel["arms"][origin]
    first = previous/"study"
    plan = load(first, "plan")
    records = load(first, "receipts")
    paid = load(previous, "summary")["study"]["paid"]
    require(file_digest(first/"plan.json") == paid["schedule"] and file_digest(first/"receipts.json") ==
            paid["receipts"] and origin < len(records) and plan["commands"][origin] == arm["command"],
            "missing public prefix extension")
    wire = first/f"study-trial-{origin+1:03d}.jsonl.gz"
    event, reply = read_arm(meta["game"], prefix, tuple(arm["command"]), wire, paid["schedule"])
    require(event == records[origin] and event["status"] == "aligned" and reply["frame"] == arm["frames"] and
            query["menu"] == reply["available_actions"], "incompatible public transition")
    later = [*prefix, dict(action=arm["command"], response=reply)]
    training = dict(panel=panel, history=history, count=count)
    request = dict(query, following=reply["frame"][-1])
    header = dict(game=meta["game"], prefix=digest(prefix), later=digest(later), command=arm["command"],
                  event=event, original=digest(basis), source=file_digest(cases/"summary.json"))
    return header, prefix, later, training, request, program, report["paid"]["end"]


def trace_damage(before, prior, panel, count, current):
    """Separate loss of a formerly correct window from endpoint pixel cost."""
    old = {tuple(r["command"]): r for r in prior["proposals"] if r["kind"] == "neighbor"}
    classes = {r["id"]: r for r in prior["classes"]}
    baseline = dict(endpoint=prior["common"], windows=[prior["common"]])
    used = Counter(i for r in current["policy"]["rows"] for i in r["teachers"])
    actual = defaultdict(Counter)
    examples = {}
    for i, row in enumerate(panel["arms"][count:], count+1):
        role = old[tuple(row["command"])]
        hypothesis = classes[role["program"]]
        raw = grade(before, baseline, row["frames"])
        out = grade(before, hypothesis, row["frames"])
        kind = "supported" if out["window"] else "regressed" if raw["window"] else "neither"
        actual[kind].update(cases=1, prior_errors=raw["errors"], predicted_errors=out["errors"],
                            lost_endpoints=raw["endpoint"] and not out["endpoint"],
                            teachers=i in used, references=used[i])
        examples.setdefault(kind, dict(command=row["command"], role=role["program"], cause=current["current"]["events"][i-1],
                                       previous=raw, delivered=out))
    return dict(counts={k: dict(v) for k, v in actual.items()}, examples=examples)


def compare(frame, source, rows, policy, actual, common, original, events):
    """Each branch uses exactly one order. Grade the overlap on identical public replies."""
    active = {r["id"]: r for r in rows}
    fixed = {r["id"]: r for r in original}
    inputs = {tuple(r["command"]): r for r in policy["rows"]}
    require(list(inputs) == list(actual) and list(inputs) == list(dict.fromkeys(map(tuple,
            policy["selected"]+policy["without"]))) and len(policy["selected"]) == len(policy["without"]),
            "unfrozen intervention order")
    base = dict(endpoint=common, windows=[common])
    groups = defaultdict(Counter)
    uses = []
    for cmd, frames in actual.items():
        bound = inputs[cmd]
        estimates = {k: grade(frame, active[k], frames) for k in bound["expected"]}
        single = len(estimates) == 1
        answer = next(iter(estimates.values())) if single else None
        prior = grade(frame, active[bound["prior"][0]], frames) if bound["prior"] else None
        copied = grade(source, fixed[bound["expected"][0]], frames) if single else None
        control = grade(frame, base, frames)
        teachers = [events[i-1] for i in bound["teachers"]]
        uses.append(dict(**bound, sources=teachers, programs=estimates, nominal=prior, copied=copied,
                         baseline=control, observed=digest(frames) if frames else None))

        def record(group, claim):
            counts = groups[group]
            counts.update(issued=1)
            if frames is None:
                counts.update(unknown=1)
                return
            if claim is None:
                counts.update(disputed=1, explained=any(v["window"] for v in estimates.values()))
                return
            counts.update(known=1, endpoint=claim["endpoint"], window=claim["window"], errors=claim["errors"],
                          baseline_window=control["window"], baseline_endpoint=control["endpoint"],
                          baseline_errors=control["errors"])

        record("all", answer)
        record(bound["kind"], answer)
        if list(cmd) in policy["selected"]:
            record("selected", answer)
            record("selected_without_transport", copied)
            if bound["kind"] == "revised":
                record("without_revision", prior)
        if list(cmd) in policy["without"]:
            record("without", prior)
    return dict(scores={k: dict(v) for k, v in groups.items()}, uses=uses)


def collect(source, previous, certificate, cases, out, compiler, sdk):
    fresh = compiler is not None
    require(fresh == (sdk is not None), "partial invocation")
    header, prefix, later, training, request, prior, closed = source_material(source, previous, certificate, cases)
    commit = (subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
              if fresh else load(out, "intent")["generator"])
    intent = dict(**header, generator=commit, ordinary_credit=False, authority=False, sdk=versions())
    start = seal(out/"intent.json", intent, fresh)
    generated, files = compile_plan(out, compiler, training, request, generate=discover)
    policy = generated["policy"]
    commands = [r["command"] for r in policy["rows"]]
    known = set(map(tuple, request["exclude"])) | set(map(tuple, generated["current"]["commands"]))
    require(commands and header["original"] == generated["original"] and known.isdisjoint(map(tuple, commands)),
            "used or changed command evidence")
    old, new = request["frame"], request["following"]
    require(apply(old, generated["before"]) == new, "unqualified prefix extension")
    damage = trace_damage(old, prior, training["panel"], training["count"], generated)
    decisions = dict(intent=start, files=files, receipt_sources=damage, commands=commands, selected=policy["selected"],
                     without=policy["without"], contexts=[header["prefix"], header["later"]])
    sealed = seal(out/"decisions.json", decisions, fresh)
    activated = [c for c in policy["selected"] if c not in policy["without"]]
    result = dict(**intent, files=files, decisions=sealed, activated=activated, damage=damage)
    current = generated["current"]
    for name, opening, frame, programs, common in (("prior", prefix, old, current["classes"], generated["before"]),
                                                    ("later", later, new, generated["advanced"], generated["after"])):
        stage = out/name
        if fresh:
            stage.mkdir()
        require(all(file_digest(out/(key+".json")) == value for key, value in files.items()) and
                file_digest(out/"decisions.json") == sealed, "altered prediction")
        paid, arms, _ = charge(stage, sdk, header["game"], opening, commands,
                               dict(decisions=sealed, prefix=digest(opening)), closed)
        actual = {tuple(c): None for c in commands}
        actual.update({tuple(a["command"]): a["frames"] for a in arms})
        scores = compare(frame, old, programs, policy, actual, common, current["classes"], current["events"])
        result[name] = dict(paid=paid, **scores)
        closed = paid["end"]
    require(header["source"] == file_digest(cases/"summary.json") and file_digest(out/"decisions.json") == sealed
            and all(file_digest(out/(key+".json")) == value for key, value in files.items()), "changed plan")
    seal(out/"summary.json", result, fresh)
    return result


def run(source, previous, certificate, cases, out):
    from scripts.v22_acceptance import plan, verify_bundle

    games, bundle = plan()
    verify_bundle(bundle, games)
    require(not subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT), "uncommitted trial inputs")
    out.mkdir(parents=True)
    with native(out, program="v22_context_regions.jl") as compiler, TrialEnvironments(bundle, out) as sdk:
        return collect(source, previous, certificate, cases, out, compiler, sdk)


def inspect(source, previous, certificate, cases, out):
    review_regions(source, previous, certificate, cases)
    return collect(source, previous, certificate, cases, out, None, None)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--previous", required=True, type=Path)
    parser.add_argument("--certificate", required=True, type=Path)
    parser.add_argument("--cases", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--inspect", action="store_true")
    args = parser.parse_args()
    report = (inspect if args.inspect else run)(args.source, args.previous, args.certificate, args.cases, args.output)
    print(json.dumps([report[name]["scores"]["selected"] for name in ("prior", "later")]))
