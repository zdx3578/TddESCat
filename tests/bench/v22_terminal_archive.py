"""把独立长批送入同一生成器。原来的 methods 验收仍只承认原批 50 步。"""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import gzip
import inspect
import json
from hashlib import sha256
from multiprocessing import get_context
from pathlib import Path
import subprocess
import traceback

from scripts.v21_capture_identity import ROOT, file_digest
from scripts.v21_collect import save
from scripts.v22_operational import digest, require
from scripts.v22_revision_study import public_fields, replay_stream
from tddesc_tools.resource_watch import watch_resources
from tddesc_tools.run import julia_command, julia_environment, runtime_paths


REVIEW = "9d3261033e8acaec4d01b8e23f1d3a1b9fc2c6c6ebb5cb6c774cd53e043fe2f8"
HORIZON = 300
PROTOCOL = 8


def population(root):
    path = root.parent/"third-audit.json"
    require(file_digest(path) == REVIEW, "wrong public history")
    audit = json.loads(path.read_bytes())
    identity = audit["identity"]
    games = identity["games"]
    require(identity["ordinary_actions"] == HORIZON and len(set(games)) == len(games) == 25
            and set(games) == set(audit["reports"])
            and {f.name for f in root.glob("*.jsonl.gz")} == {g+".jsonl.gz" for g in games},
            "incomplete long archive")
    return {g: audit["reports"][g]["public_sha256"] for g in sorted(games)}


def unpack(stream, horizon):
    """RESET keeps the dispatch number. Its event still advances the sequence."""
    require(type(horizon) is int and horizon > 0, "missing dispatch horizon")
    items = (r for r in stream if r["kind"] != "window")
    count = 0
    for index, issue in enumerate(items):
        reset = issue["kind"] == "reset"
        require(reset or (issue["kind"] == "dispatch" and index > 0),
                "unexpected record in public history")
        response = next(items, None)
        close = next(items, None)
        count += int(not reset)
        require(response and close and response["kind"] == "receipt" and close["kind"] == "settlement"
                and all(type(r["number"]) is int and r["number"] == count for r in (issue, response, close))
                and count <= horizon, "misaligned public payment")
        c = [0, -1, -1] if reset else issue["value"]["action"]
        data = response["value"]
        echo = data["action_input"]
        coords = echo.get("data") or {}
        sent = [echo["id"], coords.get("x", -1), coords.get("y", -1)]
        require(type(c) is list and len(c) == 3 and all(type(x) is int for x in (*c, *sent))
                and c == sent and (c[0] == 0 if reset else 1 <= c[0] <= 7)
                and (all(0 <= x < 64 for x in c[1:]) if c[0] == 6 else c[1:] == [-1, -1]),
                "incorrect complete command or click echo")
        yield dict(action=c, response=data)
    require(count == horizon, "truncated dispatch history")


def inputs(root, game, source):
    path = root/(game+".jsonl.gz")
    require(file_digest(path) == source, "changed public capture")
    with gzip.open(path, "rb") as stream:
        yield from unpack(map(json.loads, stream), HORIZON)
    require(file_digest(path) == source, "changed payment source")


def producer():
    paths = [Path(__file__).resolve(), ROOT/"scripts/v22_revision_trials.jl", ROOT/"scripts/v22_revision_clients.jl",
             *sorted((ROOT/"julia/TddESCat").glob("*.toml")), *sorted((ROOT/"julia/TddESCat/src").rglob("*.jl")),
             *sorted((ROOT/"gap/ActionCognition").glob("*.g")), *sorted((ROOT/"gap/ActionCognition/gap").glob("*.g*"))]
    return dict(files={str(path.relative_to(ROOT)): file_digest(path) for path in paths},
                sender=sha256(inspect.getsource(public_fields).encode()).hexdigest())


def reviewer():
    paths = [Path(__file__).resolve(), *sorted((ROOT/"scripts").glob("v22_*.py"))]
    return {str(path.relative_to(ROOT)): file_digest(path) for path in paths}


