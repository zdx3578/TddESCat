"""Collect an immutable reproduction, or verify published receipts with Python alone."""
import argparse
import getpass
import gzip
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import time
import tomllib

if __package__:
    from .v21_inverse_review import digest, require, save
else:
    from v21_inverse_review import digest, require, save


HERE = Path(__file__).resolve().parent


def read(path):
    return json.loads(path.read_bytes())


def unpack(inputs, destination, name):
    paths = [f for f in (inputs/name, inputs/(name+".gz")) if f.is_file()]
    require(len(paths) == 1, f"need one raw or gzipped {name}")
    source, = paths
    if source.suffix != ".gz":
        return source
    path = destination/name
    with gzip.open(source) as stream, path.open("xb") as output:
        shutil.copyfileobj(stream, output)
    return path


def run_phase(tmp, name, script, parameters):
    command = [sys.executable, "-B", HERE/script, *parameters]
    timer = tmp/(name+".usage")
    start = time.time_ns()
    with (tmp/(name+".log")).open("xb") as log:
        subprocess.run(["/usr/bin/time", "-o", timer, "-f", "%e %U %S %M %I %O %x", *command],
                       stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, check=True,
                       env=dict(os.environ, LC_ALL="C", PYTHONDONTWRITEBYTECODE="1"))
    finish = time.time_ns()
    elapsed, user, system, rss, inputs, outputs, status = timer.read_text().split()
    result = dict(start_ns=start, finish_ns=finish, elapsed_s=float(elapsed), user_s=float(user),
                  system_s=float(system), max_rss_kib=int(rss), in_blocks=int(inputs),
                  out_blocks=int(outputs), status=int(status), implementation=digest(HERE/script))
    print(name, result, flush=True)
    return result


def review_args(args, forecast, production, evidence, output):
    params = [args.capture, forecast, evidence/"seal"/"plans.json.gz", evidence/"sdk", output,
              "--production", production]
    if args.reference:
        params.extend(["--reference", args.reference])
    return params


def publish(tmp, phases, free_before):
    evidence = tmp/"evidence"
    for subdir, names in (("seal", ("native.json", "plans.json.gz")),
                          ("seal/initial", ("input.txt", "output.txt")),
                          ("seal/joint", ("input.txt", "output.txt")),
                          ("sdk", ("start.json", "finish.json", "sdk.jsonl.gz")),
                          ("", ("audit.json", "seal.log", "sdk.log", "audit.log"))):
        dest = evidence/subdir
        dest.mkdir(parents=True, exist_ok=True)
        for name in names:
            shutil.copyfile(tmp/subdir/name, dest/name)
    if "withdraw" in phases:
        shutil.copytree(tmp/"withdraw", evidence/"withdraw")
        shutil.copyfile(tmp/"withdraw.log", evidence/"withdraw.log")
    for name in phases:
        root = tmp/"sdk" if name == "sdk" else tmp
        data, = root.glob("resources-inverse-"+name+"-*.jsonl")
        shutil.copyfile(data, evidence/(name+".resources.jsonl"))
    audit = read(evidence/"audit.json")
    require(phases["seal"]["finish_ns"] <= audit["sdk_start_ns"]
            <= audit["sdk_finish_ns"] <= phases["audit"]["start_ns"], "inconsistent collection order")
    save(evidence/"run.json", dict(schema=1, phases=phases, host=platform.node(), user=getpass.getuser(),
                                   python=platform.python_version(), platform=platform.platform(),
                                   free_before=free_before, free_after=shutil.disk_usage(tmp).free))
    paths = sorted(p for p in evidence.rglob("*") if p.is_file())
    checks = "".join(f"{digest(p)}  {p.relative_to(evidence)}\n" for p in paths)
    (evidence/"SHA256SUMS").write_text(checks)
    print("published", evidence, "bytes", sum(p.stat().st_size for p in paths)+len(checks), flush=True)


