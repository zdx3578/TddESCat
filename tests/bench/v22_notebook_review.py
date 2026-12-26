"""Read-only comparison of delivered archives and their independent clean starts."""
import argparse
import ast
from collections import Counter
from hashlib import file_digest, sha256
import json
from pathlib import Path
import subprocess
from zipfile import ZipFile


def require(condition, problem):
    if not condition:
        raise ValueError("Notebook review: " + problem)


def checksum(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def git(root, *args):
    return subprocess.run(["git", "-C", root, *args], capture_output=True, text=True, check=True).stdout.strip()


def plan(book, pin):
    stage = pin["stages"]
    require(len(set(stage)) == len(stage) and {"methods", "refine", "derived", "constructions", "readers"} <= set(stage)
            and stage[:4] == ["regression", "replay", "public50", "intervention"]
            and stage[-2:] == ["public300", "transfer"], "missing or reordered stages")
    dependencies = pin["dependencies"]
    required = dict(transfer="public300", intervention="public50", constructions="derived", refine="derived")
    require(required.items() <= dependencies.items()
            and all(stage.index(k) > stage.index(v) for k, v in dependencies.items()), "unbound stage")
    cells = ["".join(row["source"]) for row in book["cells"] if row["cell_type"] == "code"]
    startup = """from pathlib import Path
import runpy
root = Path(globals().get("V22_ROOT", Path.cwd())).resolve()
Session = runpy.run_path(str(root / "__main__.py"))["Session"]
session = Session(root, globals().get("V22_MODE", "check"))
session.inspect()"""
    require(cells and ast.dump(ast.parse(cells[0])) == ast.dump(ast.parse(startup))
            and cells[-1] == "result = session.finish()"
            and cells[1:-1] == [f'session.stage("{s}")' for s in stage], "Notebook skips or adds an execution")
    return stage


def resource(rows, key, begin, end):
    counts = Counter(r["kind"] for r in rows)
    times = [r["time_ns"] for r in rows]
    require(counts["start"] == counts["end"] == 1 and times == sorted(times)
            and begin <= times[0] <= times[-1] <= end and rows[0]["role"] == key
            and rows[0]["kind"] == "start" and rows[-1]["kind"] == "end", "resource stream outside probe")
    final = rows[-1]
    coverage = final["coverage"]
    require(counts["sample"] == final["samples"] == coverage["samples"] > 0
            and counts["alert"] == final["alerts"], "lost resource samples")
    rss = [r["values"]["tree.rss_bytes"] for r in rows if r["kind"] == "sample"
           and r["values"].get("tree.rss_bytes") is not None]
    require(rss and max(rss) == final["peaks"]["tree.rss_bytes"], "unverified peak resident memory")
    changes = Counter(c["metric"] for r in rows if r["kind"] == "alert" for c in r.get("changes", ()))
    return dict(coverage=coverage, alerts=counts["alert"], changed_metrics=changes, peaks=final["peaks"])


def compare_probe(files, load, key, before, end):
    prefix = "preflight/"+key
    start = json.loads(load(prefix+".command.json"))
    result = json.loads(load(prefix+".result.json"))
    require(start.items() <= result.items() and result["returncode"] == 0
            and before <= result["start_ns"] < result["end_ns"] <= end
            and sha256(load(prefix+".log")).hexdigest() == result["log"], "changed "+key+" execution")
    argv = result["command"]
    require((key == "python" and argv[0] == result["interpreter"] and "-c" in argv
             and all(test in argv[-1] for test in ("test_v22_acceptance", "test_v22_transfer_runtime")))
            or (key == "julia" and argv[-1] == "tests/julia/v22_transfer.jl"), "missing native check")
    streams = [name for name in files if name.startswith("preflight/resources-"+key+"-") and name.endswith(".jsonl")]
    require(len(streams) == 1, "missing or duplicated resource stream")
    rows = [json.loads(x) for x in load(streams[0]).splitlines()]
    info = resource(rows, key, result["start_ns"], result["end_ns"])
    return dict(**info, seconds=(result["end_ns"]-result["start_ns"])/1e9), result["end_ns"]


def performance(files, load, pin, checkout):
    run = json.loads(load("run.json"))
    require(run["mode"] == "check" and run["commit"] == pin["commit"] and run["clean_start"] is True
            and run["planned"] == pin["stages"] and run["completed"] == [] and run["all_stages"] is False,
            "startup credited as a formal run")
    start = json.loads(load("preflight.start.json"))
    result = json.loads(load("preflight.end.json"))
    require(start.items() <= result.items() and result["returncode"] == 0 and "probe" in result["command"]
            and checkout["started_ns"] <= checkout["checked_out_ns"] <= run["started_ns"]
            <= start["started_ns"] < result["ended_ns"] <= run["ended_ns"]
            and sha256(load("preflight.log")).hexdigest() == result["log"], "wrong startup record")
    require(json.loads(load("preflight/observed.json")) == pin and json.loads(load("preflight/startup.json")) ==
            dict(verified=True, commit=pin["commit"], versions=pin["versions"]), "different build or toolchain")
    stats = {}
    cursor = start["started_ns"]
    for key in ("python", "julia"):
        stats[key], cursor = compare_probe(files, load, key, cursor, result["ended_ns"])
    return dict(seconds=(run["ended_ns"]-run["started_ns"])/1e9, **stats)


def review(package, workspace, commit):
    root = workspace.resolve(strict=True)
    checkout = root/"checkout"
    with ZipFile(package) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        pin, members = manifest["identity"], manifest["files"]
        require(manifest["schema"] == 22 and pin["commit"] == commit and len(commit) == 40
                and json.loads((root/"manifest.json").read_bytes()) == manifest,
                "different archive or checkout manifest")
        require(len(archive.namelist()) == len(members)+1 and set(archive.namelist()) == {"manifest.json", *members},
                "unexpected or duplicate members")
        for name, stamp in members.items():
            path = root/name
            require(path.resolve().is_relative_to(root) and path.relative_to(root).as_posix() == name
                    and not path.is_symlink() and path.stat().st_size == archive.getinfo(name).file_size == stamp["size"],
                    "bad archive path or length")
            with archive.open(name) as stream:
                require(file_digest(stream, "sha256").hexdigest() == checksum(path) == stamp["sha256"],
                        "changed member "+name)
        stages = plan(json.loads(archive.read("V22.ipynb")), pin)
        outputs = [name.removeprefix("performance/") for name in members if name.startswith("performance/")]
        embedded = performance(outputs, lambda k: archive.read("performance/"+k), pin,
                               json.loads(archive.read("performance/checkout.json")))
    startup = json.loads((root/"startup.json").read_bytes())
    require(startup["archive"] == checksum(package), "this package did not supply this checkout")
    bundle = str(root/"source.bundle")
    git(checkout, "bundle", "verify", bundle)
    require(git(checkout, "bundle", "list-heads", bundle).split() == [commit, "HEAD"]
            and git(checkout, "rev-parse", "HEAD") == commit and git(checkout, "rev-parse", "HEAD^{tree}") == pin["tree"]
            and not git(checkout, "status", "--porcelain") and not git(checkout, "remote")
            and (checkout/".git").is_dir() and not (checkout/".git/objects/info/alternates").exists()
            and checksum(checkout/"scripts/v22_notebook_bootstrap.py") == members["__main__.py"]["sha256"]
            and checksum(checkout/"config/v22_public25.toml") == pin["profile"], "checkout is foreign or incomplete")
    first = min((root/"results").glob("*/run.json"), key=lambda p: int(p.parent.name)).parent
    observed = performance([p.relative_to(first).as_posix() for p in first.rglob("*") if p.is_file()],
                           lambda k: (first/k).read_bytes(), pin, startup)
    keys = ("__main__.py", "V22.ipynb", "README.md")
    hashes = {k: members[k]["sha256"] for k in (*keys, "source.bundle")}
    report = dict(package=str(package), sha256=startup["archive"], bytes=package.stat().st_size, stages=stages,
                  tree=pin["tree"], commit=commit, versions=pin["versions"], members=hashes,
                  embedded=embedded, observed=observed, workspace=str(root), run=str(first))
    return report, (pin, {k: members[k] for k in keys})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--rebuilt", type=Path, nargs=2, metavar=("PACKAGE", "WORKSPACE"))
    parser.add_argument("package", type=Path)
    parser.add_argument("workspace", type=Path)
    args = parser.parse_args()
    original, identity = review(args.package, args.workspace, args.commit)
    result = dict(original=original)
    if args.rebuilt:
        rebuilt, comparison = review(*args.rebuilt, args.commit)
        require(identity == comparison and not args.workspace.samefile(args.rebuilt[1])
                and not args.package.samefile(args.rebuilt[0]), "not an independent rebuild of the same Notebook")
        result.update(rebuilt=rebuilt, identical_members={
            name: code == rebuilt["members"][name] for name, code in original["members"].items()})
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
