"""Issue path predictions with branch-local conditions, preserving the public root and all earlier receipts."""

from contextlib import ExitStack
from pathlib import Path
import argparse
import gzip
import resource
import subprocess
import time

from tests.bench import v21_advance_freeze as upstream
from tests.bench import v21_path_freeze as base
from tests.bench.v21_unseen_protocol import development, digest, require, save


def inputs(args, files, root):
    source = upstream.inputs(args, files, root)
    names = [Path(__file__), Path(__file__).with_suffix(".jl"),
             Path(__file__).with_name("v21_persist_guards.jl"),
             Path(__file__).with_name("v21_persist_tracks.jl"),
             Path(__file__).with_name("v21_persist_cap.jl"),
             Path(__file__).with_name("v21_persist_cap.g"),
             Path(__file__).with_name("v21_persist_cycle.jl"),
             Path(__file__).with_name("v21_persist_basis.jl")]
    source["model"].update({p.name: digest(p) for p in names})
    source["advance"] = "persistent"
    return source


def run(args):
    start = time.perf_counter_ns()
    ref = base.anchor(args.ordered, args.batch)
    files = sorted(development(args.experiment, args.batch).glob("*.jsonl.gz"))
    require([p.name for p in files] == sorted(ref["captures"]), "missing input")
    if args.capture:
        files = [p for p in files if p.name.removesuffix(".jsonl.gz") in args.capture]
        require(len(files) == len(args.capture), "unmatched pilot")
    source = inputs(args, files, ref)
    dest = args.output
    dest.mkdir(parents=True, exist_ok=False)
    launch = [args.julia, "--startup-file=no", "--history-file=no", "--threads=1", "-O1",
              Path(__file__).with_suffix(".jl"), args.source, args.experiment, args.gap,
              args.gap_root, dest, Path(base.__file__).with_suffix(".jl"),
              Path(upstream.__file__).with_name("v21_advance_state.jl"),
              Path(upstream.__file__).with_suffix(".jl")]
    save(dest / "identity.json", dict(source, launch=list(map(str, launch))))
    with ExitStack() as stack:
        journal = base.Journal(stack, dest)
        log = stack.enter_context((dest / "stderr.log").open("xb"))
        raw = stack.enter_context((dest / "issued.jsonl.gz").open("xb"))
        ledger = stack.enter_context(gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0, compresslevel=2))
        proc = stack.enter_context(subprocess.Popen(launch, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                                    stderr=log, text=True))
        counts = base.stream(proc, journal, ledger, files)
        proc.stdin.close()
        require(proc.wait() == 0 and proc.stdout.read() == "", "persistence issuer failed")
        journal.finish()
    require(source == inputs(args, files, base.anchor(args.ordered, args.batch)), "source drift")
    if not args.capture:
        require(digest(dest / "frozen.tsv") == ref["frozen"], "single-step change")
        require(all(counts[k] == v for k, v in ref["counts"].items()), "different receipt counts")
    files = {p.name: dict(bytes=p.stat().st_size, sha256=digest(p)) for p in sorted(dest.iterdir())}
    save(dest / "sealed.json", dict(source=source, files=files, counts=counts, pilot=bool(args.capture),
                                     elapsed_ns=time.perf_counter_ns() - start,
                                     child_maxrss_kib=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
                                     python_maxrss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for label in ("experiment", "source", "ordered", "output"):
        parser.add_argument(label, type=Path)
    parser.add_argument("batch", choices=base.REFERENCES)
    parser.add_argument("--julia", type=Path, required=True)
    parser.add_argument("--gap", type=Path, required=True)
    parser.add_argument("--gap-root", required=True)
    parser.add_argument("--capture", action="append")
    parser.set_defaults(variant="state")
    run(parser.parse_args())
