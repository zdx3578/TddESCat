"""Bind candidate plans to the visible prefix, prove and freeze the complete intervention agenda."""

import argparse
from collections import Counter
from contextlib import ExitStack
from hashlib import sha256
from pathlib import Path
import resource
import time

import numpy as np

from scripts.v21_common_actions import verify_worker
from scripts.v21_common_bindings import verify_shared_selection
from scripts.v21_inverse_actions import verify_purpose
from tests.bench import v21_control_cap_inputs as inputs
from tests.bench import v21_shared_controls as base
from tests.bench.v21_competing_forecast import Forecast, span
from tests.bench.v21_competing_graphs import Graphs, Proof
from tests.bench.v21_competing_policy import Planner
from tests.bench.v21_unseen_protocol import digest, require, save

HERE = Path(__file__).resolve().parent
PROTOCOL = "competing-occupancy-v1"
NATIVE = "diagrams.jsonl.gz"
ARTIFACTS = ("opportunities.jsonl.gz", "policies.jsonl.gz", "agenda.jsonl.gz")


def dependencies():
    files = ["v21_repeated_bindings.jl", "v21_competing_control.g",
             *("v21_competing_"+name+".py" for name in ("graphs", "policy", "forecast", "freeze"))]
    return dict(base.dependencies(), **{f: digest(HERE/f) for f in files})


def source(args):
    sealed = inputs.read(args.signed/"sealed.json")
    require(sealed["version"] == 1 and sealed["script"] == digest(HERE/"v21_repeated_bindings.jl")
            and sealed["base"] == digest(HERE/"v21_shared_bindings.jl")
            and sealed["native"]["script"] == digest(HERE/"v21_control_cap_binding.g")
            and sealed["wire"] == digest(args.signed/"bindings.jsonl"), "changed issuing code")
    require(sealed["code"] == {p.name: digest(p) for p in (args.project/"julia/TddESCat/src").glob("*.jl")}
            and sealed["worker"] == digest(args.worker), "changed Julia or Rust")
    prior = base.seal(args.previous/"signed")
    registration = inputs.read(args.previous/"preflight/verified.json")
    require(registration["seal"] == digest(args.previous/"signed/sealed.json")
            and len(prior["tallies"]) == len(sealed["tallies"]) == len(inputs.SERIES), "missing prior arm")
    for i, row in enumerate(sealed["tallies"], 1):
        require(row["result"] == digest(args.signed/f"offers-{i}.jsonl.gz")
                and prior["tallies"][i-1]["source"] == row["source"], "changed candidate stream")
    return sealed, registration


def verify_arm(arm, meta, picture, history, rules, stats):
    require(arm["mode"] == "repeated", "unexpected arm")
    review = arm["binding_review"]
    if review:
        stats.update(callbacks=review["work"]["queries"], scope_hits=review["work"]["scope_hits"])
    if arm["status"] != "offered":
        require(arm["status"] == "no_question" and "command" not in arm, "unanswered offer")
        return None
    serial = str(meta["index"])
    cmd = arm["command"]
    require(verify_worker(arm["backend"], serial) == cmd == arm["probe"]["command"]
            and cmd[0] in meta["menu"] and arm["probe"]["before"] == serial and arm["probe"]["supplied"]
            and (arm["kind"] == "coordinate") == (arm["reason"] == "retest_observed_coordinate"),
            "worker binding or permission changed")
    verify_shared_selection(arm, arm, history)
    plan = arm["plan"]
    if not plan:
        require(cmd in [row[0] for row in history.values()], "unmeasured proposal")
        return None
    require(plan["origin"] == serial and plan["menu"] == meta["menu"] and plan["id"] == arm["probe"]["id"]
            and np.array_equal(base.initial(plan), picture)
            and set(history) <= set(plan["sources"]) <= set(arm["sources"]), "detached public evidence")
    verify_purpose(arm)
    certificate = arm["backend"]["input"]["proof"]
    selected = arm["backend"]["result"]["selected"]-1
    require(certificate["paths"][selected] == plan["path"] and certificate["initial"] == plan["question"]["start"]
            and certificate["targets"] == plan["question"]["targets"] and certificate["moves"] == plan["moves"]
            and certificate["bindings"] == plan["bindings"]
            and arm["backend"]["result"]["traces"][selected] == plan["trace"], "different selected plan")
    for claim in plan.get("shared_bindings", []):
        rule = plan["rules"][plan["bindings"].index(claim["command"])]
        code = inputs.stamp(base.diagram(rule))
        require(claim["proof"]["method"] == "callback" and rules.get(code) == rule["alternatives"],
                "missing assignment equalizer")
    return plan


