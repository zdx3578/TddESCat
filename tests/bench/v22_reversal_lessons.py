"""Reopen the prefix at every *planned* break with plain continuation."""
import argparse
import json
from pathlib import Path

from scripts.v21_capture_identity import ROOT, file_digest
from scripts.v22_operational import require, digest
from tests.bench import v22_response_arrivals as arrivals
from tests.bench import v22_transport_lessons as source
from tests.bench import v22_inverse_reads as inv
from tests.bench import v22_guard_forks as forks


def history(prefix, mark, seed):
    chain, previous, sites, trace = [], None, None, seed
    for r in prefix:
        c, new = r["action"], r["response"]
        trace = digest([trace, c, new])
        frame = inv.Picture(new["frame"][-1])
        output = source.cells(frame, mark)
        if (previous and inv.legal(c) and previous["state"] == new["state"] == "NOT_FINISHED" and
                previous["levels_completed"] == new["levels_completed"] and not new["full_reset"]):
            chain.append(dict(command=c, event=trace, before=sites, after=output))
        else:
            chain.clear()
        previous, sites = new, output
    return dict(rows=chain, mark=mark, origin=sites, frame=frame.seal, shape=list(frame.shape),
                menu=previous["available_actions"], evidence=trace)


def examples(root, seal):
    path = root/"results.json"
    require(file_digest(path) == seal, "unverified orbit result")
    paid = json.loads(path.read_bytes())
    record = root/"protocol.json"
    protocol = json.loads(record.read_bytes())
    agenda = json.loads((root/"agenda.json").read_bytes())
    require(file_digest(record) == paid["protocol"] and digest(agenda) == protocol["agenda"]
            and not paid["control"] and not paid["authority"], "changed orbit selection")
    for p in (Path(forks.__file__), Path(inv.__file__), Path(arrivals.__file__), Path(source.__file__),
              ROOT/"scripts"/"v21_adjacent_interventions.py"):
        require(file_digest(p) == protocol["code"][p.name], "different input reader")
    keys = {}
    for r in paid["reports"]:
        key = (r["id"], r["step"])
        require(key not in keys, "duplicate exposure")
        keys[key] = r
    plans, records, missed = [], {}, 0
    for e in agenda["entries"]:
        for j, role in enumerate(e["roles"]):
            for h, forecast in enumerate(role["steps"], 1):
                if not forecast["differs"]:
                    continue
                k = e["id"], h
                if k not in keys or keys[k]["status"] != "aligned":
                    missed += 1
                    continue
                receipt = keys[k]
                stage = root/f"step-{h}"
                closed = stage/"arms"/"closed.json"
                header = stage/"arms"/"frozen.json"
                require(file_digest(closed) == receipt["closed"] and
                        file_digest(header) == receipt["frozen"] and
                        json.loads(header.read_bytes())["protocol"] == paid["protocol"],
                        "changed intervention provenance")
                captures = json.loads(closed.read_bytes())["captures"]
                full = arrivals.captured(stage, e, e["id"], receipt["proof"], receipt["frozen"], captures)
                # Remove the probed command and its reply before proposing
                # any other command. Every planned break remains eligible.
                prefix = full[:-1]
                problem = history(prefix, role["mark"], digest([e["game"]]))
                problem.update(id=[*k, j], command=e["command"], game=e["game"])
                plans.append(dict(problem, lesson=digest(problem)))
                records[k] = full
    require(file_digest(path) == seal and plans, "empty or unstable orbit")
    return plans, records, missed, protocol


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("seal")
    cli.add_argument("out", type=Path)
    args = cli.parse_args()
    require(not args.out.resolve().is_relative_to(ROOT), "external evidence required")
    tasks, _, missed, _ = examples(args.root, args.seal)
    with args.out.open("x") as st:
        for task in tasks:
            print(json.dumps(task, separators=(",", ":")), file=st)
    print(len(tasks), missed, file_digest(args.out))


if __name__ == "__main__":
    main()
