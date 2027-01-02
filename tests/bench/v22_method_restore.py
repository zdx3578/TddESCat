"""Reconstruct an observer from a sealed public prefix, then check every later seal."""
import argparse
import gzip
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter_ns

from scripts.v22_failure_algebra import require
from scripts.v22_meta_native import native
from scripts.v22_meta_session import Session, unpack


class Journal:
    """Only hashes leave the control replay. No result is available to the student."""
    def __init__(self):
        self.rows = []

    def write(self, raw):
        self.rows.append(sha256(raw).hexdigest())


def replay(stream, gate, policy, cut, *, stop=False, expected=None, remove=None):
    start, journal = perf_counter_ns(), Journal()
    require(cut > 0 and not (stop and expected), "bad cut")
    session = Session(gate, journal, live=False, compile_reads=True, incremental=policy, choice="consensus")
    chain = sha256()
    command = prior = state = first = None
    elapsed = 0
    for raw in stream:
        chain.update(raw)
        row = json.loads(raw)
        if row["kind"] == "issue":
            require(prior is not None and command is None and prior == row["prior"]
                    and session.steps+1 == row["step"], "crossed recovery issue")
            command = tuple(row["command"])
            session.issue(command, session.kernel.grid.shape, session.kernel.before)
            if session.steps == cut+1:
                first = dict(command=command, issued=journal.rows[-1])
            continue
        shape, image = unpack(row["frames"][-1])
        if row["kind"] == "reset":
            require(command is None and not row["aligned"], "reset with open issue")
            session.start(shape, image)
        else:
            require(row["kind"] == "receipt" and session.steps == row["step"] and command is not None,
                    "unbound recovery receipt")
            frames = tuple(unpack(f)[1] for f in row["frames"]) if row["aligned"] else (image,)
            session.settle(command, row["aligned"], shape, frames)
            command = None
            if session.steps == cut:
                require(row["aligned"], "cut is not in a paid segment")
                if remove is not None:
                    session.withdraw_support(remove)
                session.history.index.verify()
                state = dict(paid=cut, last=row["event"], receipt=row["transcript"],
                             raw=chain.hexdigest(), reconstructed=session.digest.hexdigest(),
                             removed=remove, records=len(journal.rows))
                elapsed = perf_counter_ns()-start
                if expected is not None:
                    require(state == expected, "changed prefix before reopening")
                if stop:
                    break
        prior = row["event"]
    require(state is not None and (stop or first is not None) and command is None, "short recovery test")
    return dict(prefix=state, prefix_ns=elapsed, first=first, report=session.report(),
                elapsed_ns=perf_counter_ns()-start, records=journal.rows)


def verify(source, gate, cut, remove=None):
    def run(policy, **options):
        with source() as stream:
            return replay(stream, gate, policy, cut, remove=remove, **options)

    reference = run(False)
    prefix = run(True, stop=True)
    resumed = run("witness", expected=prefix["prefix"])
    require(reference["prefix"] == resumed["prefix"] and
            all(reference["report"][k] == v for k, v in resumed["report"].items() if k != "method_policy") and
            reference["records"] == resumed["records"] and
            prefix["records"] == reference["records"][:len(prefix["records"])] and
            resumed["first"] == reference["first"], "recovered observer changed a decision")
    return dict(prefix=resumed["prefix"], first=resumed["first"], summary=resumed["report"],
                records=len(resumed["records"]), reference_ns=reference["elapsed_ns"],
                reopen_ns=resumed["prefix_ns"], restored_ns=resumed["elapsed_ns"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prefix", type=Path)
    parser.add_argument("gap", type=Path)
    parser.add_argument("cut", type=int)
    parser.add_argument("--remove", type=int)
    args = parser.parse_args()
    with native(args.gap) as gate:
        result = verify(lambda: gzip.open(args.prefix), gate, args.cut, args.remove)
        result.update(native=gate.report(), archive=sha256(args.prefix.read_bytes()).hexdigest())
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
