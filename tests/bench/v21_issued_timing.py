"""Contrast timing, action replacement and order at an actual online decision.
Only receipt prefixes ending *before* the first timed proposal enter preparation.
"""
import argparse
from collections import Counter
import gzip
from hashlib import sha256
from importlib.metadata import version
from itertools import combinations
import json
from pathlib import Path
import subprocess
import sys
import tomllib

from scripts.v14_public_prefix import ordered_event_paths, public_blob
from scripts.v21_common_actions import binding, verify_selection, verify_worker
from scripts.v21_inverse_actions import verify_purpose
from tests.bench import v21_inverse_review as basis
from tests.bench.v21_inverse_review import digest, encode, require, save
from tests.bench.v21_inverse_review_audit import Ledger, prefix_history, read, replay


def extract(public, launch):
    origin = launch["official_source"]
    require(origin["environment"] == "official_offline_http" and launch["game"] == origin["game_id"],
            "missing official game provenance")
    history = []
    sources = []
    for path in ordered_event_paths(public):
        event = read(path)
        require(event["completion"] == "confirmed" and event["event_id"] == path.stem
                and event["before_ref"] == (sources[-1]["event"] if sources else None), "broken public sequence")
        command = binding(event["action"])
        if command[0]:
            original = (public/"decisions"/(event["command_ref"]+".json")).read_bytes()
            require(sha256(original).hexdigest() == event["dispatch"]["decision_sha256"], "unsealed input")
            decision = json.loads(original)
            ticket = decision.get("adjacent_effect") or {}
            ctrl = ticket.get("control") or {}
            plan = ctrl.get("plan") or {}
            if ctrl.get("adopted") and (plan.get("purpose") or {}).get("stable"):
                verify_selection(decision, event)
                require(ticket["version"] >= 4 and plan["origin"] == sources[-1]["event"]
                        and set(ticket["reads"]) <= {s["event"] for s in sources}, "missing prefix")
                require(ctrl["backend"]["pin"] == launch["launch_build"]["factor_kernel"],
                        "different factor worker")
                return dict(control=ctrl, dispatch=event["dispatch"]["decision_sha256"],
                            first=event["command_ref"], version=ticket["version"], prefix=sources), history
        require((not history and command[0] == 0) or (history and 1 <= command[0] <= 6),
                "prefix must start with one reset followed by ordinary public commands")
        value = json.loads(public_blob(public, event["response_blob"]))
        echoed = value["action_input"]
        require(value["game_id"] == launch["game"] and echoed["id"] == command[0]
                and echoed["data"].get("game_id", launch["game"]) == launch["game"]
                and not set(echoed["data"])-{"x", "y", "game_id"}
                and [echoed["data"].get(k, -1) for k in ("x", "y")] == command[1:], "foreign or unequal echo")
        # The direct SDK does not echo HTTP routing keys, reasoning or session GUIDs.
        reply = {k: value[k] for k in ("state", "levels_completed", "win_levels", "full_reset",
                                      "available_actions", "frame")}
        reply["action_input"] = dict(id=command[0], data={k: echoed["data"][k] for k in ("x", "y")
                                                         if k in echoed["data"]})
        sources.append(dict(event=event["event_id"], blob=event["response_blob"]))
        history.append((command, reply))
    raise ValueError("no adopted multi-goal timing question in this prefix")


def capture_bytes(history):
    lines = []
    for i, (command, reply) in enumerate(history):
        lines.append(encode(dict(kind="reset" if not i else "dispatch", number=i, value=dict(action=command))))
        lines.append(encode(dict(kind="receipt", number=i, value=reply)))
    return b"\n".join(lines)+b"\n"


def bind_plan(model):
    data = model["bound"]
    control = data["control"]
    plan = control["plan"]
    require(control["step"] == 1 and control["adopted"] and control["before"] == plan["origin"]
            and data["prefix"][-1]["event"] == plan["origin"] and control["backend"]["pin"] == model["binary"]
            and verify_worker(control["backend"], plan["origin"]) == control["issued"] == control["command"],
            "not the first committed command")
    purpose = verify_purpose(control)
    proof = control["backend"]["input"]["proof"]
    selected = control["backend"]["result"]["selected"]-1
    require(plan["path"] == proof["paths"][selected] and plan["moves"] == proof["moves"]
            and plan["bindings"] == proof["bindings"] and plan["question"]["start"] == proof["initial"]
            and plan["question"]["targets"] == proof["targets"] and purpose["stable"]
            and purpose["scope"] == "linked_bijections", "unbound or conditional graph")
    return dict(plan, before=len(data["prefix"])-1, report=dict(projection=plan["projection"]))


