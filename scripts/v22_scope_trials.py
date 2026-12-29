"""Freeze a revised scope. Test it one action beyond the training branches."""
from collections import Counter
import json
from time import monotonic_ns

from scripts import v22_reader_branches as branches
from scripts.v21_capture_identity import file_digest
from scripts.v21_collect import save
from scripts.v22_fresh_readers import candidate_rows, evidence, prepare
from scripts.v22_operational import require, digest
from scripts.v22_reader_receipts import source_binding, verified
from scripts.v22_sdk_branches import TrialEnvironments, read_arm
from scripts.v22_transfer_plan import checked, settle
from tests.bench.v22_partition_audit import kernel
from tests.bench.v22_reader_audit import words
from tests.bench.v22_scope_audit import train, apply, training


def unrefined(definitions, questions):
    estimates = []
    for r in definitions:
        lookup = {tuple(k): v for k, v in r["action"]}
        estimates.append([lookup.get(word) for word in words(questions, r["key"])])
    return [gs[0] if all(x == gs[0] for x in gs) else None for gs in zip(*estimates, strict=True)]


def select(questions, guesses):
    for i, (q, guess) in enumerate(zip(questions, guesses, strict=True)):
        if guess is not None and guess != q["before"]:
            return dict(index=i, command=[6, *q["click"]], goals=guess, members=q["members"])
    raise ValueError("no supported change to test")


def compare(questions, old, revised, answers):
    counters = Counter()
    for q, original, current, observed in zip(questions, old, revised, answers, strict=True):
        counters["questions"] += 1
        if observed is None:
            counters["incomparable"] += 1
            continue
        if original is None or current is None:
            counters["unknown"] += 1
        if original == observed:
            counters["both" if current == observed else "lost"] += 1
        elif current == observed:
            counters["recovered"] += 1
        else:
            counters["neither"] += 1
        if current == observed:
            counters["holds" if q["before"] == observed else "changes"] += 1
        elif current is not None:
            counters["wrong"] += 1
    return counters


