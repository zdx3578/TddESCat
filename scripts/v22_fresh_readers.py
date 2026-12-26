"""Official precommitted branches for a generated program, outside dispatch authority."""
from collections import Counter
import json
from time import monotonic_ns

from scripts.v21_capture_identity import file_digest
from scripts.v21_collect import save
from scripts.v22_forks import capture_arm, read_arm, official, RESET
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
    # The roots came from the public reset. A new object after the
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
    save(out/"definition.json", model)
    model_digest = file_digest(out/"definition.json")
    start = dict(program=model_digest, source=source, cut=file_digest(cut_path/"seal.json"), branch=cut["unseen"])
    save(out/"entry.json", start)
    preparation = file_digest(out/"entry.json")
    beginning = [dict(action=RESET, response=history[0]["response"])]
    command = tuple(cut["unseen"]["first"])
    require(command != tuple(history[1]["action"]), "repeated old prefix")
    with official(ctx.bundle, out) as server:
        wire = out/"branch.jsonl.gz"
        capture_arm(server, game, beginning, command, wire, preparation)
        intro, current = read_arm(game, beginning, command, wire, preparation)
        save(out/"intro.json", intro)
        require(intro["status"] == "aligned", "new prefix not aligned")
        tests = prepare(cut, beginning[0], current, old_commands)
        prefix = beginning + [dict(action=command, response=current)]
        # A clean worker has no access to the training session.
        with kernel(settings) as (ask, interpretation):
            frozen_model = json.loads((out/"definition.json").read_bytes())
            require(frozen_model == json.loads(json.dumps(model)), "program changed on restart")
            predictions = predict(ask, frozen_model, tests["questions"])
        schedule = dict(preparation=preparation, prefix=digest(prefix), branch=intro["sha256"],
                        predictions=predictions, **tests)
        save(out/"schedule.json", schedule)
        seal = file_digest(out/"schedule.json")
        start_ns = monotonic_ns()
        trials = []
        for i, cmd in enumerate(tests["commands"]):
            require(file_digest(out/"schedule.json") == seal, "changed forecasts")
            filename = out/(f"trial-{i+1:03d}.jsonl.gz")
            capture_arm(server, game, prefix, tuple(cmd), filename, seal)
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
    require(len({t["card"] for t in trials+[intro]}) == len({t["guid"] for t in trials+[intro]})
            == 1+len(trials), "branch environments reused")
    answers = [None if replies[tuple(q["click"])] is None else evidence(q, replies[tuple(q["click"])])
               for q in tests["questions"]]
    counts = scores(predictions, tests["questions"], answers)
    save(out/"outcomes.json", dict(answers=answers, forecasts=counts, trials=trials))
    return dict(entry=preparation, schedule=seal, definition=model_digest, branches=len(trials),
                verified_prefix=sum(t["verified"] for t in trials), questions=len(answers),
                historical_command_overlap=len(tests["historical_commands"]),
                confirmed=sum(t["status"] == "aligned" for t in trials),
                rivals=len(counts), scores=counts, skipped_ordinary_credit=True,
                elapsed_ns=elapsed_ns, discovery=discovery, interpretation=interpretation,
                published=False, authority=False)