def variations(sequence, alphabet):
    """Enumerate the complete one-coordinate and one-transposition neighborhoods."""
    for i, k in enumerate(sequence):
        for replacement in range(alphabet):
            if k != replacement:
                yield "replace", (*sequence[:i], replacement, *sequence[i+1:])
    for i, j in combinations(range(len(sequence)), 2):
        if sequence[i] != sequence[j]:
            p = list(sequence)
            p[i], p[j] = p[j], p[i]
            yield "swap", tuple(p)


def freeze(model, forecast_digest, graph, cap, limit):
    stage = bind_plan(model)
    profile, cases = basis.study(graph, cap, stage, limit)
    preferred = tuple(k-1 for k in stage["path"])
    baseline = tuple(k-1 for k in stage["purpose"]["baseline"])
    stable = stage["purpose"]["stable"]
    rank = graph["targets"].index(stable["site"]-1)
    stats = profile["targets"][rank]
    require(profile["count"] == int(stage["purpose"]["count"])
            and profile["minimum"] == stage["purpose"]["distance"] and stable["first"] == stats["first"]
            and stable["best"] == stats["earliest_stable"]
            and int(stable["earliest_count"]) == stats["stable"][stable["best"]], "different native timing")
    # A path can be a shortest solution and a swap control. Issue it once, keep both labels.
    proposals = {}
    for kind, seq in [*cases, ("selected", preferred), ("baseline", baseline),
                      *variations(preferred, len(graph["moves"]))]:
        proposals.setdefault(seq, []).append(kind)
    require(len(proposals) <= limit, "experiment budget insufficient for the whole neighborhood")
    batch = [dict(stage="issued", kind=labels[0], labels=list(dict.fromkeys(labels)), path=list(path),
                  forecasts=basis.freeze(graph, stage, profile["start"], path))
             for path, labels in proposals.items()]
    return dict(schema=1, producer="online_timing", capture=model["source"], binary=model["binary"],
                forecast=forecast_digest, game=model["game"], target=stats["target"], profile=profile,
                limit=limit, plans=dict(arrivals=batch, held=[]))


def prepare(args):
    out = args.output
    out.mkdir(exist_ok=False, parents=True)
    raw = read(args.launch)
    public = raw["official_source"]
    source, history = extract(args.public, raw)
    bundle = args.bundle/"offline_public_games_manifest.json"
    require(digest(bundle) == public["catalog_sha256"], "wrong public catalog")
    identity = dict(game=raw["game"], source=raw["solver_sources"], recorded_head=raw["git_commit"],
                    capture_identity=digest(args.launch), protocol=source["version"],
                    session=digest(args.public/"learning/session.json"),
                    sdk={"arc-agi": public["toolkit"], "arcengine": public["engine"], "numpy": version("numpy")},
                    catalog_sha256=public["catalog_sha256"], agent=raw["agent_template"])
    save(out/"identity.json", identity)
    capture = out/(raw["game"]+".jsonl.gz")
    capture.write_bytes(gzip.compress(capture_bytes(history), mtime=0))
    model = dict(bound=source, binary=raw["launch_build"]["factor_kernel"], game=raw["game"], source=digest(capture))
    stage = bind_plan(model)
    model["stages"] = dict(issued=stage)
    forecast = out/"committed.json"
    save(forecast, model)
    graph = basis.model(stage, args.limit)
    settings = tomllib.loads(args.config.read_text())
    base = args.config.resolve().parent
    roots = ";".join(str(base/p) for p in settings["gap_roots"])
    cap = basis.native(graph, base/settings["gap"], roots, args.config, out/"native")
    save(out/"native/report.json", cap)
    submission = freeze(model, digest(forecast), graph, cap, args.limit)
    ticket = out/"plans.json.gz"
    ticket.write_bytes(gzip.compress(encode(submission), mtime=0))
    sdk = Path(__file__).with_name("v21_issued_http.py")
    save(out/"seal.json", dict(schema=1, program=digest(Path(__file__)), sdk=digest(sdk), seal=digest(ticket),
                              identity=digest(out/"identity.json"), native=digest(out/"native/report.json")))
    subprocess.run([sys.executable, "-B", "-m", "tests.bench.v21_issued_http", out, args.bundle], check=True)