def execute(ctx, source):
    out = ctx.output
    data = verified(source, consumer=out, stage="refine")
    inputs = {k: data[k] for k in ("source", "commit", "seal", "arms", "binding")}
    panel = data["interventions"]
    inputs["interventions"] = digest(panel)
    save(out/"source.json", inputs)
    cut = data["cut"]
    game = data["game"]
    prefix = data["prefix"]
    questions, defs = data["questions"], data["definitions"]
    frames, rows = training(data)
    with kernel(ctx.settings) as (ask, before):
        model = train(ask, defs, frames, rows, cut["train"]["shape"])
        check = apply(ask, model, frames[-1], questions)
        require(check["forecasts"] == data["answers"], "revised action lost training evidence")
        ordinary = unrefined(defs, questions)
        old = select(questions, ordinary)
        new = select(questions, check["forecasts"])
        reserved = [root for root in data["roots"] if root != new["members"][0]]
        require(len(reserved)+1 == len(data["roots"]), "unplanned binding")
    start = dict(inputs=inputs, training=digest(rows), objects=reserved, method=model["summary"], replay=check,
                 prefix=digest(prefix), old=old, new=new, original=ordinary)
    save(out/"start.json", start)
    seal = file_digest(out/"start.json")
    beginning = monotonic_ns()
    with TrialEnvironments(ctx.bundle, out) as sdk:
        admission = {}
        for name, case in (("old", old), ("new", new)):
            wire = out/(name+".jsonl.gz")
            params = game, prefix, tuple(case["command"]), wire, seal
            sdk.capture(*params)
            record, result = read_arm(*params)
            require(record["status"] == "aligned", "training branch not reproducible")
            value = evidence(questions[case["index"]], result["frame"][-1])
            require(value == data["answers"][case["index"]], "same-prefix non-reproduction")
            admission[name] = dict(record=record, actual=value, fit=value == case["goals"])
        save(out/"attempts.json", admission)
        # The introduction deliberately repeats a closed arm. No score
        # from it enters the previously unobserved continuation.
        continuation = prefix + [dict(action=new["command"], response=result)]
        setup = prepare(dict(cut, unseen=dict(roots=reserved)), prefix[-1], result,
                        {tuple([6, *q["click"]]) for q in questions})
        candidates = candidate_rows(cut["train"], result["frame"][-1], reserved)
        require(setup["questions"] == candidates and result["state"] == "NOT_FINISHED", "binding changed")
        with kernel(ctx.settings) as (ask, after):
            rebound = train(ask, defs, frames, rows, cut["train"]["shape"])
            require(rebound["summary"] == model["summary"], "changed program at restart")
            planned = apply(ask, rebound, result["frame"][-1], candidates)
        commands = setup["commands"]
        original = unrefined(defs, candidates)
        generated = branches.schedule(ctx, continuation, commands, extra=panel)
        roles = checked(out, generated, components=True)
        plan = dict(seal=seal, admission=file_digest(out/"attempts.json"), prefix=digest(continuation), generated=generated,
                    scope=roles.commitment, revised=planned, unrefined=original, **setup)
        save(out/"plan.json", plan)
        schedule = file_digest(out/"plan.json")
        trials = []
        for i, command in enumerate(commands):
            require(file_digest(out/"plan.json") == schedule, "changed predictions before launch")
            path = out/f"trial-{i+1:03d}.jsonl.gz"
            args = game, continuation, tuple(command), path, schedule
            sdk.capture(*args)
            r, _ = read_arm(*args)
            trials.append(r)
            save(out/"progress.json", trials)
    require(file_digest(out/"start.json") == seal and file_digest(out/"plan.json") == schedule
            and file_digest(out/"attempts.json") == plan["admission"] and
            json.loads((out/"progress.json").read_bytes()) == trials, "changed trial ledger")
    for name, case in (("old", old), ("new", new)):
        record, observed = read_arm(game, prefix, tuple(case["command"]), out/(name+".jsonl.gz"), seal)
        require(record == admission[name]["record"], "changed training replay")
        if name == "new":
            require(observed == continuation[-1]["response"], "changed continuation")
    images = {}
    for command, meta in zip(commands, trials, strict=True):
        record, observed = read_arm(game, continuation, tuple(command), out/meta["arm"], schedule)
        require(record == meta, "changed trial bytes")
        images[tuple(command[1:])] = observed["frame"][-1] if record["status"] == "aligned" else None
    answers = [evidence(q, images[tuple(q["click"])]) if images[tuple(q["click"])] is not None else None
               for q in candidates]
    counts = compare(candidates, original, planned["forecasts"], answers)
    programs = branches.verified(out, continuation, commands, generated, extra=panel)
    replies = {(6, *xy): frame for xy, frame in images.items()}
    transfers = [branches.measure([rows], replies) for rows in programs]
    require(all(file_digest(out/name) == claimed for name, claimed in generated.items()), "changed signed role file")
    scope = settle(roles, plan["scope"], replies)
    save(out/"outcomes.json", dict(answers=answers, counts=counts, trials=trials, generated=transfers, scope=scope))
    require(source_binding(source, out, "refine") == data["binding"] and
            json.loads((out/"source.json").read_bytes()) == inputs, "scope build changed after replay")
    summary = model["summary"]
    return dict(generated=transfers, scope=scope, source=inputs, reproduced=admission, changed=old["command"] != new["command"],
                entry=seal, plan=schedule, levels=summary["depth"], aliases=summary["concrete_explanations"],
                solutions=summary["work"]["solutions"], verified_prefix=sum(t["verified"] for t in trials),
                confirmed=sum(t["status"] == "aligned" for t in trials), branches=len(commands), counts=counts,
                training_rows=len(rows), objects=len(reserved), procedure=before, consumption=after,
                elapsed_ns=monotonic_ns()-beginning, authorized=False, ordinary_credit=False)