def collect(args, forecast, production):
    sys.path[:0] = [str(args.project), str(args.project/"python/src")]
    from tddesc_tools.resource_watch import watch_resources

    settings = tomllib.loads(args.config.read_text())
    base = args.config.resolve().parent
    gap = args.gap or base/settings["gap"]
    gap_root = args.gap_root or ";".join(str(base/r) for r in settings["gap_roots"])
    bundle = args.bundle or base/settings["bundle"]
    tmp = args.output
    free_before = shutil.disk_usage(tmp).free
    programs = dict(seal=("v21_inverse_review.py",
                          ["--capture", args.capture, "--forecast", forecast, "--production", production,
                           "--gap", gap, "--gap-root", gap_root, "--config", args.config, tmp/"seal"]),
                    sdk=("v21_inverse_review_sdk.py", [args.capture, forecast, bundle,
                                                       tmp/"seal"/"plans.json.gz", tmp/"sdk",
                                                       "--project", args.project]),
                    audit=("v21_inverse_review_audit.py",
                           review_args(args, forecast, production, tmp, tmp/"audit.json")))
    if args.withdrawals:
        julia = args.julia or base/settings["julia"]
        source = args.project/"julia/TddESCat/src/ControlRelations.jl"
        programs["withdraw"] = ("v21_inverse_review_withdraw.py",
                                [tmp/"seal"/"plans.json.gz", tmp/"audit.json", tmp/"withdraw",
                                 "--julia", julia, "--source", source])
    if args.solver_commit:
        require(re.fullmatch("[0-9a-f]{40}", args.solver_commit), "full solver revision required")
        programs["sdk"][1].extend(["--solver-commit", args.solver_commit])
    phases = {}
    for name, (script, params) in programs.items():
        if name == "sdk":
            phases[name] = run_phase(tmp, name, script, params)
        else:
            with watch_resources(tmp, os.getpid(), "inverse-"+name):
                phases[name] = run_phase(tmp, name, script, params)
    publish(tmp, phases, free_before)


def verify_files(root):
    expected = {}
    for line in (root/"SHA256SUMS").read_text().splitlines():
        value, path = line.split("  ", 1)
        require(path not in expected, "duplicate checksum")
        expected[path] = value
    actual = {str(p.relative_to(root)): digest(p) for p in root.rglob("*")
              if p.is_file() and p != root/"SHA256SUMS"}
    require(expected and expected == actual, "missing, additional or damaged evidence")


def verify(args, forecast, production):
    verify_files(args.evidence)
    output = args.output/"recomputed.json"
    subprocess.run([sys.executable, "-B", "-S", HERE/"v21_inverse_review_audit.py",
                    *review_args(args, forecast, production, args.evidence, output)], check=True)
    published, computed = read(args.evidence/"audit.json"), read(output)
    skip = {"audit_ns", "historical_ns", "implementation"}
    if not args.reference or published["historical_crosscheck"] is None:
        skip.add("historical_crosscheck")
    require({k: v for k, v in published.items() if k not in skip}
            == {k: v for k, v in computed.items() if k not in skip}, "review differs from published control results")
    if (args.evidence/"withdraw").is_dir():
        subprocess.run([sys.executable, "-B", "-S", HERE/"v21_inverse_review_withdraw.py",
                        args.evidence/"seal"/"plans.json.gz", output, args.evidence/"withdraw", "--verify"],
                       check=True)
    print("verified", args.evidence, "prior_checked", bool(args.reference),
          "same_implementation", published["implementation"] == computed["implementation"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    new = modes.add_parser("collect", help="Fresh, native GAP and SDK trials")
    check = modes.add_parser("verify", help="No SDK, GAP, Julia or Rust required")
    for mode in (new, check):
        mode.add_argument("output", type=Path, help="New directory for this run")
        mode.add_argument("--inputs", type=Path, required=True,
                          help="Directory of committed and production-inverse JSON")
        mode.add_argument("--capture", type=Path, required=True)
        mode.add_argument("--reference", type=Path, help="Optional prior evidence directory")
    new.add_argument("--config", type=Path, required=True)
    new.add_argument("--project", type=Path, default=HERE.parents[1])
    new.add_argument("--bundle", type=Path)
    new.add_argument("--gap", type=Path)
    new.add_argument("--gap-root")
    new.add_argument("--solver-commit", help="Full source revision of the Julia and Rust inputs")
    new.add_argument("--withdrawals", action="store_true", help="Check sequential withdrawal and restoration")
    new.add_argument("--julia", type=Path)
    check.add_argument("--evidence", type=Path, required=True)
    cmd = parser.parse_args()
    cmd.output.mkdir(parents=True, exist_ok=False)
    producer = unpack(cmd.inputs, cmd.output, "committed.json")
    inverse = unpack(cmd.inputs, cmd.output, "production-inverse.json")
    (collect if cmd.mode == "collect" else verify)(cmd, producer, inverse)
