"""Read only the receipts and pre-step commitments to score an unseen prefix trial."""

from collections import Counter
from contextlib import ExitStack
from pathlib import Path
import argparse
import csv
import gzip
import json
import os
import subprocess
import sys

from tests.bench.v21_unseen_metrics import Novelty, Totals
from tests.bench.v21_unseen_protocol import (
    ARMS, BATCHES, RESET, Issue, Lineage, Sampler, canonical, development, digest, events,
    require, save, visible_truth,
)
from tests.bench.v21_unseen_register import bank_sources, read_registration
from tests.bench.v21_unseen_run import launches
from tests.bench.v21_unseen_stream import Output, Prefix, compare, member_scope


def metadata(root, record, seal, folder, *, archived_launch=None):
    job = json.loads((folder / "attempt.json").read_bytes())
    end = json.loads((folder / "finished.json").read_bytes())
    require(job["seal"] == end["seal"] == seal and job["mode"] == end["mode"], "execution identity")
    require(job["mode"] in ("fresh", "development"), "missing mode")
    live = job["mode"] == "fresh"
    games = record["source"]["games"]
    require(job["games"] == [game for game in games if game in job["games"]], "changed order")
    require(set(job["arms"]) == set(end["manifests"]), "missing arm")
    require(set(job["games"]) == set(end["dispatch"]), "changed source set")
    # Portable recounts verify the original argument strings, never execute them.
    base, output = (root, folder) if archived_launch is None else (archived_launch, archived_launch / "live")
    commands = launches(record, job["arms"], base, output)
    if archived_launch is not None:
        extractor = Path(record["extraction"][5])
        require(extractor.name == "v21_unseen_extract.jl", "unknown source directory")
        for command in commands.values():
            command[5] = str(extractor.with_name("v21_unseen_engine.jl"))
    require(job["launch"] == commands, "unregistered engine arguments")
    if live:
        require(job["games"] == games and tuple(job["arms"]) == ARMS and job["batch"] is None,
                "incomplete panel")
        inputs = folder / "public"
        require({p.name for p in inputs.glob("*.jsonl.gz")} == {game + ".jsonl.gz" for game in games},
                "unreported capture")
    else:
        require(job["batch"] in BATCHES, "unknown replay batch")
        inputs = development(Path(record["options"]["experiment"]), job["batch"])
    captures = {game + ".jsonl.gz": digest(inputs / (game + ".jsonl.gz")) for game in job["games"]}
    for arm in job["arms"]:
        base = folder / arm
        manifest = base / "manifest.json"
        require(digest(manifest) == end["manifests"][arm], "arm ledger changed")
        data = json.loads(manifest.read_bytes())
        require(json.loads((base / "launch.json").read_bytes())["command"] == job["launch"][arm],
                "worker argument mismatch")
        require(data["captures"] == captures and data["mode"] == job["mode"] and data["seal"] == seal,
                "changed or mixed public input")
        require(all(digest(base / name) == value for name, value in data["checks"].items()),
                "changed frozen artifact")
    return job, end, inputs


def expected_issue(policy, prefix):
    before = prefix.prior
    return RESET if before is None or before.current[0] == "GAME_OVER" else policy.choose(before)


def verify_dispatch(item, outputs, policy, prefix):
    require(item.command == expected_issue(policy, prefix), "policy divergence")
    require(item.record.get("sealed") == {k: v.seal for k, v in outputs.items()},
            "changed pre-step prediction or trace")
    latency = item.record["predict_ns"]
    require(set(latency) == set(outputs) and all(type(v) is int and v >= 0 for v in latency.values()),
            "missing arm time")