def http_check(out, first, actions, prefix, graph, archive):
    """Compare all HTTP command echoes, response windows and scorecards to the compact receipt ledger."""
    game = first["game"]
    with gzip.open(out/"sdk/http.jsonl.gz") as stream:
        rows = map(json.loads, stream)

        def pull(path, body):
            row = next(rows)
            require(row["path"] == path and row["request"] == body and row["status"] == 200,
                    "unexpected HTTP transaction")
            return row["data"]

        checked = cards = 0
        for r in actions:
            card = pull("/api/scorecard/open", {})["card_id"]
            guid = None
            trial = list(prefix)
            for key, sample in zip(r["path"], r["ids"], strict=True):
                header, frames, _ = archive.samples[sample]
                trial.append((graph["bindings"][key], header, frames))
            for cmd, header, frames in trial:
                k, x, y = cmd
                request = dict(game_id=game)
                if k == 0:
                    require(guid is None, "unexpected reset")
                    request["card_id"] = card
                else:
                    request["guid"] = guid
                if k == 6:
                    request.update(x=x, y=y)
                data = pull("/api/cmd/"+("RESET" if k == 0 else f"ACTION{k}"), request)
                echo = data["action_input"]
                require(guid in (None, data["guid"]) and data["game_id"] == game
                        and echo["id"] == k and [echo["data"].get(a, -1) for a in ("x", "y")] == cmd[1:]
                        and data["frame"] == frames and all(data[f] == v for f, v in header.items() if f != "action_input"),
                        "ledger differs from raw official reply")
                guid = data["guid"]
                checked += 1
            report = pull("/api/scorecard/close", dict(card_id=card))
            require(report["card_id"] == card and report["total_actions"] == len(trial)-1 and
                    report["total_levels_completed"] == trial[-1][1]["levels_completed"], "scorecard mismatch")
            cards += 1
        require(next(rows, None) is None, "trailing HTTP data")
    return dict(checked=checked, cards=cards)


def compare(graph, frozen, actual):
    point = frozen["target"]
    groups, rows = {}, []
    for plan, measured in zip(frozen["plans"]["arrivals"], actual, strict=True):
        path = plan["path"]
        require(measured["path"] == path, "different action path")
        coverage = [point in graph["states"][i] for i in measured["chain"]]
        arrival = next((i for i, b in enumerate(coverage) if b), None)
        last_miss = max((i for i, b in enumerate(coverage) if not b), default=-1)
        stable = last_miss+1 if coverage[-1] else None
        held = measured["completed"] and stable is not None
        row = dict(trial=measured["trial"], path=path, first=arrival,
                   stable_through_finish=stable if held else None, success=measured["completed"], labels=plan["labels"])
        rows.append(row)
        for name in plan["labels"]:
            stats = groups.setdefault(name, Counter())
            stats["trials"] += 1
            stats["completed"] += measured["completed"]
            stats["reached_part"] += arrival is not None
            if held:
                stats["stable_"+str(stable)] += 1
    selected, = [r for r in rows if "selected" in r["labels"]]
    baseline, = [r for r in rows if "baseline" in r["labels"]]
    first = next((i for i, (a, b) in enumerate(zip(selected["path"], baseline["path"], strict=True), 1)
                  if a != b), None)
    require(all(sum(k == n for k in s["path"]) == sum(k == n for k in selected["path"])
                for s in rows if "swap" in s["labels"] for n in range(len(graph["moves"]))),
            "a transposition changed the command multiset")
    # The same path may realize two first-contact questions. Count its execution once.
    forced = []
    for part in frozen["profile"]["targets"]:
        for w in part["witnesses"]:
            if w["remaining"] <= 0:
                continue
            match = next((r for r in rows if "first_then_finish" in r["labels"] and
                          r["path"][:len(w["path"])] == w["path"] and
                          len(r["path"]) == len(w["path"])+w["remaining"] and r["success"]), None)
            require(match is not None, "unverified first-contact continuation")
            forced.append(dict(target=part["target"], at=part["first"], trial=match["trial"], state=w["state"],
                               while_held=w["keep"], finished_at=len(match["path"])))
    return dict(first_difference=first, selected=selected, baseline=baseline, groups=groups, trials=rows,
                forced=forced)


