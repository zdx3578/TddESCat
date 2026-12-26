"""Ask the pinned Julia predictor about the registered action variants, without learning their effect."""

import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess

from tests.bench import v21_control_residual_issue as issue
from tests.bench.v21_control_cap_inputs import records, stamp, writer
from tests.bench.v21_control_extensions_compile import public_points
from tests.bench.v21_control_protocol import canonical, digest, identity, legal, require, save
from tests.bench.v21_unseen_protocol import Issue, events


MODEL = "5d40ad2f5f03faa5890502ad2f88f519c1f1b40980e6a38dcf338c324724f9e8"


def requests(q, ticket):
    require(all(ticket[k] == q[k] for k in ("game", "step", "prefix"))
            and ticket["target"] == stamp(q["target"]), "wrong question")
    possible = ticket["points"]
    if not possible:
        return []
    before = issue.opening(q)
    original = [c for c in q["commands"] if 1 <= c[0] <= 6]
    sequence = [*original]
    for contact in possible:
        command = contact["command"]
        require(legal(command, before)[0] == 6 and command not in sequence
                and (contact["direct"] or contact["aligned"]), "unbound or duplicated point")
        sequence.append(command)
    return sequence


def replay(args):
    games = identity(args.joint)["games"]
    require(digest(args.public) == issue.PUBLIC, "wrong joint control opportunities")
    stream = zip(records(args.public), public_points(args.prescribed), strict=True)
    root = Path(__file__).resolve().parents[2]
    code = issue.sources(root, args.source)
    require(code["model"] == MODEL, "different Julia predictor")
    seal = digest(args.prescribed/"registered.json")
    folder = args.output
    folder.mkdir(parents=True)
    app = [args.julia, "--startup-file=no", "--history-file=no", "--threads=1", "--compiled-modules=existing",
           "-O1", "--project="+str(args.source/"julia/TddESCat"), Path(issue.__file__).with_suffix(".jl"),
           args.source, root, args.gap, args.roots, folder, args.order]
    budget = Counter()
    journal = folder/"models.jsonl.gz"
    with (writer(journal) as emit, (folder/"stderr.log").open("xb") as log,
          subprocess.Popen(app, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log, text=True) as worker):
        signed = None
        try:
            for game in games:
                print("begin", game, file=worker.stdin)
                before = None
                for e in events(args.joint/"live"/(game+".jsonl.gz")):
                    if not isinstance(e, Issue):
                        before = e
                        print(e.wire(), file=worker.stdin, flush=True)
                        continue
                    if e.command[0] == 0:
                        print(e.wire(), file=worker.stdin, flush=True)
                        require(worker.stdout.readline().strip() == f"ready {e.step}", "unsettled reset")
                        continue
                    q, ticket = next(stream)
                    require((game, e.step, e.command, before.image.hex(), before.menu) ==
                            (q["game"], q["step"], tuple(q["action"]), q["before"], tuple(q["menu"])),
                            "different public prefix")
                    commands = requests(q, ticket)
                    print(e.wire(), canonical(commands).decode(), file=worker.stdin, flush=True)
                    require(worker.stdout.readline().strip() == f"ready {e.step}", "missing Julia response")
                    if signed is None:
                        signed = (folder/"extra.jsonl").open("rb")
                    row = signed.readline()
                    require(row.endswith(b"\n"), "truncated intervention answer")
                    result = json.loads(row)
                    issue.readback(q, commands, result)
                    emit(dict(result, prefix=q["prefix"], ticket=stamp(ticket)), flush=True)
                    budget.update(openings=1, exposures=bool(commands), questions=len(commands),
                                  supplementary=len(ticket["points"]))
                print(game, budget, flush=True)
            worker.stdin.close()
            require(not worker.stdout.read() and worker.wait() == 0 and not signed.readline(), "unfinished prediction")
        finally:
            if not worker.stdin.closed:
                worker.stdin.close()
            if signed is not None:
                signed.close()
    require(next(stream, None) is None and digest(folder/"frozen.tsv") == issue.ENDPOINTS
            and code == issue.sources(root, args.source) and seal == digest(args.prescribed/"registered.json"),
            "changed original action effect or model")
    save(folder/"signed.json", dict(input=seal, model=code, reader=digest(Path(__file__)), counts=budget,
                                    endpoints=issue.ENDPOINTS, forecasts=digest(journal)))
    print(digest(folder/"signed.json"), budget)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("joint", "public", "prescribed", "source", "output", "julia", "gap"):
        parser.add_argument(name, type=Path)
    parser.add_argument("roots")
    parser.add_argument("--order", choices=("direct", "reverse"), default="direct")
    replay(parser.parse_args())