def requests(source, records):
    for i, row in enumerate(records):
        cmd = row["action"]
        event = digest([source, i])
        if not cmd[0]:
            yield dict(op="start", fresh=i == 0, event=event, visible=public_fields(row["response"]),
                       method_protocol=PROTOCOL)
            continue
        # The caller reads the full issue before advancing to close.
        yield dict(op="issue", command=cmd, sequence=i)
        yield dict(op="close", event=event, group=event, visible=public_fields(row["response"]))
    yield dict(op="end")


def encode(request):
    return json.dumps(request, sort_keys=True, separators=(",", ":")).encode()+b"\n"


def collect_one(send, receive, records, out):
    total = Counter()
    for request in records:
        data = encode(request)
        send.write(data)
        send.flush()
        answer = receive.readline()
        require(answer.endswith(b"\n"), "native learner returned no complete message")
        total.update(sent=len(data), received=len(answer), requests=1)
        total[request["op"]] += 1
        if request["op"] == "start":
            require(json.loads(answer) == dict(ready=request["event"]), "wrong source ready")
        elif request["op"] == "end":
            require(json.loads(answer)["verified"] is True, "unverified final native state")
        out.write(b'["'+sha256(data).hexdigest().encode()+b'",'+answer[:-1]+b']\n')
    return total


def exchange(stream, request):
    entry = stream.readline()
    require(entry, "missing original answer")
    stamp, reply = json.loads(entry)
    require(stamp == sha256(encode(request)).hexdigest(), "changed original request or order")
    return reply


def worker(job):
    root, target, number, games, command, seal = job
    folder = target/f"worker-{number}"
    folder.mkdir()
    runtime = runtime_paths(ROOT)
    result = {}
    try:
        with (folder/"kernel.log").open("xb") as log, subprocess.Popen(
                command, cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=log, env=julia_environment(runtime)) as proc, watch_resources(folder, proc.pid, "replay"):
            with proc.stdin as send:
                for game, source in games:
                    require(file_digest(target/"registration.json") == seal, "changed registration")
                    path = target/(game+".jsonl.gz")
                    stream = requests(source, inputs(root, game, source))
                    with gzip.open(path, "xb", compresslevel=2) as archive:
                        cost = collect_one(send, proc.stdout, stream, archive)
                    require(cost["issue"] == cost["close"] == HORIZON and cost["end"] == 1,
                            "incomplete issue stream")
                    receipt = target/(game+".json")
                    save(receipt, dict(registration=seal, source=source, wire=file_digest(path), cost=cost))
                    result[game] = file_digest(receipt)
                    print(game, cost["issue"], cost["requests"], cost["received"], flush=True)
            require(not proc.stdout.read() and proc.wait() == 0, "unfinished native run")
    except Exception:
        (folder/"failure.log").write_text(traceback.format_exc())
        raise
    return result


def save_terminal(row):
    """Keep just the references needed by the next comparison. The raw record is immutable."""
    plan = row["issue"]["plan"]
    closed = row["closed"]
    receipt = closed["receipt"]

    def terms(items):
        return [c for c in items if c["method"] and c["purpose"] == "terminal"]

    order = {k: plan[k] for k in ("before", "command", "sequence", "seal")}
    order["calls"] = terms(plan["calls"])
    paid = {k: receipt[k] for k in ("event", "seal")}
    paid.update(uses=terms(receipt["uses"]), repairs=terms(receipt["repairs"]))
    counts = {k: row["checked"].get(k, 0) for k in ("role_terminal", "improved", "regressed")}
    return dict(event=row["event"], issue=dict(plan=order), closed=dict(boundary=closed["boundary"], receipt=paid),
                checked=counts)


def recheck(job):
    root, target, raw, game, source, commit, expected, seal = job
    transcript = raw/(game+".jsonl.gz")
    report = raw/(game+".json")
    path = target/(game+".jsonl.gz")
    require(file_digest(report) == expected and file_digest(target/"registration.json") == seal,
            "changed raw certificate")
    native = json.loads(report.read_bytes())
    require(native["registration"] == commit and native["source"] == source and
            native["wire"] == file_digest(transcript), "unbound native transcript")
    try:
        with gzip.open(transcript, "rb") as archive, gzip.open(path, "xt", encoding="utf-8") as trace:
            rows, metrics, proofs = replay_stream(game, source, lambda r: exchange(archive, r), trace,
                                                inputs(root, game, source), HORIZON,
                                                version=PROTOCOL, projection=save_terminal)
            require(not archive.read(), "surplus native answer")
        total = Counter()
        for row in rows:
            total.update(row)
        require(total["payments"] == HORIZON and file_digest(transcript) == native["wire"],
                "incomplete or changed native study")
        out = target/(game+".json")
        save(out, dict(source=source, registration=seal, trace=file_digest(path), cases=total, checks=metrics,
                       proof=proofs, native=expected, wire=native["cost"]))
        print(game, len(rows), total["role_terminal"], total["improved"], total["regressed"], flush=True)
        return game, file_digest(out)
    except Exception:
        (target/(game+".failure.log")).write_text(traceback.format_exc())
        raise