def online_suffix(public, bound, count):
    """Read the actual continuation after the independent branch run has been closed."""
    result = []
    paths = ordered_event_paths(public)
    before = bound["control"]["before"]
    for i, path in enumerate(paths[len(bound["prefix"]):][:count], 1):
        event = read(path)
        if not event["action"]["id"]:
            break
        require(event["completion"] == "confirmed" and event["before_ref"] == before,
                "discontinuous original plan")
        raw = (public/"decisions"/(event["command_ref"]+".json")).read_bytes()
        require(sha256(raw).hexdigest() == event["dispatch"]["decision_sha256"], "unfrozen continuation")
        decision = json.loads(raw)
        verify_selection(decision, event)
        ctrl = (decision.get("adjacent_effect") or {}).get("control") or {}
        data = json.loads(public_blob(public, event["response_blob"]))
        cmd = binding(event["action"])
        echoed = data["action_input"]
        require(echoed["id"] == cmd[0] and [echoed["data"].get(k, -1) for k in ("x", "y")] == cmd[1:],
                "wrong original command echo")
        header = {k: data[k] for k in ("state", "levels_completed", "win_levels", "full_reset", "available_actions")}
        header["action_input"] = dict(id=cmd[0], data={k: echoed["data"][k] for k in ("x", "y") if k in echoed["data"]})
        active = ctrl.get("id") == bound["control"]["id"] and ctrl.get("step") == i and ctrl.get("adopted")
        result.append(dict(command=cmd, active=bool(active), issued=sha256(raw).hexdigest(),
                           event=event["event_id"], before=before, response=event["response_blob"],
                           frames=len(data["frame"]), image=sha256(encode([header, data["frame"]])).hexdigest()))
        if not active:
            break
        before = event["event_id"]
    return result


