"""Independent preflight of frozen shared bindings, finite control and physical branches."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import resource
import time
import tomllib

import numpy as np

from scripts.v21_common_actions import verify_worker
from scripts.v21_common_bindings import verify_shared_selection
from scripts.v21_inverse_actions import verify_purpose
from tests.bench import v21_control_cap_checks as finite
from tests.bench import v21_control_cap_inputs as inputs
from tests.bench import v21_control_cap_native as native
from tests.bench import v21_control_cap_plans as plans
from tests.bench import v21_inverse_review as inverse
from tests.bench.v21_common_sdk import initial
from tests.bench.v21_unseen_protocol import digest, require, save


HERE = Path(__file__).parent
MODES = ("exact", "representative", "observed")
PROTOCOL = "measured-click-interventions-v1"
ARTIFACTS = ("claims.jsonl.gz", "agenda.jsonl.gz", "native.jsonl.gz")


def dependencies():
    bench = ["v21_shared_controls.py", "v21_shared_bindings.jl", "v21_control_cap_binding.g",
             "v21_inverse_review.g", "v21_inverse_review.py", "v21_common_sdk.py",
             "v21_unseen_protocol.py", "v21_cap_stream.py", "v14_program_process.py"]
    bench += [f"v21_control_cap_{name}.py" for name in ("inputs", "native", "plans", "checks", "pixels")]
    scripts = ["v21_common_bindings.py", "v21_common_actions.py", "v21_inverse_actions.py"]
    return {p.name: digest(p) for p in
            [*(HERE / n for n in bench), *(HERE.parents[1]/"scripts"/n for n in scripts)]}


def seal(signed):
    rows = inputs.read(signed/"sealed.json")
    require(rows["version"] == 1 and rows["script"] == digest(HERE/"v21_shared_bindings.jl") and
            rows["wire"] == digest(signed/"bindings.jsonl") and
            rows["native"]["script"] == digest(HERE/"v21_control_cap_binding.g"), "changed freeze program")
    require(len(rows["tallies"]) == len(inputs.SERIES), "missing series")
    for i, meta in enumerate(rows["tallies"], 1):
        require(digest(signed/f"offers-{i}.jsonl.gz") == meta["result"], "changed pre-action plan")
    return rows


def gate(signed, verified, proof_hash):
    seal(signed)
    proof = inputs.read(verified/"verified.json")
    require(digest(verified/"verified.json") == proof_hash and proof["protocol"] == PROTOCOL and
            proof["code"] == dependencies() and proof["seal"] == digest(signed/"sealed.json") and
            proof["files"] == {f: digest(verified/f) for f in ARTIFACTS}, "changed independent review")
    require(proof["counts"]["plans"] > 0 and proof["cost"]["checked"] > 0 and
            proof["cost"]["equalizers"] > 0 and proof["cost"]["bindings"] > 0, "missing finite review")
    return proof


def diagram(rule):
    left, right = [[0]*len(rule["sites"]) for _ in range(2)]
    for key, block in enumerate(rule["blocks"], 1):
        for i in block["sources"]:
            left[i-1] = key
        for j in block["targets"]:
            right[j-1] = key
    return dict(move=rule["move"], left=left, right=right)


def check_diagrams(folder, seal_data, version_file, costs):
    expected = tomllib.loads(version_file.read_text())["versions"]
    require(seal_data["native"]["versions"] == [expected[k] for k in inverse.PACKAGES[:3]], "GAP versions")
    lookup = {}
    with (folder/"bindings.jsonl").open("rb") as stream:
        for line in stream:
            row = json.loads(line)
            req = row["key"]
            ident = inputs.stamp(req)
            text = b"".join(native.row(*req[p]) for p in ("move", "left", "right"))
            require(text.decode() == row["request"] and ident not in lookup, "foreign or repeated native request")
            result = native.binding_response(req, row["reply"].encode())
            require(dict(row["result"], count=result["count"]) == result, "native wire mismatch")
            finite.check_binding(dict(key=ident, request=req, reply=row["reply"], result=result))
            lookup[ident] = result["count"]
            costs.update(bindings=1, sent=len(text), received=len(row["reply"].encode()))
    counts = seal_data["native"]["counters"]
    require((costs["bindings"], costs["sent"], costs["received"]) ==
            (counts["physical"], counts["sent"], counts["received"]), "missing native work")
    return lookup


def native_distances(g, args, version_file, emit, totals):
    ident = sha256(inverse.wire(g)).hexdigest()
    work = args.workspace/ident
    cap = inverse.native(g, args.gap, args.gap_root, version_file, work)
    require(cap["stderr_bytes"] == 0, "unexpected GAP warning")
    elapsed = cap.pop("elapsed_ns")
    emit(dict(kind="layers", key=ident, request=(work/"input.txt").read_text(),
              reply=(work/"output.txt").read_text(), result=cap))
    checks = inverse.check_distances(g, cap)
    totals.update(physical=1, native_ns=elapsed, layer_input=cap["input_bytes"], layer_output=cap["output_bytes"],
                  pullbacks=cap["pullbacks"], equalizers=cap["projection"]["equalizers"])
    require(checks["equalizers"] == cap["projection"]["equalizers"], "wrong native query count")
    totals.update(expected_equalizers=checks["equalizers"])
    totals.update({k: v for k, v in checks.items() if k not in ("elapsed_ns", "equalizers")})
    return ident, g, cap


def inverse_evidence(plan, cache, args, version_file, emit, totals):
    q = plan["question"]
    view = dict(members=plan["members"], operations=[dict(move=move) for move in plan["moves"]])
    require(not q.get("components") and plans.graph_size(view, q) <= args.limit, "outside single-role domain")
    k = inputs.stamp([plan["moves"], q["targets"], len(q["start"])])
    if k not in cache:
        g = plans.graph(view, q)
        cache[k] = native_distances(g, args, version_file, emit, totals)
    ident, g, cap = cache[k]
    table = g["table"]
    states = g["states"]
    start = states.index([i-1 for i in q["start"]])
    target, = cap["joint"]
    d = cap["layers"][0]["distances"]
    shortest = finite.direct_count(table, start, target)
    require(d[start] == len(plan["path"]) and shortest == int(plan["purpose"]["count"]),
            "not a shortest joint plan")
    partial = []
    for r, site in enumerate(q["targets"]):
        first, hold = [cap["layers"][2*r+i]["distances"] for i in (1, 2)]
        fastest = plans.earliest_stable(table, d, hold, start)
        partial.append(dict(site=site, first=first[start], best=fastest["at"],
                            holding=hold[start] if site in q["start"] else None))
    witness = plan["purpose"]["stable"]
    if witness:
        best, site = min((r["best"], r["site"]) for r in partial)
        require(witness["site"] == site and witness["best"] == best, "incorrect holding preference")
        line = [q["start"], *plan["trace"]]
        actual = max((i+1 for i, s in enumerate(line) if site not in s), default=0)
        require(actual == witness["at"], "incorrect persistent coverage timing")
    itinerary = [start]
    for key, expected in zip(plan["path"], plan["trace"], strict=True):
        now = table[itinerary[-1]][key-1]
        require(d[now]+1 == d[itinerary[-1]] and states[now] == [s-1 for s in expected],
                "detached shortest successor")
        itinerary.append(now)
    require(itinerary[-1] == target, "unreached joint goal")
    totals.update(logical=1)
    return dict(diagram=ident, path=itinerary, shortest=str(shortest), partial=partial)


def restore(plan):
    """Check the frozen sources and all role pixels at every distance."""
    frame = initial(plan)
    screen = frame.copy()
    source = list(range(1, len(plan["sites"])+1))
    original = [int(frame[y, x]) for x, y in plan["sites"]]
    for i, step in zip(plan["path"], plan["steps"], strict=True):
        move = plan["moves"][i-1]
        require(step["command"] == plan["bindings"][i-1] and step["command"][0] in plan["menu"],
                "illegal planned action")
        assigned = [None]*len(source)
        for origin, dest in enumerate(move):
            assigned[dest-1] = source[origin]
        source = assigned
        require(source == step["source"] and [original[s-1] for s in source] == step["values"],
                "changed predicted content")
        written = set()
        for x, y, a, b in step["writes"]:
            require(0 <= x < screen.shape[1] and 0 <= y < screen.shape[0] and
                    (x, y) not in written and int(screen[y, x]) == a and a != b, "unbound forecast")
            written.add((x, y))
            screen[y, x] = b
        for pixels, value in zip(plan["members"], step["values"], strict=True):
            require(all(screen[y, x] == value for x, y in pixels), "unrestored pixel")
        yield screen.copy()


def verify_arm(arm, meta, state, history, rules, costs):
    kind = arm["mode"]
    review = arm["binding_review"]
    if review:
        costs.update(callbacks=review["work"]["queries"], scope_hits=review["work"]["scope_hits"])
    if arm["status"] != "offered":
        require(arm["status"] == "no_question" and "command" not in arm, "unanswered experiment")
        return None
    key = arm["command"]
    serial = str(meta["index"])
    require(verify_worker(arm["backend"], serial) == key == arm["probe"]["command"] and
            key[0] in meta["menu"] and arm["probe"]["before"] == serial and arm["probe"]["supplied"],
            "detached offer")
    require((arm["kind"] == "coordinate") == (arm["reason"] == "retest_observed_coordinate"),
            "unmeasured coordinate")
    verify_shared_selection(arm, arm, history)
    if not arm["plan"]:
        require(key in [v[0] for v in history.values()], "unmeasured probe")
        return None
    p = arm["plan"]
    require(p["origin"] == serial and p["id"] == arm["probe"]["id"] and p["menu"] == meta["menu"]
            and np.array_equal(initial(p), state) and set(history) <= set(p["sources"]) <= set(arm["sources"]),
            "crossed a prefix")
    verify_purpose(arm)
    worker = arm["backend"]
    proof = worker["input"]["proof"]
    idx = worker["result"]["selected"]-1
    require(proof["bindings"] == p["bindings"] and proof["moves"] == p["moves"] and
            proof["paths"][idx] == p["path"] and proof["initial"] == p["question"]["start"] and
            proof["targets"] == p["question"]["targets"] and worker["result"]["traces"][idx] == p["trace"],
            "projection differs from worker")
    for claim in p.get("shared_bindings", []):
        require(kind != "exact" and (kind == "observed" or claim["mode"] == "representative") and
                claim["proof"]["method"] == "callback", "wrong intervention arm")
        rule = p["rules"][p["bindings"].index(claim["command"])]
        identity = inputs.stamp(diagram(rule))
        require(identity in rules and rules[identity] == rule["alternatives"], "missing native projection")
    return p


def schedule(series, tape, candidates):
    """Issue all frozen plans and both one-step and equal-budget historical commands."""
    for index, plan_paths in candidates.items():
        meta = tape[index][0]
        groups = {}
        for arm, path in plan_paths.items():
            groups.setdefault(tuple(map(tuple, path)), []).append(arm)
        skipped = []
        for size in sorted({1, *map(len, groups)}):
            suffix = [m["command"] for m, _ in tape[index+1:index+size+1]]
            if len(suffix) != size:
                skipped.append(dict(width=size, reason="tail"))
            elif any(not 1 <= cmd[0] <= 6 or cmd[0] not in meta["menu"] for cmd in suffix):
                skipped.append(dict(width=size, reason="boundary_or_menu"))
            else:
                groups.setdefault(tuple(map(tuple, suffix)), []).append(f"historical.{size}")
        for rank, (sequence, labels) in enumerate(sorted(groups.items()), 1):
            require(sequence and all(1 <= k <= 6 and k in meta["menu"] for k, x, y in sequence),
                    "unavailable command")
            yield dict(id=f"{series}.{index}.{rank}", series=series, index=index, prefix=meta["prefix"],
                       labels=labels, commands=list(map(list, sequence)), skipped=skipped)


def verify(args):
    begin = time.perf_counter_ns()
    args.workspace.mkdir(parents=True)
    args.output.mkdir(parents=True)
    cfg = args.cap/"versions/v21_local_run.toml"
    sealed = seal(args.signed)
    anchor = inputs.read(args.cap/"signed/registered.json")
    files, origin = inputs.histories(args.project, args.evidence, anchor["origin"]["game"], args.workspace)
    require(origin == anchor["origin"] and anchor["series"] == list(inputs.SERIES), "changed reference captures")
    code = {p.name: digest(p) for p in (args.source/"julia/TddESCat/src").glob("*.jl")}
    require(code == sealed["code"] and digest(args.worker) == sealed["worker"], "changed solver build")
    measurements, costs = Counter(), Counter()
    native_rules = check_diagrams(args.signed, sealed, cfg, costs)
    cache = {}
    counts = {}
    with inputs.writer(args.output/ARTIFACTS[0]) as claim, inputs.writer(args.output/ARTIFACTS[1]) as session, \
            inputs.writer(args.output/ARTIFACTS[2]) as emit:
        for i, group in enumerate(inputs.SERIES, 1):
            source = files[group]
            bound = sealed["tallies"][i-1]
            tape = list(inputs.tape(source))
            require(digest(source) == bound["source"] and len(tape) == bound["count"], "changed arm input")
            offers = inputs.records(args.signed/f"offers-{i}.jsonl.gz")
            candidates, history = {}, {}
            count = Counter()
            before = None
            for (meta, event), offer in zip(tape, offers, strict=True):
                index = meta["index"]
                state = np.frombuffer(event.image, dtype=np.uint8).reshape(event.height, event.width)
                if meta["consecutive"]:
                    history[str(index)] = (meta["command"], before, state)
                else:
                    history.clear()
                before = state
                expected = list(MODES) if history else []
                require(offer["index"] == index and offer["key"] == meta["command"] and offer["image"] == meta["image"]
                        and offer["observations"] == len(history) and [a["mode"] for a in offer["arms"]] == expected,
                        "wrong public prefix or missing policy")
                count.update(receipts=1, queries=len(expected), boundaries=int(not history))
                for arm in offer["arms"]:
                    mode = arm["mode"]
                    p = verify_arm(arm, meta, state, history, native_rules, costs)
                    count[f"{mode}_{arm['status']}"] += 1
                    if p is None:
                        continue
                    path = [step["command"] for step in p["steps"]]
                    readout = [sha256(frame.tobytes()).hexdigest() for frame in restore(p)]
                    answer = inverse_evidence(p, cache, args, cfg, emit, costs)
                    candidates.setdefault(index, {})[mode] = path
                    count.update(plans=1, scheduled=len(path))
                    count[f"{mode}_plans"] += 1
                    claim(dict(series=group, index=index, prefix=meta["prefix"], mode=mode, plan=inputs.stamp(p),
                               readout=readout, commands=path, inverse=answer))
            for job in schedule(group, tape, candidates):
                session(job)
                count.update(sessions=1, prefix_commands=job["index"], branches=len(job["commands"]),
                             claims=len(job["labels"]))
            count["starts"] = len(candidates)
            counts[group] = dict(count)
            measurements.update(count)
            print(group, counts[group], flush=True)
    require(costs["callbacks"] == sealed["native"]["counters"]["queries"], "unreported finite work")
    results = dict(protocol=PROTOCOL, code=dependencies(), seal=digest(args.signed/"sealed.json"), origin=origin,
                   counts=measurements, series=counts, cost=costs, limit=args.limit,
                   files={f: digest(args.output/f) for f in ARTIFACTS})
    save(args.output/"verified.json", results)
    save(args.output/"resources.json", dict(elapsed_ns=time.perf_counter_ns()-begin,
                                           rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                                           child_rss_kib=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss))
    print(digest(args.output/"verified.json"), dict(measurements), dict(costs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("project", "source", "evidence", "cap", "signed", "workspace", "output"):
        parser.add_argument(field, type=Path)
    parser.add_argument("--gap", type=Path, required=True)
    parser.add_argument("--gap-root", required=True)
    parser.add_argument("--worker", type=Path, required=True)
    parser.add_argument("--limit", type=int, default=65536)
    verify(parser.parse_args())