def kernel_sessions(captures, jobs, sessions=None):
    """Each sequence gets its own kernel. Limit concurrency without moving a game across kernels."""
    n = jobs if sessions is None else sessions
    require(type(n) is int and type(jobs) is int and 1 <= jobs <= n <= len(captures), "invalid kernel grouping")
    ordered = sorted(captures.items())
    return [ordered[i::n] for i in range(n)]


def run(root, output, jobs, *, raw=None, sessions=None):
    captures = population(root)
    require(type(jobs) is int and 1 <= jobs <= len(captures) and not output.resolve().is_relative_to(ROOT),
            "use a fresh external study directory and a positive worker count")
    require(raw is None or sessions is None, "a sealed replay cannot change sessions")
    schedule = kernel_sessions(captures, jobs, sessions)
    output.mkdir(parents=True, exist_ok=False)
    index = output/"registration.json"
    parent = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True).strip()
    changed = subprocess.check_output(["git", "-C", str(ROOT), "status", "--porcelain"], text=True).splitlines()
    data = dict(parent=parent, changes=changed, jobs=jobs, native_protocol=PROTOCOL, review=REVIEW, horizon=HORIZON,
                captures=captures, formal_acceptance=False, control=False)
    if raw is None:
        runtime = runtime_paths(ROOT)
        command = julia_command(ROOT, runtime, "-O0", str(ROOT/"scripts/v22_revision_trials.jl"))
        code = producer()
        save(index, dict(data, scope="long_native_stream", producer=code, command=command,
                         sessions=len(schedule), schedule=schedule))
        seal = file_digest(index)
        tasks = [(root, output, j, group, command, seal) for j, group in enumerate(schedule)]
        with ProcessPoolExecutor(max_workers=jobs, mp_context=get_context("spawn")) as pool:
            results = {k: v for batch in pool.map(worker, tasks) for k, v in batch.items()}
        require(producer() == code, "changed producer")
    else:
        reg, summary = raw/"registration.json", raw/"summary.json"
        original, closed = json.loads(reg.read_bytes()), json.loads(summary.read_bytes())
        commit = file_digest(reg)
        origin = file_digest(summary)
        require(original["scope"] == "long_native_stream" and original["producer"] == producer() and
                all(original[k] == data[k] for k in ("captures", "horizon", "review", "native_protocol")) and
                closed["registration"] == commit and captures.keys() == closed["games"].keys(), "unsealed source")
        code = reviewer()
        save(index, dict(data, scope="long_method_diagnostic", reviewer=code, original=commit, summary=origin))
        seal = file_digest(index)
        tasks = [(root, output, raw, g, s, commit, closed["games"][g], seal) for g, s in captures.items()]
        with ProcessPoolExecutor(max_workers=jobs, mp_context=get_context("spawn")) as pool:
            results = dict(pool.map(recheck, tasks))
        require(reviewer() == code and file_digest(reg) == commit and file_digest(summary) == origin,
                "changed reviewer or native registration")
    require(file_digest(index) == seal and population(root) == captures and results.keys() == captures.keys(),
            "missing game or changed input")
    save(output/"summary.json", dict(registration=seal, games=results, formal_acceptance=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--jobs", type=int, required=True)
    parser.add_argument("--sessions", type=int, help="fixed kernel count for collection, independent of --jobs")
    parser.add_argument("--review", type=Path)
    args = parser.parse_args()
    run(args.archive.resolve(), args.output.resolve(), args.jobs, raw=args.review, sessions=args.sessions)
