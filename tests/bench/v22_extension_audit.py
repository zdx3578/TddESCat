"""Measure actual gain revisions on sealed chronological observation streams."""
import argparse
import gzip
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys

if __name__ == "__main__":
    sys.path[:0] = [str(Path(__file__).resolve().parents[2]),
                    str(Path(__file__).resolve().parents[2]/"python/src")]

from scripts.v22_operational import require
from tests.bench.v22_pair_audit import ROOT, PACKAGE, panels

FOLDER = ROOT/"tests/fixtures/v22_extension"
SOURCES = "96fa43b11d76789ef953cd2f54cc67d20bb703d59ad5f59c5fa1f17510bd7cde"
BASE = "9436640b0b83e639160a354d21fa4cf93e0957d4"
ROUNDS = 32
STAGES = ("derive", "review", "consume")
ARMS = ("deferred", "extension")


def inputs(folder):
    raw = gzip.decompress((folder/"queries.tsv.gz").read_bytes())
    require(sha256(raw).hexdigest() == SOURCES, "wrong observation stream")
    # Keep the pre-existing game cut. Different generator versions can
    # produce different numbers of questions for the same source actions.
    cuts = panels(folder.parent/"v22_pairs/production.tsv.gz")
    groups = (cuts[:1], cuts[1:3], cuts[3:])
    index = {row[0]: name for name, group in zip(STAGES, groups, strict=True) for block in group for row in block}
    out = {name: [] for name in STAGES}
    for line in raw.decode().splitlines():
        game, step, text = line.split("\t")
        out[index[game]].append((game, int(step), text))
    require(list(map(len, out.values())) == [187, 169, 212], "unexpected source division")
    return out


def implementation(root, *, complete=False):
    paths = (PACKAGE/"gap/MethodGeneration.gi", PACKAGE/"bin/serve.g",
             Path("julia/TddESCat/src/PartitionSearch.jl"), Path("tests/bench/v22_gain_revisions.jl"))
    raw = {str(k): (root/k).read_bytes() for k in paths}
    if not complete:
        # Bind the gain reader, common wire parser, operation table, shape
        # checks and service loop. Other operations have separate consumers.
        key = str(PACKAGE/"bin/serve.g")
        service = raw.pop(key)
        left = service.index(b'    if op=', service.index(b'ACRequest := function('))
        # Protocol 24 also exposes the inventory. Locate the first branch
        # structurally, keeping the common parser and the entire wire table.
        service.index(b'op="matches" then', left)
        gain = service.index(b'    elif op="gain_select" then', left)
        end = service.index(b'    elif op=', gain+1)
        loop = service.index(b'    Error("unknown action operation");', end)
        raw[key+"#gain_select"] = service[:left]+service[gain:end]+service[loop:]
    return {k: sha256(v).hexdigest() for k, v in raw.items()}


def stage(path, mode):
    for part in (PACKAGE, Path("julia/TddESCat/src")):
        shutil.copytree(ROOT/part, path/part)
    (path/"tests/bench").mkdir(parents=True)
    for name in ("v22_test_kernel.jl", "v22_gain_revisions.jl"):
        shutil.copyfile(ROOT/"tests/bench"/name, path/"tests/bench"/name)
    root = path/PACKAGE/"gap"
    if mode == "trial":
        program = root/"MethodGeneration.gi"
        s = program.read_text()
        a = s.index('BindGlobal("ACPublishedExtension",')
        b = s.index("# A pending bucket", a)
        program.write_text(s[:a]+'BindGlobal("ACPublishedExtension",ACGainExtension(ACPublishedPairs.proof.values));\n\n'+s[b:])
    elif mode == "withdrawn":
        (root/"extension.proof").write_text("0\n")
    else:
        require(mode == "installed", "unrecognised mode")


def run(args):
    blocks = inputs(FOLDER)
    path = args.output.resolve()
    path.mkdir()
    # Capture the exact tested sources before replacing the activation
    # statement of the uninstalled trial. Never import its package into
    # the independent checker or write the experiment into the solver.
    launch = subprocess.check_output(["git", "-C", ROOT, "rev-parse", "HEAD"], text=True).strip()
    subprocess.run(["git", "-C", ROOT, "merge-base", "--is-ancestor", BASE, launch], check=True)
    files = implementation(ROOT)
    complete = implementation(ROOT, complete=True)
    (path/"launch.json").write_text(json.dumps(dict(build=launch, parent=BASE, files=complete,
                                                  producer=files))+"\n")
    stage(path, args.mode)
    (path/"batches").write_text("".join(name+"\n" for name in STAGES))
    for name, rows in blocks.items():
        (path/(name+".rows")).write_text("".join(r[2]+"\n" for r in rows))
    cmd = [args.julia, "--startup-file=no", "-O1", path/"tests/bench/v22_gain_revisions.jl",
           path, args.settings.resolve(), path/"batches", str(ROUNDS), "--extension", path]
    with (path/"timings").open("xb") as raw, (path/"traffic.log").open("xb") as log:
        subprocess.run(cmd, check=True, stdout=raw, stderr=log)
    lines = (path/"timings").read_text().splitlines()
    size = 2*(ROUNDS+1)
    require(len(lines) == size*len(STAGES), "missing paired trials")
    results = {}
    for i, name in enumerate(STAGES):
        rows = {k: [] for k in ARMS}
        for j, line in enumerate(lines[i*size:(i+1)*size]):
            arm, *values = line.split()
            require(arm == ARMS[(j//2+j%2) % 2], "unbalanced timing order")
            rows[arm].append(list(map(int, values)))
        actions = {k: [list(map(int, line.split())) for line in (path/(name+"."+k)).read_text().splitlines()]
                   for k in ARMS}
        results[name] = dict(timings=rows, actions=actions)
    require(complete == implementation(ROOT, complete=True), "producer changed during trials")
    result = dict(parent=BASE, files=files, source=SOURCES, mode=args.mode, stages=results)
    (path/"cost.json").write_text(json.dumps(result, separators=(",", ":"))+"\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("julia", type=Path)
    parser.add_argument("settings", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--mode", choices=("trial", "installed", "withdrawn"), required=True)
    run(parser.parse_args())
