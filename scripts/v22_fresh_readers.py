"""Official precommitted branches for a generated program, outside dispatch authority."""
from collections import Counter
import json
from time import monotonic_ns

from scripts import v22_reader_branches as branches
from scripts.v21_capture_identity import file_digest
from scripts.v21_collect import save
from scripts.v22_sdk_branches import TrialEnvironments, read_arm, versions, RESET
from scripts.v22_operational import require, digest
from tests.bench.v22_partition_audit import kernel
from tests.bench.v22_reader_audit import frozen, predict
from tests.bench.v22_task_cut import freeze, verify, archive, row, novel_scope


def candidate_rows(train, frame, origins):
    out = []
    for u, v in origins:
        sites = [(u+x, v+y) for x, y, _ in train["shape"]]
        for dx, dy in train["offsets"]:
            point = u+dx, v+dy
            out.append(row(frame, sites, point))
    return out


def evidence(question, end):
    return [end[y][x] for x, y in question["members"]]


def scores(plans, questions, answers):
    require(len(answers) == len(questions) and len(plans) == len({p["definition"] for p in plans}),
            "missing question or duplicate program")
    counts = {}
    for p in plans:
        result = Counter()
        for q, guess, truth in zip(questions, p["guesses"], answers, strict=True):
            result["opportunities"] += 1
            if truth is None:
                result["incomparable"] += 1
            elif guess is None:
                result["unknown"] += 1
            elif guess == truth:
                result["holds" if truth == q["before"] else "changes"] += 1
            else:
                result["wrong"] += 1
        counts[p["definition"]] = result
    return counts


def prepare(cut, initial, current, old_commands):
    before = initial["response"]
    require(current and current["state"] == "NOT_FINISHED" and 6 in current["available_actions"]
            and current["levels_completed"] == before["levels_completed"], "no comparable click after branch")
    image = current["frame"][-1]
    # The roots came from the sealed public prefix. A new object after the
    # introductory action cannot be silently added to the test.
    roots = cut["unseen"]["roots"]
    visible = novel_scope(cut["train"], image)
    require(all(x in visible for x in roots), "planned binding lost before the test")
    questions = candidate_rows(cut["train"], image, roots)
    commands = []
    for q in questions:
        cmd = [6, *q["click"]]
        if cmd not in commands:
            commands.append(cmd)
    return dict(roots=roots, questions=questions, commands=commands,
                historical_commands=[cmd for cmd in commands if tuple(cmd) in old_commands])


def expanded_scope(cut, history):
    """First pre-action image with distinct, previously unused complete bindings."""
    seen = cut["unseen"]["roots"]
    for n, turn in enumerate(history[:-1], 1):
        before = turn["response"]
        if before["state"] != "NOT_FINISHED" or 6 not in before["available_actions"]:
            continue
        frame = before["frame"][-1]
        groups = [o for o in novel_scope(cut["train"], frame) if o not in seen]
        if len(groups) < 2:
            continue
        used, disjoint = set(), []
        for u, v in groups:
            sites = {(u+i, v+j) for i, j, _ in cut["train"]["shape"]}
            if used.isdisjoint(sites):
                disjoint.append([u, v])
                used.update(sites)
        if len(disjoint) >= 2:
            return history[:n], disjoint, history[n]["action"]
    raise ValueError("no independent binding on any pre-action image")


def derived_predictions(ask, model, questions, admitted=None):
    from tests.bench.v22_derived import consume, derive
    from tests.bench.v22_reader_audit import words
    usable = [r for r in model["recipes"] if r["sufficient"]]
    codes = [r["code"] for r in usable]
    generation, families = derive(ask, codes, [[1] for _ in codes])
    require(len(families) < len(codes) and any(f["parameters"] for f in families), "no common operation")
    if admitted is not None:
        require(digest(families) == admitted, "changed derived program")
    columns, cost = consume(ask, generation, list(range(1, len(codes)+1)), codes, questions)
    proposals = []
    for r, column in zip(usable, columns, strict=True):
        require(column == words(questions, r["key"]), "different projection on rebinding")
        action = {tuple(k): v for k, v in r["action"]}
        proposals.append(dict(definition=r["definition"], key=r["key"], guesses=[action.get(v) for v in column]))
    require(cost["executed"] < cost["expanded"], "no shared work")
    return proposals, dict(templates=families, cost=cost)


def expanded_prefix(ask, cut, model, history):
    scope, roots, old = expanded_scope(cut, history)
    # Use the first disjoint binding only to establish a new public prefix.
    # All remaining bindings were reserved before its response is available.
    anchor, *reserved = roots
    questions = candidate_rows(cut["train"], scope[-1]["response"]["frame"][-1], [anchor])
    proposals, proof = derived_predictions(ask, model, questions)
    for i, q in enumerate(questions):
        guesses = [p["guesses"][i] for p in proposals]
        cmd = [6, *q["click"]]
        if cmd != old and guesses[0] is not None and guesses[0] != q["before"] and all(g == guesses[0] for g in guesses):
            return scope, dict(first=cmd, roots=reserved, archived_next=old, anchor=anchor,
                               steps=len(scope), prefix=digest(scope), guesses=guesses, expected=guesses[0],
                               introduction=q, derivation=proof)
    raise ValueError("no supported novel command for the first binding")