def audit(out, *, wire=True):
    identity = read(out/"identity.json")
    head = read(out/"seal.json")
    public = out/(identity["game"]+".jsonl.gz")
    forecast = out/"committed.json"
    model = read(forecast)
    stage = bind_plan(model)
    require(digest(public) == model["source"] and model["stages"] == {"issued": stage}
            and head["identity"] == digest(out/"identity.json")
            and head["native"] == digest(out/"native/report.json")
            and head["seal"] == digest(out/"plans.json.gz"), "stale or mixed model")
    plans = json.loads(gzip.decompress((out/"plans.json.gz").read_bytes()))
    graph = basis.model(stage, plans["limit"])
    cap = read(out/"native/report.json")
    require(basis.wire(graph) == (out/"native/input.txt").read_bytes()
            and digest(out/"native/input.txt") == cap["input_sha256"]
            and digest(out/"native/output.txt") == cap["output_sha256"], "unrelated CAP computation")
    versions, joint, layers, projection = basis.projections(graph, (out/"native/output.txt").read_text())
    require(cap["versions"] == dict(zip(basis.PACKAGES, versions, strict=True))
            and cap["joint"] == joint and cap["layers"] == layers and cap["projection"] == projection,
            "unverified inverse graph")
    sweep = basis.check_distances(graph, cap)
    sweep.pop("elapsed_ns")
    predicted = freeze(model, digest(forecast), graph, cap, plans["limit"])
    require(encode(predicted) == encode(plans), "changed experiment")
    start, last = (read(out/"sdk"/f"{k}.json") for k in ("start", "finish"))
    ledger = out/"sdk/sdk.jsonl.gz"
    require(start["seal"] == head["seal"] and start["program"] == head["sdk"]
            and start["sdk"] == identity["sdk"] and start["game"] == identity["game"] == model["game"]
            and start["mode"] == "official_offline_http" and start["catalog"] == identity["catalog_sha256"]
            and digest(ledger) == last["ledger"] and all(last[k] == v for k, v in start.items()), "unbound execution")
    prefix = prefix_history(public, stage["before"])
    with gzip.open(ledger) as stream:
        book = Ledger(stream)
        book.take("seal", **start)
        counts, reports, arrivals, _, _, _ = replay(book, model["stages"], {"issued": {"graph": graph}},
                                                    plans["plans"], prefix)
    require(counts == last["counts"] and len(book.samples) == last["samples"], "counts differ")
    control = compare(graph, plans, arrivals)
    require(control["selected"]["stable_through_finish"] == stage["purpose"]["stable"]["at"],
            "selected timing not reproduced")
    if wire:
        require(digest(out/"sdk/http.jsonl.gz") == last["wire"], "different HTTP trace")
        http = http_check(out, start, arrivals, prefix, graph, book)
        require(http["checked"] == counts["arrivals"]["verified_prefix_receipts"]+counts["arrivals"]["test_actions"]
                and http["cards"] == len(arrivals), "wrong HTTP coverage")
    suffix = read(out/"continuation.json")
    chosen = arrivals[control["selected"]["trial"]]
    sequence = chosen["ids"]
    require(suffix and len(suffix) <= len(sequence) and suffix[0]["issued"] == model["bound"]["dispatch"],
            "wrong original continuation")
    comparison = Counter(steps_planned=len(sequence), observations=len(suffix))
    before = model["bound"]["control"]["before"]
    for j, rec in enumerate(suffix):
        require(rec["before"] == before, "different origin in recorded suffix")
        before = rec["event"]
        if not rec["active"]:
            require(j == len(suffix)-1, "resumed a replaced plan")
            comparison["replaced"] += 1
            break
        require(rec["command"] == graph["bindings"][chosen["path"][j]], "issued another action")
        _, frames, h = book.samples[sequence[j]]
        comparison["issued"] += 1
        comparison["frames"] += rec["frames"]
        comparison["exact"] += rec["image"] == h.hex() and len(frames) == rec["frames"]
    comparison["unissued"] = len(sequence)-comparison["issued"]
    return dict(identity=identity, decision=model["bound"]["dispatch"], path=stage["path"],
                launch_head=identity["recorded_head"], launch_source=identity["source"], event=model["bound"]["first"],
                actions=graph["bindings"], members=len(graph["cells"]), states=len(graph["states"]),
                native=sweep, timing=plans["profile"], ledger=last["ledger"], outcomes=control,
                windows=reports["arrivals"], costs=counts["arrivals"], actual=comparison)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("collect", "verify"))
    parser.add_argument("output", type=Path)
    for name in ("public", "launch", "bundle", "config"):
        parser.add_argument("--"+name, type=Path)
    parser.add_argument("--limit", type=int, default=10000)
    args = parser.parse_args()
    out = args.output
    if args.mode == "collect":
        require(args.public and args.launch and args.bundle and args.config, "missing official source or runtime")
        prepare(args)
        bound = read(out/"committed.json")["bound"]
        save(out/"continuation.json", online_suffix(args.public, bound, len(bound["control"]["plan"]["path"])))
    report = audit(out, wire=args.mode == "collect" or (out/"sdk/http.jsonl.gz").is_file())
    if args.mode == "collect":
        save(out/"audit.json", report)
    else:
        # A histogram has integer keys in memory and string keys after JSON decoding.
        # Compare both sides in the same JSON domain (including strict Boolean types).
        require(encode(json.loads(encode(report))) == encode(read(out/"audit.json")), "unreproducible outcome")
        if args.public or args.launch:
            require(args.public and args.launch and digest(args.launch) == report["identity"]["capture_identity"],
                    "different originating identity")
            source, history = extract(args.public, read(args.launch))
            require(source == read(out/"committed.json")["bound"] and capture_bytes(history)
                    == gzip.decompress((out/(report["identity"]["game"]+".jsonl.gz")).read_bytes()),
                    "archive differs from the actual decision or prefix")
            require(online_suffix(args.public, source, len(report["path"])) == read(out/"continuation.json"),
                    "original continuation changed")
    print(json.dumps(dict(event=report["event"], native=report["native"], counts=report["costs"],
                          selected=report["outcomes"]["selected"], baseline=report["outcomes"]["baseline"],
                          groups=report["outcomes"]["groups"])))


if __name__ == "__main__":
    main()
