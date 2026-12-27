"""Compare a generated section program with its frozen parent on disjoint questions."""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import re
import shutil
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.v22_operational import digest, require
from scripts.v22_publish_sections import PHASES, PARENT, adaptations, answer, inputs, receipt
from tests.bench.v22_partition_audit import ROOT, kernel


def request(ask, kind, data):
    if kind == "goal":
        access, columns = data
        return ask(5, len(access), "preimage", [[-len(columns)], access, *columns])
    n, right = data
    return ask(57, n, "join_support", [[len(right)], right])


def experiment(directory, *, trace=False, shapes=()):
    # Instrument a disposable copy only. No trial program or generated
    # grant can be selected by a message to the production service.
    root = directory / ("observe" if trace else "evaluate")
    package = "gap/ActionCognition"
    shutil.copytree(ROOT / package, root / package)
    file = root / package / "gap/MethodGeneration.gi"
    src = file.read_text()
    release = r'^BindGlobal\("ACPublishedSections",.*$'
    payload = json.dumps(shapes)
    require(re.fullmatch(r"[ \[\],0-9]+", payload), "bad experiment")
    src, matches = re.subn(release, 'BindGlobal("ACPublishedSections",List('+payload+
                           ',s->ACGenerateSections(s[1],s[2])));', src, flags=re.MULTILINE)
    require(matches == 1, "changed release site")
    if trace:
        destination = json.dumps(str(directory/"calls"))
        marker = "    for method in ACPublishedSections do"
        require(src.count(marker) == 1, "changed finite reader")
        src = src.replace(marker, "    AppendTo("+destination+',width," ",JoinStringsWithSeparator(List(wanted,String),","),"\\n");\n'+marker)
    file.write_text(src)
    return root


def withdrawn(settings, history, live, output):
    """Re-read each unseen input via the parent CAP construction after retiring the grant."""
    task_groups, population = inputs(history, live)
    output.mkdir(parents=True, exist_ok=False)
    checked = []
    with TemporaryDirectory(dir=output.resolve()) as tmp:
        path = Path(tmp)
        package = "gap/ActionCognition"
        shutil.copytree(ROOT/package, path/package)
        (path/package/"gap/sections.proof").write_text("0\n")
        with kernel(settings, root=path) as (ask, _):
            for kind, data, source, key in task_groups[-1]:
                actual = request(ask, kind, data)
                require(actual == answer(kind, data), "retired program lost its fallback")
                checked.append([source, key, digest(actual)])
    result = dict(control=False, generated=False, population=population, count=len(checked), answers=digest(checked))
    (output/"withdrawn.json").write_text(json.dumps(result, indent=2)+"\n")
    print("withdrawn", len(checked), flush=True)


def compare(settings, history, live, parent, output, published):
    def check():
        command = ["git", "-C", str(parent)]
        require(subprocess.check_output([*command, "rev-parse", "HEAD"], text=True).strip() == PARENT
                and not subprocess.check_output([*command, "status", "--porcelain", "--", "gap/ActionCognition"]),
                "different parent service")

    check()
    sets, population = inputs(history, live)
    output.mkdir(parents=True, exist_ok=False)
    records = []
    with TemporaryDirectory(dir=output.resolve()) as tmp, ExitStack() as stack:
        directory = Path(tmp)
        with kernel(settings, root=experiment(directory, trace=True)) as (ask, _):
            for kind, data, *_ in sets[0]:
                require(request(ask, kind, data) == answer(kind, data), "broken observation")
        calls = (directory/"calls").read_text().splitlines()
        demand = [(int(w), tuple(map(int, ports.split(",")))) for w, ports in (x.split() for x in calls)]
        shapes = sorted({s for s in demand if demand.count(s) > 1})
        require(shapes, "no repeated observation")
        (output/"observations.json").write_text(json.dumps(demand)+"\n")
        target = ROOT if published else experiment(directory, shapes=shapes)
        services = [stack.enter_context(kernel(settings, root=path)) for path in (parent.resolve(), target)]
        for phase, tasks in zip(PHASES, sets, strict=True):
            for kind in ("goal", "join"):
                cases = [t for t in tasks if t[0] == kind]
                expected = [(t[1], answer(kind, t[1])) for t in cases]
                source = receipt(cases)
                (output/(phase+"-"+kind+".json")).write_text(json.dumps(source)+"\n")
                for ask, _ in services:
                    for data, wanted in expected[:3]:
                        require(request(ask, kind, data) == wanted, "warmup")
                results = [[], []]
                for run in range(4):
                    for variant in ([0, 1] if run % 2 == 0 else [1, 0]):
                        ask, metrics = services[variant]
                        before = metrics.copy()
                        start = perf_counter_ns()
                        for data, wanted in expected:
                            require(request(ask, kind, data) == wanted, "changed finite action")
                        elapsed = perf_counter_ns()-start
                        results[variant].append(dict(total_ns=elapsed, **{k: metrics[k]-before[k]
                                                for k in ("runtime_ns", "sent", "received")}))
                changed = 0
                for data, _ in expected:
                    for new in adaptations(kind, data):
                        wanted = answer(kind, new)
                        for ask, _ in services:
                            require(request(ask, kind, new) == wanted, "lost use or withdrawal")
                        changed += 1
                times = [median(x["total_ns"] for x in run) for run in results]
                records.append(dict(phase=phase, kind=kind, count=len(cases), source=digest(source),
                                    results=results, changed=changed, median_ns=times))
                print(phase, kind, len(cases), changed, times, flush=True)
    check()
    result = dict(population=population, records=records, observations=digest(demand), shapes=shapes,
                  parent=PARENT, control=False, published=published)
    (output/"comparison.json").write_text(json.dumps(result, indent=2)+"\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("settings", "history", "live", "parent", "output"):
        parser.add_argument(name, type=Path)
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--published", action="store_true")
    options.add_argument("--withdrawn", action="store_true")
    args = vars(parser.parse_args())
    if args.pop("withdrawn"):
        withdrawn(args["settings"], args["history"], args["live"], args["output"])
    else:
        compare(**args)
