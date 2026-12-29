"""Replay the two jointly checked proofs against both an empty and an occupied branch."""
from collections import Counter
from contextlib import contextmanager
import json
from pathlib import Path
import subprocess

from scripts.v21_capture_identity import ROOT, file_digest
from scripts.v22_operational import require
from tests.bench.v22_ordered_panel import encode
from tests.bench.v22_ordered_query import bind
from tests.bench.v22_source_reproof import SEAL, REPORT, materials, replay
from tests.bench.v22_transfer_source_rule import CHOSEN, PARENT
from tddesc_tools.run import julia_command, julia_environment, runtime_paths


JOINT = "0e5b3f332ab34b2cc35a28d8d1aa6408d098659bc8d5eee67826a46cd7e30fbe"


@contextmanager
def worker(output):
    runtime = runtime_paths(ROOT)
    command = julia_command(ROOT, runtime, "-O0", str(Path(__file__).with_suffix(".jl")))
    (output/"launch.json").write_text(encode(command)+"\n")
    with (output/"native.log").open("xb") as log, subprocess.Popen(
            command, cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=log, env=julia_environment(runtime)) as proc:
        with proc.stdin as sink:
            def submit(q):
                sink.write(encode(q).encode()+b"\n")
                sink.flush()
                payload = proc.stdout.readline()
                require(payload, "missing native declaration, issue, use or revocation")
                return json.loads(payload)
            yield submit
        require(not proc.stdout.read() and proc.wait() == 0, "unexpected native output")


def teacher(t):
    rows = {k: t[k] for k in ("at", "scope", "events", "ports", "failure", "purpose", "rows",
                               "target", "query", "actual")}
    return dict(rows, support=t["verified_roots"], verified=t["proven_at"]//2, test=t["verified_event"])


def audit(submit, root, game, r, seed, identity):
    chosen = r["declaration"]
    if not chosen:
        require(not r["issued"] and not r["queries"], "answers without a proof")
        return dict(status="no_pair")
    header = submit(dict(op="open", teachers=seed, existing=chosen["predecessors"], proof=chosen["teachers"]))
    issued, stored = header["issued"], header["stored"]
    require(header["pair"]["id"] == PARENT == issued["parent"] and issued["id"] == chosen["key"] and
            issued["claim"] == chosen["proof"] and issued["support"] == chosen["support"] and
            issued["discovery"] == chosen["binding"] and issued["definition"] == chosen["definition"] and
            issued["generation"] == 2 and stored["status"] == "reproved" and stored["id"] in chosen["known"],
            "different rule or semantic novelty")
    stream = replay(root, game, identity)
    _, prior = next(stream)
    last_cmd = None
    frames = {}
    trace = Counter()
    for n, row, packet in stream:
        seq, before, cmd, frame, requests, profile = row
        if seq > chosen["time"]:
            query = dict(op="issue", sequence=seq, before=before, available=prior["available_actions"],
                         frame=frame, command=cmd, earlier=last_cmd, profile=None if not profile else
                         dict(binding=profile["binding"], requested=profile["requested"]),
                         requests=[[k[0], k[1], sorted(v)] for k, v in requests.items()])
            expected = [x for x in r["queries"] if x["when"] == seq]
            terms = submit(query)["calls"]
            require(terms == [{k: t[k] for k in ("id", "member", "expected", "row")} for t in expected],
                    "native method use changed before the response")
        args, after, raw = next(stream)
        event, group = args[2:4]
        frames[event] = frame
        if seq > chosen["time"]:
            extras = [t for t in r["issued"] if t["time"] == seq]
            obligations = [t["request"] for t in extras]
            requested = {event for t in obligations for event in t["events"]}
            capability = after["closed"]["check"].get("capability") or {}
            settled = submit(dict(op="pay", sequence=seq, event=event, group=group, frame=raw["frame"][-1],
                                  totals=(capability.get("values") or {}).get("totals"), requests=obligations,
                                  views={k: frames[k] for k in requested}))
            require(settled["verdicts"] == [{k: t[k] for k in ("id", "member", "actual", "status")}
                                             for t in expected], "different subsequent payment")
            require(settled["repairs"] == [t["current"] for t in extras], "different generated program")
            trace.update(t["status"] for t in expected)
            trace["programs"] += len(extras)
            trace["steps"] += 1
        prior, last_cmd = raw, cmd
    require(submit(dict(op="close")) == dict(through=71) and
            all(trace[k] == r["counts"].get(k, 0) for k in ("programs", "supported", "refuted", "unknown")),
            "omitted eligible history")
    return dict(status="checked", trace=trace, native=header)


def run(root, source, panel, record, output):
    require(file_digest(record) == JOINT, "different allocation")
    params = json.loads(record.read_bytes())
    require(params["source"] == SEAL and params["study"] == REPORT and not params["authority"],
            "different source or permission")
    identity, basis = materials(root, source, panel)
    seed = [teacher(t) for t in basis[0]["proofs"][0]["examples"]]
    output.mkdir()
    results = {}
    with worker(output) as submit:
        for game in CHOSEN:
            results[game] = audit(submit, root, game, params["games"][game], seed, identity)
            print(game, results[game]["status"], results[game].get("trace"), flush=True)
    return dict(study=REPORT, candidate=JOINT, authority=False, games=results)


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "source", "panel", "record", "output"):
        p.add_argument(name, type=Path)
    a = p.parse_args()
    result = run(a.root, a.source, a.panel, a.record, a.output)
    print(bind(a.output/"checked.json", result, True))
