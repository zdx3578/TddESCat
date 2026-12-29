"""Sign two disjoint cohorts of newly proposed clicks from one paid public prefix."""
import argparse
from collections import Counter, defaultdict
from contextlib import contextmanager
import gzip
import json
from pathlib import Path
import subprocess
from time import time_ns

from scripts.v21_capture_identity import action_category_identity, file_digest
from scripts.v22_operational import digest, require
from scripts.v22_partial_roles import measure
from scripts.v22_reader_isolation import identity, interval, load, review
from scripts.v22_sdk_branches import TrialEnvironments, read_arm, versions
from scripts.v22_whole_role import combine, compare, discover, edits

ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def native(directory, *, program="v22_whole_role.jl"):
    from tddesc_tools.run import julia_command, julia_environment, runtime_paths

    runtime = runtime_paths(ROOT)
    argv = julia_command(ROOT, runtime, "-O0", str(ROOT/"tests/bench"/program), "--stream")
    with (directory/"compiler.log").open("xb") as log, subprocess.Popen(
            argv, cwd=ROOT, env=julia_environment(runtime), stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=log, text=True) as compiler:
        def issue(*paths):
            compiler.stdin.write(json.dumps(list(map(str, paths)))+"\n")
            compiler.stdin.flush()
            response = compiler.stdout.readline().strip()
            while response and not response.startswith("ISSUED "):
                log.write((response+"\n").encode())
                response = compiler.stdout.readline().strip()
            require(response.startswith("ISSUED ") and response.split()[1] == file_digest(paths[-1]),
                    "missing native whole-frame projection")

        try:
            yield issue
        finally:
            compiler.stdin.close()
            require(compiler.wait() == 0, "native compiler failed")


