"""Measure the public live loop, then physically replay the exact same commands."""
import argparse
from collections import Counter
from contextlib import contextmanager
import csv
from hashlib import sha256
import json
import logging
from math import ceil
from pathlib import Path
import sys
from time import perf_counter_ns

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import v21_adjacent_games as live
from v21_adjacent_interventions import load, observations, replay, require


def distribution(values):
    ordered = sorted(values)
    size = len(ordered)
    return dict(count=size, seconds=sum(ordered) / 1e9, mean_ms=sum(ordered) / size / 1e6,
                median_ms=(ordered[(size - 1) // 2] + ordered[size // 2]) / 2e6,
                p95_ms=ordered[ceil(size * .95) - 1] / 1e6, max_ms=ordered[-1] / 1e6)


@contextmanager
def measurements(rows):
    """Delegate all operations. No direct inspection of SDK internals or future frames."""
    original = {key: getattr(live, key) for key in ("Arcade", "choose", "exchange", "append", "observation")}
    current = None

    def measure(phase, function, *args, **kwargs):
        started = perf_counter_ns()
        result = function(*args, **kwargs)
        elapsed = perf_counter_ns() - started
        if current is not None:
            require(phase not in current, "duplicate timed stage")
            current[phase] = elapsed
        return result

    class PublicSession:
        def __init__(self, session):
            self.session = session

        @property
        def observation_space(self):
            return self.session.observation_space

        def reset(self):
            return self.session.reset()

        def step(self, *args, **kwargs):
            return measure("sdk_step", self.session.step, *args, **kwargs)

    class MeasuredArcade(original["Arcade"]):
        def make(self, *args, **kwargs):
            session = super().make(*args, **kwargs)
            require(session is not None, "missing official game")
            return PublicSession(session)

    def choose(*args):
        nonlocal current
        require(current is None, "overlapping decision")
        current = dict(start=perf_counter_ns())
        return original["choose"](*args)

    def exchange(worker, message):
        return measure(message.partition(" ")[0], original["exchange"], worker, message)

    def append(stream, kind, number, value):
        return measure(kind, original["append"], stream, kind, number, value)

    def observation(worker, response, number, previous, command, stream):
        nonlocal current
        result = original["observation"](worker, response, number, previous, command, stream)
        ended = perf_counter_ns()
        if command[0]:
            duration = ended - current.pop("start")
            require(set(current) == {"choose", "dispatch", "sdk_step", "receipt", "observe", "settlement"},
                    "missing measured stage")
            current["other"] = duration - sum(current.values())
            require(current["other"] >= 0, "overlapping measurements")
            rows.append(dict(sequence=len(rows) + 1, step=number, action=command[0], **current, cycle=duration))
            current = None
        return result

    live.Arcade, live.choose, live.exchange = MeasuredArcade, choose, exchange
    live.append, live.observation = append, observation
    try:
        yield
        require(current is None, "unsettled command")
    finally:
        for key, value in original.items():
            setattr(live, key, value)


def compare_replay(output, bundle, identity, summary):
    started = perf_counter_ns()
    arcade = live.Arcade(operation_mode=live.OperationMode.OFFLINE,
                         environments_dir=str(bundle / "environment_files"),
                         recordings_dir=str(output / "replay-sdk"), logger=logging.getLogger("timing"))
    require(arcade.operation_mode == live.OperationMode.OFFLINE, "offline required")
    costs, durations = Counter(), {}
    for game in identity["games"]:
        rows = observations(output / f"{game}.jsonl.gz")
        before = perf_counter_ns()
        _, matched, mismatch = replay(arcade, game, rows, len(rows), "fixed", costs)
        durations[game] = perf_counter_ns() - before
        require(mismatch is None and matched == len(rows), "prefix mismatch")
    wall = perf_counter_ns() - started
    require(costs["fixed_actions"] == summary["issued"] and costs["fixed_resets"] == summary["resets"],
            "command count mismatch")
    return dict(costs=dict(costs), wall_seconds=wall / 1e9, execution_seconds=sum(durations.values()) / 1e9,
                duration_ns=durations)


def main():
    parser = argparse.ArgumentParser(description=__doc__, add_help=False)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--bundle", type=Path, required=True)
    args, _ = parser.parse_known_args()
    rows = []
    with measurements(rows):
        started = perf_counter_ns()
        status = live.main()
        elapsed = perf_counter_ns() - started
    output = args.output.resolve()
    summary = load(output / "summary.json")
    require(status == 0 and summary["complete"] == 25 and len(rows) == summary["issued"], "broken run")
    identity = load(output / "identity.json")
    table = output / "action-timing-ns.csv"
    with table.open("x", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    phases = {key: distribution([row[key] for row in rows]) for key in list(rows[0])[3:]}
    native = (output / "native.txt").read_text().splitlines()
    result = dict(identity=identity, native=native, summary=summary,
                  tool_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                  csv_sha256=sha256(table.read_bytes()).hexdigest(),
                  live_seconds=elapsed / 1e9, phases=phases,
                  fixed=compare_replay(output, args.bundle.resolve(), identity, summary))
    live.save(output / "action-timing.json", result)
    print(json.dumps({key: result[key] for key in ("live_seconds", "phases", "fixed", "native")}, indent=2))


if __name__ == "__main__":
    main()
