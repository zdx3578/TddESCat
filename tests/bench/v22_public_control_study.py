"""Run the predeclared per-role contrasts on a verified, immutable public shipment.

Execute sequentially, load only a single game's frames, and preserve an explicit
entry for every game even if it has no experiments. An exact previous receipt
may be adopted without another call to the public SDK.
"""
import argparse
from collections import Counter
from contextlib import nullcontext
from pathlib import Path

import numpy as np

from scripts.v21_collect import plan, save
from scripts.v22_forks import file_digest, official, read
from scripts.v22_generated_routes import frozen_effects, probe_for
from scripts.v22_operational import digest, require
from tests.bench.v21_quotient_live import verify_bundle
from tests.bench.v22_dispatch_continuations import sealed
from tests.bench.v22_dispatch_schedule import attest
from tests.bench.v22_generated_prefix import raw_samples
from tests.bench.v22_public_control_forks import Forks, previous
from tests.bench.v22_public_control_protocol import classify
from tests.bench.v22_public_control_sources import audit_report, load


def population(report, build, preview):
    basis = report["source"]
    require(basis["build"] == build and basis["formal"] is (not preview) and basis["games"]
            and basis["games"] == list(report["games"]), "mismatched build, audit status or population")
    if not preview:
        audit_report(report)


def installed(source, game, packet, member):
    require(packet["game"] == game and packet["build"] == source["build"]
            and packet["source_prefix"] == member["prefix"] and packet["commitment"] == member["commitment"]
            and packet["counted"] == member["counts"]["rounds"]["actions"]
            and len({c["step"] for c in packet["cases"]}) == len(packet["cases"])
            and dict(Counter(c["category"] for c in packet["cases"])) == member["counts"]["selected"],
            "different history or undeclared selection")


def validate(case, packet):
    frames = packet["history"]
    index = case["index"]
    require(0 < len(case["reads"]) <= index < len(frames), "missing prior samples")
    paid = frames[index]
    original = case["plan"]
    active = frames[index-len(case["reads"]):index]
    require(case["game"] == packet["game"] and case["step"] == original["step"] == paid["step"]
            and original["decision_sha256"] == case["signature"] == paid["decision"]
            and original["id"] == digest({k: v for k, v in original.items() if k != "id"})
            and original["prefix"] == paid["prefix"] == case["question"]["prefix"]
            and original["selected"] == list(paid["action"]) and original["before"] == active[-1]["event"]
            and active and sorted(h["event"] for h in active) == case["reads"]
            and probe_for(original["before"], case["offer"])["question"] == case["issue"],
            "different declared scope or command history")
    frame = np.asarray(active[-1]["response"]["frame"][-1], dtype=np.uint8)
    samples = raw_samples(active)
    tables = []
    for label in ("selected", "alternative"):
        action = original[label]
        effects = frozen_effects(samples, frame, action)
        tables.append(dict(command=action, effects=list(effects.values())))
    require(classify(original, tables) == case["selection"], "different pre-action rank after shipment")


def package(root, report, name):
    entry, source = report["games"][name], report["source"]
    if not entry["inputs"]:
        require(not entry["counts"]["selected"], "missing probe package")
        return None
    data = load(root/(name+".inputs.gz"), entry["inputs"])
    installed(source, name, data, entry)
    for case in data["cases"]:
        validate(case, data)
    return data


def study(args, *, inspector=Forks):
    report = attest(args.shipment, args.summary)
    population(report, args.build, args.preview)
    source = report["source"]
    wires, earlier = previous(args.earlier, source)
    members = {game: dict(inputs=row["inputs"], scheduled=row["counts"]["selected"],
                          commitment=row["commitment"], prefix=row["prefix"]) for game, row in report["games"].items()}
    schedule = dict(schema=1, source=source, earlier=earlier, summary=args.summary, members=members,
                    credit=False, rule="direct_by_initial_state_strongest_first", permission=False)
    target = args.destination
    writing = args.collect or args.adopt
    games, bundle = plan()
    if writing:
        require(set(members) <= set(games), "unregistered game")
        target.mkdir()
    if args.collect:
        verify_bundle(bundle, games)
    seal = sealed(target/"commit.json", schedule, writing)
    print("sealed", seal, flush=True)
    use_sdk = args.collect and any(m["inputs"] for m in members.values())
    service = official(bundle, target) if use_sdk else nullcontext(True if args.adopt else None)
    results = {}
    with service as base:
        probes = inspector(target, seal, wires, base, adopt=args.adopt)
        for name in members:
            packet = package(args.shipment, report, name)
            entries = []
            if packet:
                for case in packet["cases"]:
                    entry = probes.inspect(case, packet["history"])
                    entries.append(entry)
                    print(name, case["step"], case["category"], entry["selected"]["status"],
                          entry["alternative"]["status"], entry["delta"], flush=True)
            results[name] = entries
            if writing:
                save(target/"progress.json", results)
            del packet
    forecasts = {step["forecast"] for reports in results.values() for case in reports
                 for side in ("selected", "alternative") for step in case[side]["trace"] if "forecast" in step}
    paths = [f for f in target.glob("*.json") if f.name not in ("commit.json", "progress.json", "summary.json")]
    require(len(paths) == len(forecasts) and {file_digest(f) for f in paths} == forecasts,
            "missing, substituted or undeclared continuation")
    require(seal == file_digest(target/"commit.json") and file_digest(args.shipment/"summary.json") == args.summary
            and read(target/"progress.json") == results and probes.files == {f.name for f in target.glob("*.jsonl.gz")}
            and len(probes.recorded) == len(probes.seen)//2, "different source, call or measurement")
    summary = dict(seal=seal, counts=dict(probes.counts), games=results, wires=probes.recorded, credit=False)
    print(probes.counts, sealed(target/"summary.json", summary, writing))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("shipment", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--build", required=True)
    parser.add_argument("--summary", required=True)
    parser.add_argument("--earlier", action="append", type=Path, default=[])
    parser.add_argument("--preview", action="store_true")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--collect", action="store_true")
    mode.add_argument("--adopt", action="store_true")
    study(parser.parse_args())