def seal(path, value, fresh):
    if fresh:
        with path.open("x") as handle:
            json.dump(value, handle, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    require(json.loads(path.read_bytes()) == value, "changed "+path.name)
    return file_digest(path)


def source_prefix(root):
    """No later SDK answer enters the training panel or application."""
    stage = root/"refine"
    prefix = []
    with gzip.open(stage/"new.jsonl.gz", "rb") as stream:
        for line in stream:
            ticket = json.loads(line)["ticket"]
            prefix.append(dict(action=ticket["command"], response=json.loads(next(stream))["reply"]))
    game = ticket["game"]
    stamp = file_digest(stage/"start.json")
    last = prefix[-1]
    event, answer = read_arm(game, prefix[:-1], tuple(last["action"]), stage/"new.jsonl.gz", stamp)
    require(event == load(stage, "attempts")["new"]["record"] and answer == last["response"]
            and event["status"] == "aligned", "unverified introduction")
    panels, binding = load(stage, "panels"), load(stage, "binding")
    require(binding["frame"] == answer["frame"][-1] and binding["menu"] == answer["available_actions"],
            "changed application frame")
    used = {tuple(row["action"]) for row in prefix if row["action"][0]}
    used.update(tuple(a["command"]) for p in panels for a in p["arms"])
    files = {}
    for name in ("readers", "derived", "constructions", "refine"):
        current = root/name
        _, status = identity(current, name)
        files[name] = file_digest(current/"status.json")
        if name == "constructions":
            continue
        key = "plan" if name == "refine" else "schedule"
        signed = load(current, key)
        require(status[key] == file_digest(current/(key+".json")) and
                all(signed["generated"][item] == file_digest(current/item) for item in ("binding.json", "panels.json")),
                "unsigned training inputs or exclusions")
        if name == "refine":
            require(signed["prefix"] == digest(prefix) and signed["seal"] == stamp, "different branch prefix")
        used.update(map(tuple, load(current, "binding")["commands"]))
    request = dict(frame=binding["frame"], menu=binding["menu"], exclude=list(map(list, sorted(used))))
    meta = dict(game=game, source=files, intro=stamp, prefix=digest(prefix), sets=[len(p["arms"]) for p in panels])
    return meta, prefix, panels, request


def compile_plan(directory, compiler, panels, request, *, generate=discover):
    source, target, result = [directory/(name+".json") for name in ("training", "request", "issued")]
    training = seal(source, panels, compiler is not None)
    application = seal(target, request, compiler is not None)
    if compiler is not None:
        compiler(source, target, result)
    issued = json.loads(result.read_bytes())
    expected = dict(training=training, application=application, backend=action_category_identity(),
                    **generate(panels, request))
    require(issued == expected and training == file_digest(source) and application == file_digest(target),
            "changed whole-frame program or inputs")
    return issued, dict(training=training, request=application, issued=file_digest(result))


def charge(directory, sdk, game, prefix, command_list, header, after):
    require(command_list and len(set(map(tuple, command_list))) == len(command_list), "invalid cohort")
    path = directory/"plan.json"
    if sdk is not None:
        launched = time_ns()
    else:
        launched = json.loads(path.read_bytes())["launched"]
    require(launched >= after, "proposal predates the training receipts")
    schedule = seal(path, dict(header, launched=launched, commands=command_list), sdk is not None)
    records, images, arms = [], {}, []
    times = []
    for i, cmd in enumerate(command_list, 1):
        require(file_digest(path) == schedule, "altered branch schedule")
        wire = directory/f"{directory.name}-trial-{i:03d}.jsonl.gz"
        parameters = game, prefix, tuple(cmd), wire, schedule
        if sdk is not None:
            sdk.capture(*parameters)
        record, reply = read_arm(*parameters)
        start, end = interval(wire)
        require(start >= (times[-1][1] if times else launched), "overlapping or premature intervention")
        times.append((start, end))
        aligned = record["status"] == "aligned"
        images[tuple(cmd)] = reply["frame"][-1] if aligned else None
        if aligned:
            arms.append(dict(command=cmd, frames=reply["frame"]))
        records.append(record)
    require(len(list(directory.glob("*.jsonl.gz"))) == len(records), "unregistered intervention")
    require(schedule == file_digest(path), "late alteration")
    stamp = seal(directory/"receipts.json", records, sdk is not None)
    paid = dict(schedule=schedule, receipts=stamp, launched=launched, start=times[0][0], end=times[-1][1],
                attempted=len(records), aligned=len(arms))
    return paid, arms, images


def variants(issued, query):
    claims = defaultdict(list)
    for c in issued["claims"]:
        claims[tuple(c["command"])].append(c)
    rows = {tuple(r["command"]): r for r in issued["forecasts"]}
    invariant, roles, total = [], [], []
    for c in query["commands"]:
        key = tuple(c)
        invariant.append(dict(command=c, **(dict(edits=None) if issued["common"]["missing"] else issued["common"])))
        roles.append(dict(command=c, **combine(query["frame"], [], claims[key])))
        total.append(rows[key])
    return dict(common=invariant, roles=roles, combined=total)


def fit_choice(issued, frame, actual):
    """Fit exact-cover frequencies from aligned first-cohort replies only."""
    proposal = issued["proposal"]
    train = list(map(tuple, proposal["study"]))
    held = list(map(tuple, proposal["held"]))
    require(train == list(actual) and set(train).isdisjoint(held), "calibration leak or lost reply")
    whole = {tuple(r["command"]): r for r in issued["forecasts"]}
    common = None if issued["common"]["missing"] else issued["common"]["edits"]
    groups = defaultdict(Counter)

    def role(key):
        row = whole[key]
        return row["edits"] != common, row["roles"]

    for key, reply in actual.items():
        if reply is None or common is None or whole[key]["edits"] is None:
            continue
        changes = edits(frame, reply)
        match = role(key)
        for bucket in (match, match[:1]):
            groups[bucket].update(n=1, whole=whole[key]["edits"] == changes, common=common == changes)
    forecasts = []
    for cmd in held:
        match = role(cmd)
        bucket = match if match in groups else match[:1]
        seen = groups.get(bucket, Counter())
        choice = None
        if seen["n"] and whole[cmd]["edits"] is not None:
            choice = "common" if seen["common"] > seen["whole"] else "whole"
        forecasts.append(dict(command=list(cmd), key=list(match), depth=len(bucket) if seen else 0,
                              n=seen["n"], whole=seen["whole"], common=seen["common"], choice=choice))
    return forecasts


def apply_choice(issued, fitted):
    require([f["command"] for f in fitted] == issued["proposal"]["held"], "changed forecast order")
    whole = {tuple(r["command"]): r for r in issued["forecasts"]}
    common = None if issued["common"]["missing"] else issued["common"]["edits"]
    rows = []
    for row in fitted:
        cmd = row["command"]
        options = {"whole": whole[tuple(cmd)]["edits"], "common": common, None: None}
        rows.append(dict(command=cmd, edits=options[row["choice"]]))
    return rows


def contrast(query, committed, updated, images):
    prior = variants(committed, query)
    current = variants(updated, query)
    counts = Counter(exact_gained=0, exact_lost=0, dropped=0, gained=0, unknown=0, both=0, repaired=0,
                     regressed=0, different=0, abstained=0)
    example = {}
    for old, new in zip(prior["combined"], current["combined"], strict=True):
        cmd = tuple(new["command"])
        actual = images[cmd]
        if actual is None:
            counts["unknown"] += 1
            continue
        if new["edits"] is None or old["edits"] is None:
            counts["abstained" if new["edits"] == old["edits"] else
                   "dropped" if new["edits"] is None else "gained"] += 1
            continue
        counts["both"] += 1
        if new["edits"] == old["edits"]:
            continue
        counts["different"] += 1
        single = dict(query, commands=[list(cmd)])
        before = compare(single, [old], {cmd: actual})
        after = compare(single, [new], {cmd: actual})
        counts["exact_gained"] += after["exact"] and not before["exact"]
        counts["exact_lost"] += before["exact"] and not after["exact"]
        delta = before["errors"]-after["errors"]
        counts["repaired"] += max(delta, 0)
        counts["regressed"] += max(-delta, 0)
        example.setdefault("gain" if delta > 0 else "loss" if delta < 0 else "tie",
                           dict(issued=old, revised=new, before=before, after=after))
    scores = [dict((k, compare(query, rows, images)) for k, rows in v.items()) for v in (prior, current)]
    before = [c for c in committed["claims"] if tuple(c["command"]) in images]
    after = [c for c in updated["claims"] if tuple(c["command"]) in images]
    coverage = measure(before, before, after, images)
    return dict(initial=scores[0], revised=scores[1], difference=dict(counts), example=example, roles=coverage)


def collect(source, directory, compiler, sdk):
    fresh = compiler is not None
    require(fresh == (sdk is not None), "partial invocation")
    meta, prefix, panels, request = source_prefix(source)
    game = meta["game"]
    commit = (subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
              if fresh else load(directory, "intent")["generator"])
    init = dict(meta, generator=commit, sdk=versions(), ordinary_credit=False, authority=False)
    intent = seal(directory/"intent.json", init, fresh)
    first, second = directory/"study", directory/"held"
    if fresh:
        first.mkdir()
        second.mkdir()
    plan, artifacts = compile_plan(first, compiler, panels, request)
    declared = plan["proposal"]
    study, held = declared["study"], declared["held"]
    require(study and held and set(map(tuple, study)).isdisjoint(map(tuple, held)), "no disjoint cohort")
    origin = max(load(source/k, "status")["ended_ns"] for k in meta["source"])
    paid, arms, actual = charge(first, sdk, game, prefix, study, dict(intent=intent, **artifacts), origin)
    require(len(arms) >= 2, "insufficient aligned interventions")
    q = dict(frame=request["frame"], menu=request["menu"], commands=study)
    initial = {k: compare(q, rows, actual) for k, rows in variants(plan, q).items()}
    require(all(file_digest(first/(k+".json")) == v for k, v in artifacts.items()), "altered first cohort")
    target = dict(q, commands=held)
    fitted = fit_choice(plan, request["frame"], actual)
    choices = apply_choice(plan, fitted)
    fit = seal(second/"calibration.json", dict(source=paid, estimates=fitted, choices=choices), fresh)
    new, revised = compile_plan(second, compiler, [*panels, dict(frame=q["frame"], arms=arms)], target)
    revised["calibration"] = fit
    paid2, _, truth = charge(second, sdk, game, prefix, held,
                             dict(intent=intent, original=artifacts["issued"], previous=paid, **revised), paid["end"])
    require(all(file_digest(arm/(k+".json")) == v for arm, files in ((first, artifacts), (second, revised))
                for k, v in files.items()), "altered issued records")
    unbound = {k: None for k in truth}
    shadow = contrast(target, plan, new, unbound)
    require(shadow["difference"]["unknown"] == len(held), "unobserved reply counted as paid")
    score = contrast(target, plan, new, truth)
    score["calibrated"] = compare(target, choices, truth)
    require(source_prefix(source)[0] == meta and file_digest(directory/"intent.json") == intent, "changed input")
    summary = dict(**init, offered={k: v for k, v in declared.items() if k not in ("study", "held")},
                   common=plan["common"], shared_rules=[r["id"] for r in plan["invariants"]],
                   study=dict(paid=paid, scores=initial, files=artifacts),
                   held=dict(paid=paid2, scores=score, files=revised))
    seal(directory/"summary.json", summary, fresh)
    return summary


def run(source, out):
    from scripts.v22_acceptance import plan, verify_bundle

    games, bundle = plan()
    verify_bundle(bundle, games)
    require(not subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT), "uncommitted trial inputs")
    out.mkdir(parents=True)
    with native(out) as compiler, TrialEnvironments(bundle, out) as sdk:
        return collect(source, out, compiler, sdk)


def inspect(source, out):
    measured = review(*(source/name for name in ("readers", "derived", "constructions", "refine")))
    result = collect(source, out, None, None)
    require(measured["refine"]["source"] == result["source"]["refine"], "changed historical program")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--inspect", action="store_true")
    args = parser.parse_args()
    operation = inspect if args.inspect else run
    result = operation(args.source, args.output)
    print(json.dumps(dict(study=result["study"]["scores"]["combined"], held=result["held"]["scores"]["difference"])))
