"""Freeze all eligibility decisions, native diagrams and physical command proposals before SDK replay."""

from collections import Counter
from pathlib import Path
import argparse
import resource
import time

from tests.bench import v21_inverse_review as inverse
from tests.bench import v21_control_cap_inputs as inputs
from tests.bench import v21_control_cap_native as native
from tests.bench import v21_control_cap_plans as planner
from tests.bench import v21_control_cap_wire as wire
from tests.bench.v21_unseen_protocol import digest, require, save


SCHEMA = "prefix-permutation-control-v1"
ARTIFACTS = ("opportunities.jsonl.gz", "control.jsonl.gz", "native.jsonl.gz", "frozen.tsv.gz", "paths.tsv.gz")


def sources(args):
    here = Path(__file__).resolve().parent
    files = [here/("v21_control_cap_"+p) for p in
             ("export.jl", "binding.g", "inputs.py", "native.py", "plans.py", "wire.py", "freeze.py")]
    files += [args.project/"tests/bench"/p for p in ("v21_unseen_protocol.py", "v21_cap_stream.py",
                                                      "v21_inverse_review.py", "v21_inverse_review.g")]
    require(Path(inverse.__file__).resolve() == files[-2].resolve(), "wrong native driver")
    files.append(args.project/"config/v21_local_run.toml")
    project = args.source/"julia/TddESCat"
    code = [*sorted((project/"src").rglob("*.jl")), project/"Project.toml", project/"Manifest.toml"]
    return dict(issuer={p.name: digest(p) for p in files}, julia=digest(args.julia), gap=digest(args.gap),
                package={str(p.relative_to(project)): digest(p) for p in code})


def identity(args, origin):
    return dict(schema=SCHEMA, origin=origin, code=sources(args), series=list(args.series), limit=args.states,
                alternatives=args.alternatives, selection="first-change-or-paired", scope="development")


def issue(actor, cap, meta, archive, model, anchor, config, tables, epoch, totals):
    arm = anchor["arm"]
    q = model["goals"][anchor["rank"]-1]
    counts = planner.graph_size(model, q)
    if counts > config["limit"]:
        totals["unresolved"] += 1
        return dict(**anchor, states=counts, status="state_budget", branches=[])
    labels, support = native.explain(cap, model, archive)
    domain = planner.graph(model, q)
    graph_key, layers = cap.layers(domain)
    answer, requests = planner.policy(domain, q, layers)
    totals["reachable" if answer["distance"] >= 0 else "blocked"] += 1
    totals["satisfied"] += answer["distance"] == 0
    initial = wire.initial(model, archive[meta["index"]][1])
    choices = []
    for number, (keys, roles) in enumerate(sorted(requests.items()), 1):
        forecasts = actor.predict(meta["index"], arm, keys)
        occupied = wire.agreement(model, q, keys, forecasts)
        proof = native.forecast_witnesses(cap, model, q, labels, keys, initial, forecasts)
        final = planner.final_support(model, q, keys, config["alternatives"])
        ident = anchor["id"]+"."+str(number)
        record = dict(id=ident, keys=list(keys), roles=roles, forecasts=forecasts, occupied=occupied,
                      evidence=proof, final=final)
        tables.publish(ident, model, record, meta, archive, epoch)
        choices.append(record)
        totals["branches"] += 1
        totals["predicted_commands"] += len(keys)
        totals["unresolved_final"] += bool(int(final["pending"]))
    return dict(**anchor, states=counts, status="computed", support=support, diagram=graph_key,
                answer=answer, branches=choices)


def capture(series, source, actor, cap, config, openings, control, tables):
    seen, archive = {}, {}
    epoch = 0
    totals = Counter()
    for meta, event in inputs.tape(source):
        index = meta["index"]
        archive[index] = meta, event
        if not event.aligned:
            epoch = index+1
        views = actor.observe(meta, event)
        require(views["observations"] == index-epoch+1, "mixed history")
        notes = planner.openings(meta, views, seen)
        due = any(item["first"] == index for item in notes)
        ids = []
        for arm in planner.ARMS:
            model = views[arm]
            totals[arm+"_"+model["status"]] += 1
            totals[arm+"_questions"] += len(model.get("goals", []))
        if due:
            for note in notes:
                ident = f"{series}.{index}.{note['arm']}.{note['rank']}"
                anchor = dict(id=ident, series=series, index=index, prefix=meta["prefix"], **note)
                model = views[note["arm"]]
                problem = issue(actor, cap, meta, archive, model, anchor, config, tables, epoch, totals)
                control(problem, flush=True)
                ids.append(ident)
                totals["questions"] += 1
            totals["cuts"] += 1
        # Nothing reads the next archived dispatch until after this flush.
        openings(dict(series=series, epoch=epoch, **meta, views=views, notes=notes, ids=ids), flush=True)
        totals["receipts"] += 1
        totals["commands"] += int(meta["command"][0] != 0)
    return dict(totals)


def run(args):
    t0 = time.perf_counter_ns()
    args.output.mkdir(parents=True, exist_ok=False)
    args.workspace.mkdir(parents=True, exist_ok=False)
    history, origin = inputs.histories(args.project, args.evidence, args.game, args.workspace)
    config = identity(args, origin)
    out = args.output
    save(out/"registered.json", config)
    counts = {}
    with (inputs.writer(out/ARTIFACTS[0]) as opportunities, inputs.writer(out/ARTIFACTS[1]) as control,
          inputs.writer(out/ARTIFACTS[2]) as diagrams, wire.Tables(out) as tables,
          native.Native(args, args.workspace, diagrams) as cap, wire.Actor(args) as actor):
        for series in args.series:
            counts[series] = capture(series, history[series], actor, cap, config, opportunities, control, tables)
            print(series, counts[series], flush=True)
    require(config == identity(args, origin), "actor changed during freeze")
    proof = dict(registered=digest(out/"registered.json"), versions={**actor.banner, **cap.versions},
                 counts=counts, signatures={p: digest(out/p) for p in ARTIFACTS})
    save(out/"sealed.json", proof)
    overhead = dict(cost=dict(cap.cost), gaps=cap.timings, actor=actor.cost, seal=digest(out/"sealed.json"),
                    sizes={p: (out/p).stat().st_size for p in ARTIFACTS}, wall_ns=time.perf_counter_ns()-t0,
                    peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                    child_rss_kib=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)
    save(out/"costs.json", overhead)
    print("seal", overhead["seal"], overhead["cost"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("project", "source", "evidence", "workspace", "output"):
        parser.add_argument(field, type=Path)
    for field in ("julia", "gap"):
        parser.add_argument("--"+field, type=Path, required=True)
    parser.add_argument("--gap-root", required=True)
    parser.add_argument("--game", required=True)
    parser.add_argument("--series", choices=inputs.SERIES, nargs="+", default=inputs.SERIES)
    parser.add_argument("--states", type=int, default=4096, help="Upper bound per exact finite graph")
    parser.add_argument("--alternatives", type=int, default=65536, help="Nodes per ambiguity check")
    options = parser.parse_args()
    require(len(set(options.series)) == len(options.series) and options.states > 0 and
            options.alternatives > 0, "invalid options")
    run(options)