def execute(ctx):
    out, settings = ctx.output, ctx.settings
    cut_path = out/"cut"
    freeze(cut_path)
    cut = verify(cut_path)
    source = cut["source"]
    game = source["game"]
    history = list(archive(game, source["prefix"]))
    old_commands = {tuple(q["action"]) for q in history}
    # The entire answer vector in the original log belongs to the auditor.
    # Only the 22 previously confirmed interventions enter discovery.
    with kernel(settings) as (ask, discovery):
        model = frozen(ask, cut["train"]["rows"])
        derived = ctx.stage == "derived"
        if derived:
            beginning, branch_plan = expanded_prefix(ask, cut, model, history)
        else:
            beginning = [dict(action=RESET, response=history[0]["response"])]
            branch_plan = cut["unseen"]
    save(out/"definition.json", model)
    model_digest = file_digest(out/"definition.json")
    start = dict(program=model_digest, sdk=versions(), entrypoint="PublicSDK", source=source, cut=file_digest(cut_path/"seal.json"), branch=branch_plan)
    save(out/"entry.json", start)
    preparation = file_digest(out/"entry.json")
    command = tuple(branch_plan["first"])
    require(command != tuple(history[len(beginning)]["action"]), "repeated old prefix")
    with TrialEnvironments(ctx.bundle, out) as sessions:
        wire = out/"branch.jsonl.gz"
        sessions.capture(game, beginning, command, wire, preparation)
        intro, current = read_arm(game, beginning, command, wire, preparation)
        save(out/"intro.json", intro)
        require(intro["status"] == "aligned", "new prefix not aligned")
        anchor_hit = None
        if derived:
            anchor_hit = evidence(branch_plan["introduction"], current["frame"][-1]) == branch_plan["expected"]
        tests = prepare(dict(cut, unseen=branch_plan), beginning[-1], current, old_commands)
        prefix = beginning + [dict(action=command, response=current)]
        # A clean worker has no access to the training session.
        with kernel(settings) as (ask, interpretation):
            frozen_model = json.loads((out/"definition.json").read_bytes())
            require(frozen_model == json.loads(json.dumps(model)), "program changed on restart")
            if derived:
                admitted = digest(branch_plan["derivation"]["templates"])
                predictions, proof = derived_predictions(ask, frozen_model, tests["questions"], admitted)
            else:
                predictions, proof = predict(ask, frozen_model, tests["questions"]), None
        generated = branches.schedule(ctx, prefix, tests["commands"])
        schedule = dict(preparation=preparation, prefix=digest(prefix), branch=intro["sha256"], generated=generated,
                        predictions=predictions, derivation=proof, **tests)
        save(out/"schedule.json", schedule)
        seal = file_digest(out/"schedule.json")
        start_ns = monotonic_ns()
        trials = []
        for i, cmd in enumerate(tests["commands"]):
            require(file_digest(out/"schedule.json") == seal, "changed forecasts")
            filename = out/(f"trial-{i+1:03d}.jsonl.gz")
            sessions.capture(game, prefix, tuple(cmd), filename, seal)
            meta, _ = read_arm(game, prefix, tuple(cmd), filename, seal)
            trials.append(dict(command=cmd, file=filename.name, **meta))
            save(out/"progress.json", trials)
        elapsed_ns = monotonic_ns()-start_ns
    require(file_digest(out/"definition.json") == model_digest and file_digest(out/"entry.json") == preparation
            and file_digest(out/"schedule.json") == seal and verify(cut_path) == cut, "mutated experiment")
    # Discard branch verdicts and repeat the independent check from request and response bytes.
    branch, first = read_arm(game, beginning, command, out/"branch.jsonl.gz", preparation)
    require(first == current and branch == intro and len(predictions) == model["sufficient"], "post-selection")
    replies = {}
    for i, cmd in enumerate(tests["commands"]):
        r = trials[i]
        meta, reply = read_arm(game, prefix, tuple(cmd), out/r["file"], seal)
        require(r == dict(command=cmd, file=r["file"], **meta), "arm changed")
        replies[tuple(cmd[1:])] = reply["frame"][-1] if meta["status"] == "aligned" else None
    require(len({t["arm"] for t in trials+[intro]}) == 1+len(trials), "shared SDK ledger")
    answers = [None if replies[tuple(q["click"])] is None else evidence(q, replies[tuple(q["click"])])
               for q in tests["questions"]]
    counts = scores(predictions, tests["questions"], answers)
    programs = branches.verified(out, prefix, tests["commands"], generated)
    transfer = branches.measure(programs, {(6, *point): frame for point, frame in replies.items()})
    save(out/"outcomes.json", dict(answers=answers, forecasts=counts, trials=trials, generated=transfer))
    return dict(generated=transfer, entry=preparation, schedule=seal, definition=model_digest, branches=len(trials),
                verified_prefix=sum(t["verified"] for t in trials), questions=len(answers),
                historical_command_overlap=len(tests["historical_commands"]),
                confirmed=sum(t["status"] == "aligned" for t in trials),
                rivals=len(counts), scores=counts, skipped_ordinary_credit=True,
                bindings=len(tests["roots"]), anchor_hit=anchor_hit,
                derived_work=proof["cost"] if derived else None,
                elapsed_ns=elapsed_ns, discovery=discovery, interpretation=interpretation,
                published=False, authority=False)