def tally_reconstruction(rebuilt, before, reply, command):
    anchor = command == RESET or before is None or before.current[2:] != reply.current[2:]
    rebuilt.update(receipts=1, anchors=int(anchor), endpoints=int(not anchor),
                   windows=len(reply.pixels) // (reply.width * reply.height) - int(anchor))


def family(path, slot, profile, readers, novelty, totals, rows, coverage, rebuilt, live):
    prefix = Prefix()
    name = path.name.removesuffix(".jsonl.gz")
    lineage = Lineage()
    sampler = Sampler(profile["seed"], slot, profile["run_lengths"])
    for entry in events(path):
        if isinstance(entry, Issue):
            item = entry
            prefix.issue(item)
            answers = {arm: reader.take(name, item, prefix.prior, prefix.sources)
                       for arm, reader in readers.items()}
            for signed in answers.values():
                member_scope(signed, prefix)
            compare(answers)
            if live:
                verify_dispatch(item, answers, sampler, prefix)
            key = lineage.identify(prefix.prior, item)
            totals.families.observe(name, key)
            scopes = novelty.classify(key)
            coverage["reset" if item.command == RESET else "dispatch"] += 1
            coverage["ordinary"] += 1 <= item.command[0] <= 6
            coverage["isolated"] += item.command[0] == 7
            continue
        prior = prefix.prior
        tally_reconstruction(rebuilt, prior, entry, item.command)
        lineage.boundary(prior, entry)
        prefix.settle(entry)
        coverage["continuous"] += entry.aligned
        coverage["excluded_dispatch"] += item.command != RESET and not entry.aligned
        facts = {}
        if entry.aligned:
            truth = visible_truth(prior, entry)
            facts = totals.add(name, item, answers, entry, truth, scopes)
        rows.write(canonical(dict(capture=name, step=item.step, command=item.command,
                                  continuous=entry.aligned, state=entry.current[0], level=entry.current[1],
                                  scopes=scopes, keys=[v.hex() for v in key] if key else [],
                                  latency_ns=item.record.get("predict_ns") if live else None,
                                  counts=facts)) + b"\n")
    return prefix.step


def recount(folder, coverage, rebuilt, arms):
    require(coverage["ordinary"] + coverage["isolated"] == coverage["dispatch"] ==
            coverage["continuous"] + coverage["excluded_dispatch"], "dropped actions")
    for arm in arms:
        with (folder / arm / "rebuild.tsv").open() as stream:
            [raw] = list(csv.DictReader(stream, delimiter="\t"))
            require({k: int(v) for k, v in raw.items()} == rebuilt, "window reconstruction mismatch")
        manifest = json.loads((folder / arm / "manifest.json").read_bytes())
        require({key: coverage[key] for key in ("dispatch", "reset", "continuous")} == manifest["counts"],
                "coverage mismatch")


def official(record, inputs, folder, output, arms, measured):
    """Run the pinned independent scorer without modifying engine directories."""
    options = record["options"]
    reference = "route" if "route" in arms else arms[0]
    script = ("import sys; sys.path.insert(0,sys.argv.pop(1)); import score; "
              "score.METHODS=(*score.METHODS,'generated'); score.main()")
    checks = {}
    for arm in arms:
        dest = output / arm
        dest.mkdir()
        for name in ("frozen.tsv", "manifest.json", "rebuild.tsv"):
            (dest / name).symlink_to(os.path.relpath(folder / arm / name, dest))
        command = [sys.executable, "-B", "-c", script, options["bench"], options["experiment"],
                   str(inputs), str(folder / reference), "--candidate", str(dest),
                   "--method", "generated", "--baseline-method", "generated"]
        with (dest / "score.log").open("xb") as out:
            subprocess.run(command, stdout=out, stderr=subprocess.STDOUT, check=True)
        report = json.loads((dest / "review.json").read_bytes())
        require(all(report["methods"]["generated"][k] == value
                    for k, value in measured["methods"][arm].items()
                    if k in report["methods"]["generated"]), "independent score disagreement")
        key = arm + "-" + reference
        if key in measured["comparisons"]:
            pair = measured["comparisons"][key]
            require(all(pair.get(k, 0) == report["pairs"].get(k, 0)
                        for k in ("fixed", "broken", "new_hits", "lost_hits", "new_wrong", "removed_wrong")),
                    "paired score disagreement")
        checks[arm] = digest(dest / "review.json")
    return checks


def recount_panel(root, record, folder, output, job, end, inputs):
    live = job["mode"] == "fresh"
    if live:
        require(folder == root / "live", "unregistered live output")
    output.mkdir(parents=True, exist_ok=False)
    profile = record["policy"]
    prior = bank_sources(root / "rules.jsonl")
    coverage, rebuilt = Counter(), Counter()
    novelty = Novelty(root / "known.bin", record["counts"]["commands"])
    totals = Totals(job["games"], job["arms"], profile)
    trajectory = output / "audit.jsonl.gz"
    with ExitStack() as stack, gzip.open(trajectory, "xb", compresslevel=3) as stream:
        readers = {arm: Output(stack, folder / arm, arm, prior) for arm in job["arms"]}
        for slot, name in enumerate(job["games"]):
            count = family(inputs / (name + ".jsonl.gz"), slot, profile, readers, novelty, totals,
                           stream, coverage, rebuilt, live)
            require(count == end["dispatch"][name], "incomplete game")
        for reader in readers.values():
            reader.finish()
    recount(folder, coverage, rebuilt, job["arms"])
    scopes = totals.report()
    if not live:
        require(all(not scopes[key]["uncertainty"]["clusters"]
                    for key in profile["scopes"] if key != "all"), "old input marked unseen")
    complete = job["games"] == record["source"]["games"] and all(
        n == profile["commands"] for n in end["dispatch"].values())
    require(complete == end["budget_complete"], "budget flag mismatch")
    return coverage, rebuilt, scopes, complete, trajectory


def audit(root, seal, folder, output):
    record = read_registration(root, seal)
    job, end, inputs = metadata(root, record, seal, folder)
    live = job["mode"] == "fresh"
    coverage, rebuilt, scopes, complete, trajectory = recount_panel(root, record, folder, output, job, end, inputs)
    checks = official(record, inputs, folder, output, job["arms"], scopes["all"]) if complete else {}
    require(read_registration(root, seal) == record and metadata(root, record, seal, folder) == (job, end, inputs),
            "changed audit input")
    report = dict(mode=job["mode"], batch=job["batch"], seal=seal, coverage=coverage, reconstruction=rebuilt,
                  budget_complete=complete, archived_scorer=checks, rows=digest(trajectory), scopes=scopes,
                  ready_for_holdout_review=bool(live and complete and checks), control="not_measured")
    save(output / "unseen.json", report)
    print(job["mode"], "coverage", coverage, "complete", complete)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("registration", type=Path)
    parser.add_argument("seal")
    parser.add_argument("folder", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    audit(args.registration.resolve(), args.seal, args.folder.resolve(), args.output.resolve())


if __name__ == "__main__":
    main()
