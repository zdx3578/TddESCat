"""Run a sealed trial once, or rehearse on registered public traces without any SDK."""

from pathlib import Path
import argparse
import resource
import shutil
import time

from tests.bench.v21_unseen_protocol import ARMS, BATCHES, development, digest, require, save
from tests.bench.v21_unseen_register import bank_sources, command, read_registration
from tests.bench.v21_unseen_stream import PublicSDK, collect, replay, workers


def launches(record, arms, root, output):
    opt = record["options"]
    return {arm: command(opt, arm, opt["experiment"], opt["gap"], opt["gap_root"], output / arm,
                        arm, root / "rules.jsonl" if arm == "injected" else "-") for arm in arms}


def run(root, seal, *, batch=None, output=None, sample=None, arms=ARMS):
    record = read_registration(root, seal)
    profile, games = record["policy"], record["source"]["games"]
    live = batch is None
    if live:
        require(output is None and not sample and arms == ARMS, "incomplete live panel")
        output = root / "live"
    else:
        require(batch in BATCHES and output is not None and output != root / "live", "invalid rehearsal")
        require(arms and len(arms) == len(set(arms)) and set(arms) <= set(ARMS), "invalid arms")
        if sample:
            require(set(sample) <= set(games) and len(sample) == len(set(sample)), "invalid sample")
            games = [name for name in games if name in sample]
    output.mkdir(parents=True, exist_ok=False)
    mode = "fresh" if live else "development"
    invocation = launches(record, arms, root, output)
    save(output / "attempt.json", dict(seal=seal, started_ns=time.time_ns(), mode=mode, batch=batch,
                                      games=games, arms=arms, launch=invocation))
    if live:
        inputs = output / "public"
        inputs.mkdir()
        sdk = PublicSDK(Path(record["options"]["bundle"]), output / "sdk")
    else:
        inputs = development(Path(record["options"]["experiment"]), batch)
    dev = bank_sources(root / "rules.jsonl")
    counts, captures = {}, {}
    with workers(invocation, output, dev, profile["panel_width"]) as panel:
        for slot, name in enumerate(games):
            start = time.monotonic()
            path = inputs / (name + ".jsonl.gz")
            if live:
                n = collect(panel, sdk, path, profile["seed"], slot, profile)
            else:
                n = replay(panel, path)
            counts[name] = n
            captures[path.name] = digest(path)
            print(mode, name, n, round(time.monotonic() - start, 3), "seconds", flush=True)
    require(read_registration(root, seal) == record, "changed inputs")
    for arm in arms:
        dest = output / arm
        files = ("frozen.tsv", "members.jsonl", "programs.tsv", "conflicts.tsv", "native.txt",
                 "rebuild.tsv", "member-cap.txt", "launch.json", "completed.json")
        checks = {name: digest(dest / name) for name in files}
        save(dest / "manifest.json", dict(seal=seal, captures=captures, counts=panel.counts, mode=mode,
                                          checks=checks, frozen=checks["frozen.tsv"]))
    complete = all(n == profile["commands"] for n in counts.values()) and len(games) == profile["games"]
    save(output / "finished.json", dict(mode=mode, seal=seal, budget_complete=complete, dispatch=counts,
                                        manifests={arm: digest(output / arm / "manifest.json") for arm in arms},
                                        end_ns=time.time_ns(), disk_free=shutil.disk_usage(root).free,
                                        child_peak_rss_kib=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss))
    print("finished", mode, output, "budget_complete", complete, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("registration", type=Path)
    parser.add_argument("seal")
    sub = parser.add_subparsers(dest="operation", required=True)
    sub.add_parser("collect", help="the only command that creates new official SDK observations")
    historical = sub.add_parser("replay", help="read the existing development traces")
    historical.add_argument("batch", choices=BATCHES)
    historical.add_argument("output", type=Path)
    historical.add_argument("--sample", nargs="+")
    historical.add_argument("--arms", nargs="+", choices=ARMS, default=ARMS)
    args = parser.parse_args()
    root = args.registration.resolve(strict=True)
    if args.operation == "collect":
        run(root, args.seal)
    else:
        run(root, args.seal, batch=args.batch, output=args.output.resolve(), sample=args.sample, arms=args.arms)


if __name__ == "__main__":
    main()