def controls(tag, meta, tape, packet, prior, plan):
    """Group identical precommitted paths only. A read may still choose a different branch."""
    index = meta["index"]
    bindings = plan["bindings"]

    def commands(keys):
        return tuple(tuple(bindings[k-1]) for k in keys)

    groups = {}
    modes = [("preferred", packet["incumbent"]), ("uniform", packet["uniform"]),
             ("feedback", packet["selected"])]
    if prior:
        modes.insert(0, ("previous", packet["incumbent"]))
    widths = {1}
    adaptive = False
    for label, node in modes:
        if node["kind"] == "unresolved":
            continue
        widths.add(span(node))
        if node["kind"] == "tail":
            groups.setdefault(commands(node["keys"]), []).append(label)
        else:
            require(label == "feedback", "unexpected adaptive arm")
            adaptive = True
    skipped = []
    for width in sorted(widths):
        after = [row for row, _ in tape[index+1:index+width+1]]
        if len(after) != width:
            skipped.append(dict(width=width, reason="tail"))
        elif any(a["command"][0] not in range(1, 7) or a["command"][0] not in meta["menu"] for a in after):
            skipped.append(dict(width=width, reason="boundary_or_menu"))
        else:
            groups.setdefault(tuple(tuple(a["command"]) for a in after), []).append(f"historical.{width}")
    root = dict(series=tag, index=index, prefix=meta["prefix"], contract=inputs.stamp(packet), skipped=skipped)
    for j, (cmds, labels) in enumerate(sorted(groups.items()), 1):
        require(cmds and all(cmd[0] in range(1, 7) and cmd[0] in meta["menu"] for cmd in cmds),
                "unavailable historical command")
        yield dict(id=f"{tag}.{index}.{j}", labels=labels, budget=len(cmds), commands=list(map(list, cmds)), **root)
    if adaptive:
        yield dict(id=f"{tag}.{index}.read", labels=["feedback"], commands=None,
                   budget=span(packet["selected"]), **root)


def build_series(engine, handles, tag, records, streams, rules, cost, known):
    record, policy, schedule = handles
    history = {}
    before = None
    reports = Counter()
    plans = {}
    for (meta, event), offer, old in zip(records, *streams, strict=True):
        t = meta["index"]
        picture = np.frombuffer(event.image, dtype=np.uint8).reshape(event.height, event.width)
        if meta["consecutive"]:
            require(1 <= meta["command"][0] <= 6 and before is not None, "isolated command crossed a boundary")
            history[str(t)] = (meta["command"], before, picture)
        else:
            history.clear()
        before = picture
        for row, modes in ((offer, ["repeated"]), (old, list(base.MODES))):
            require((row["index"], row["image"], row["key"], row["observations"]) ==
                    (t, meta["image"], meta["command"], len(history))
                    and [a["mode"] for a in row["arms"]] == (modes if history else []), "mismatched opening")
        info = dict(series=tag, index=t, prefix=meta["prefix"], history=len(history))
        reports["receipts"] += 1
        if not history:
            reports["boundary"] += 1
            record(dict(**info, status="boundary"))
            continue
        arm, = offer["arms"]
        plan = verify_arm(arm, meta, picture, history, rules, cost)
        prior = old["arms"][-1].get("plan")
        reports["queries"] += 1
        if not plan:
            require(not prior, "lost a former plan")
            reports[arm["status"]] += 1
            record(dict(**info, status=arm["status"]))
            continue
        new = any(c.get("evidence") == "repeated_coordinate" for c in plan.get("shared_bindings", []))
        if prior:
            require(inputs.stamp(prior) == inputs.stamp(plan), "prior and current selection differ")
        else:
            require(new, "unexplained additional proposal")
        reports.update(plans=1, previous=int(bool(prior)), repeated=int(new))
        h = inputs.stamp(plan)
        solution = engine.solve(plan)
        packet = Forecast(plan, event).register(solution)
        for pixels, step in zip(base.restore(plan), packet["incumbent"]["steps"], strict=True):
            require(sha256(pixels.tobytes()).hexdigest() == step["screen"], "incorrect full-screen binding")
        key = inputs.stamp(packet)
        reports[packet["status"]] += 1
        reports["tight"] += packet["optimal"]
        reports["closed_set"] += bool(packet["counterexample"])
        reports["uniform"] += bool(packet["uniform"]["covered"])
        if key not in known:
            known.add(key)
            policy(dict(id=key, packet=packet))
        record(dict(**info, status=packet["status"], repeated=new, previous=bool(prior),
                    plan=h, contract=key, problem=solution["id"]), flush=True)
        plans[t] = meta, packet, bool(prior), plan
    # Only after all selected contracts are frozen do historical commands enter as baselines.
    for i, (meta, packet, prior, plan) in plans.items():
        for job in controls(tag, meta, records, packet, prior, plan):
            schedule(job)
            reports.update(sessions=1, adaptive=int(job["commands"] is None),
                           planned=job["budget"], prefix=i, labels=len(job["labels"]))
    return dict(reports)


