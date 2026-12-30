"""Native single-root ablation on independently sealed actual observations."""
from collections import Counter, defaultdict
import json
from pathlib import Path
import subprocess

from scripts.v21_capture_identity import ROOT, file_digest
from scripts.v22_operational import digest, require
from scripts.v22_revision_study import public_fields
from tests.bench.v22_ordered_panel import encode
from tests.bench.v22_source_reproof import SEAL, materials, replay
from tests.bench.v22_transfer_source_rule import CHOSEN, PARENT, reconstitute
from tddesc_tools.run import julia_command, julia_environment, runtime_paths


REPROOF = "02a6d3f6b33524022dabffbc812852f14c335556a5628b6129e9f5c87f7e017a"


def audit(submit, root, title, identity, sheet):
    stream = replay(root, title, identity)
    start, prior = next(stream)
    opening = submit(dict(op="start", fresh=True, event=start, sequence=21, visible=public_fields(prior)))
    require(opening == dict(ready=start), "misplaced episode")
    variants = {p["sequence"]: p for p in sheet["variant"]}
    witness = sheet["account"]["retirement"]
    erased = False
    checked = 0
    event = start
    for n, arguments, packet in stream:
        seq, _, cmd = arguments[:3]
        live = packet["issue"]
        proposals = submit(dict(op="issue", command=cmd, sequence=seq))
        expected = {k: packet["plans"][k]["seal"] for k in ("cold", "direct")}
        expected["live"] = live["plan"]["seal"]
        expected["cut"] = variants[seq]["seal"] if seq in variants else expected["live"]
        require(proposals["ticket"] == live["ticket"], "replaced client")
        require(expected == proposals["plans"], f"different branch before {title}/{n} {expected} {proposals['plans']}")
        branch = proposals["witness"]
        if branch:
            require(not erased and branch["root"] == PARENT and
                    branch["teacher"] == witness["support"] and
                    all(branch[k] == witness[k] for k in ("sequence", "before", "after")),
                    "unsubstantiated ancestor removal")
            erased = True
        settled, output, raw = next(stream)
        event, group = settled[2:4]
        reply = submit(dict(op="pay", event=event, group=group, visible=public_fields(raw)))
        original = output["closed"]
        expected = {k: output["controls"][k] for k in ("cold", "direct")}
        expected["live"] = digest(original["paid"])
        expected["cut"] = variants[seq]["settlement"] if seq in variants else expected["live"]
        require(reply["receipts"]["live"] == original["paid"], f"different paid history {title}/{n}")
        actual = {k: digest(row) for k, row in reply["receipts"].items()}
        require(expected == actual, f"different settlement {title}/{n} {expected} {actual}")
        require(reply["check"] == original["check"] and reply["boundary"] == original["boundary"],
                "different public evidence")
        checked += 1
    require(checked == 50 and erased == bool(witness) and submit(dict(op="close")) == dict(closed=event),
            "missing branch")
    return dict(commands=checked, retired=erased, suffix=len(variants))


def run(root, source, panel, prior, output, rounds=1):
    require(file_digest(prior) == REPROOF, "different claim or restitution")
    require(rounds >= 1, "empty replay")
    data = json.loads(prior.read_bytes())
    identity, _ = materials(root, source, panel)
    output.mkdir()
    runtime = runtime_paths(ROOT)
    cmd = julia_command(ROOT, runtime, "-O0", str(Path(__file__).with_suffix(".jl")))
    (output/"launch.json").write_text(encode(cmd)+"\n")
    measured = {}
    with (output/"native.log").open("xb") as log, (output/"timing.jsonl").open("x") as timing, subprocess.Popen(
            cmd, cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log,
            env=julia_environment(runtime)) as child:
        with child.stdin as sink:
            def submit(q):
                sink.write(encode(q).encode()+b"\n")
                sink.flush()
                line = child.stdout.readline()
                require(line, "missing native operation")
                result = json.loads(line)
                timing.write(encode(dict(game=title, batch=batch, operation=q["op"], cost=result["cost"]))+"\n")
                for label, work in result["cost"].items():
                    sums[label].update(work)
                return result["body"]
            title = "source"
            batch = -1
            sums = defaultdict(Counter)
            proof, _, _ = reconstitute(submit, source, panel)
            require(digest(proof) == digest(identity["evidence"]), "different source")
            measured[title] = dict(cost=sums)
            warm = []
            for batch in range(rounds):
                series = {}
                for title in (CHOSEN if batch % 2 == 0 else reversed(CHOSEN)):
                    sums = defaultdict(Counter)
                    check = audit(submit, root, title, identity, data["games"][title])
                    series[title] = dict(check, cost=sums)
                    print(batch, title, check, flush=True)
                if batch:
                    warm.append(series)
                else:
                    measured.update(series)
        require(not child.stdout.read() and child.wait() == 0, "truncated native restore")
    report = dict(seal=SEAL, audit=REPROOF, authority=False, measure=measured, warm=warm,
                  time=file_digest(output/"timing.jsonl"), log=file_digest(output/"native.log"))
    (output/"results.json").write_text(encode(report)+"\n")
    print(file_digest(output/"results.json"))


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "source", "panel", "prior", "output"):
        p.add_argument(name, type=Path)
    p.add_argument("--rounds", type=int, default=1)
    args = p.parse_args()
    run(args.root, args.source, args.panel, args.prior, args.output, args.rounds)
