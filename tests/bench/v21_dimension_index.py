"""Incrementally import actual solver receipts and/or paired histories into one offline database."""
import argparse
from collections import Counter
from hashlib import file_digest
import json
from pathlib import Path
from time import perf_counter_ns

from scripts import v21_common_dimensions, v21_condition_dimensions, v21_dimension_program, v21_dimension_store
from scripts.v21_common_dimensions import ReceiptIndexer
from scripts.v21_dimension_program import identify, require
from scripts.v21_dimension_store import Library
from scripts.v21_receipt_dimensions import SCHEMA, UNITS
from tests.bench import v21_common_online, v21_common_replay


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def modules():
    sources = [Path(__file__), *(Path(m.__file__) for m in (v21_common_dimensions, v21_condition_dimensions,
               v21_dimension_program, v21_dimension_store, v21_common_online, v21_common_replay))]
    return {f.name: digest(f) for f in sources}


def paired(lib, folder, paired, filename, identity):
    source = folder/filename
    prediction = paired/filename
    evidence = dict(identity=identity, filename=filename, public=digest(source), paired=digest(prediction))
    token = "paired-" + identify(evidence)
    rows = ReceiptIndexer(lib, token, evidence)
    audit = v21_common_replay.audit(source, prediction, on_receipt=rows.paired)
    require(audit["source"] == evidence["public"] and audit["output"] == evidence["paired"],
            "paired material changed during import")
    return dict(name=filename, token=token, audit=audit, **rows.report())


def online(lib, public, *, observer=None):
    session = public/"learning/session.json"
    identity = dict(session=digest(session))
    # The capture workflow verifies the solver launch and replay separately.
    # The importer certifies only the receipts, sealed decisions and measured uses.
    token = "online-" + identify(identity)
    rows = ReceiptIndexer(lib, token, identity)

    def visit(*args):
        rows.online(*args)
        if observer:
            observer(*args)

    audit = v21_common_online.audit(public, on_receipt=visit)
    require(digest(session) == identity["session"] and audit["through"] == rows.count,
            "incomplete or changed capture")
    return dict(name=audit["game"], token=token, audit=audit, **rows.report())


def summarize(lib):
    start = perf_counter_ns()
    n = lib.verify()
    elapsed = perf_counter_ns()-start
    c = lib.catalog
    material = c.export()
    keys = [c.by_name[name, 1] for name in UNITS]
    require(identify([c.nodes[key] for key in keys]) == SCHEMA, "response schema differs")
    return dict(digest=identify(material), response=SCHEMA, material=material,
                verified=n, verification_ns=elapsed, storage=lib.statistics(), implementation=modules())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("library", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--public", type=Path, action="append", default=[])
    parser.add_argument("--paired", type=Path)
    parser.add_argument("--source", type=Path)
    args = parser.parse_args()
    require(not args.output.exists() and (args.public or args.paired)
            and bool(args.paired) == bool(args.source), "expected fresh output and paired files or public roots")
    logs = []
    start = perf_counter_ns()
    with Library(args.library) as lib:
        before = lib.statistics()
        if args.paired:
            identity = json.loads((args.source/"identity.json").read_bytes())
            games = identity["games"]
            require(len(set(games)) == len(games), "duplicated game")
            for game in games:
                result = paired(lib, args.source, args.paired, game+".jsonl.gz", identity)
                require(result["audit"]["totals"]["actions"] == identity["ordinary_actions"], "incomplete history")
                logs.append(result)
        for public in args.public:
            logs.append(online(lib, public))
        report = summarize(lib)
    report.update(elapsed_ns=perf_counter_ns()-start, initial=before, file_bytes=args.library.stat().st_size,
                  runs=logs, conditions=sum((Counter(row["conditions"]) for row in logs), Counter()))
    args.output.write_text(json.dumps(report, indent=2)+"\n")
    print(json.dumps({k: v for k, v in report.items() if k not in ("runs", "material", "implementation", "initial")}))


if __name__ == "__main__":
    main()