def run(args):
    start = time.perf_counter_ns()
    args.workspace.mkdir(parents=True)
    args.output.mkdir(parents=True)
    signed, prior = source(args)
    files, origin = inputs.histories(args.project, args.evidence, prior["origin"]["game"], args.workspace)
    require(origin == prior["origin"], "different public captures")
    cost = Counter()
    rules = base.check_diagrams(args.signed, signed, args.cap/"versions/v21_local_run.toml", cost)
    series, totals, known = {}, Counter(), set()
    with ExitStack() as stack:
        if args.replay:
            proof = Proof(None, inputs.records(args.replay/NATIVE))
        else:
            proof = Proof(stack.enter_context(inputs.writer(args.output/NATIVE)))
            proof.start(args.gap, args.gap_root, signed["native"]["versions"])
        views = Graphs(proof, args.limit)
        planner = Planner(views, probes=args.probes, outcomes=args.outcomes, nodes=args.nodes)
        tables = [stack.enter_context(inputs.writer(args.output/name)) for name in ARTIFACTS]
        for j, tag in enumerate(inputs.SERIES, 1):
            bound = signed["tallies"][j-1]
            records = list(inputs.tape(files[tag]))
            require(digest(files[tag]) == bound["source"] and bound["count"] == len(records), "changed source")
            name = f"offers-{j}.jsonl.gz"
            streams = [inputs.records(root/name) for root in (args.signed, args.previous/"signed")]
            series[tag] = build_series(planner, tables, tag, records, streams, rules, cost, known)
            totals.update(series[tag])
            print(tag, series[tag], flush=True)
        proof.finish()
    require(totals["plans"] and cost["callbacks"] == signed["native"]["counters"]["queries"],
            "incomplete measured proof")
    waits = proof.cost.pop("native_ns", None)
    files = {name: digest(args.output/name) for name in ARTIFACTS}
    files[NATIVE] = digest((args.replay or args.output)/NATIVE)
    result = dict(protocol=PROTOCOL, seal=digest(args.signed/"sealed.json"), origin=origin,
                  previous=digest(args.previous/"signed/sealed.json"), files=files, source=dependencies(),
                  limits=dict(states=args.limit, nodes=args.nodes, probes=args.probes, outcomes=args.outcomes),
                  series=series, counts=totals, graphs=views.cost, planner=planner.cost, proofs=proof.cost,
                  bindings=cost, policies=len(known))
    save(args.output/"frozen.json", result)
    if args.replay:
        require(digest(args.output/"frozen.json") == digest(args.replay/"frozen.json"),
                "failed to reconstruct the frozen intervention")
        save(args.output/"verified.json", dict(frozen=digest(args.replay/"frozen.json"),
                                              diagrams=proof.cost["diagrams"], checked=proof.cost["checked"],
                                              source=dependencies()))
    save(args.output/"resources.json", dict(native_ns=waits, elapsed_ns=time.perf_counter_ns()-start,
                                           rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                                           child_rss_kib=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss))
    print(digest(args.output/"frozen.json"), totals, proof.cost)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for attr in ("project", "evidence", "cap", "previous", "signed", "worker", "workspace", "output"):
        parser.add_argument(attr, type=Path)
    parser.add_argument("--gap", type=Path)
    parser.add_argument("--gap-root")
    parser.add_argument("--replay", type=Path)
    parser.add_argument("--limit", type=int, default=65536)
    parser.add_argument("--probes", type=int, default=2)
    parser.add_argument("--outcomes", type=int, default=256)
    parser.add_argument("--nodes", type=int, default=1024)
    run(parser.parse_args())
