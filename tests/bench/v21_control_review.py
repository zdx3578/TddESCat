"""Reconstruct outcomes from public commitments and complete physical branch ledgers."""

from collections import Counter, defaultdict
from pathlib import Path
import gzip
import json
import time

from tests.bench.v21_control_archive import planned_cost
from tests.bench.v21_control_metrics import Summary, current_counts, old_counts
from tests.bench.v21_control_protocol import (
    Receipt, canonical, digest, documents, require, save, validate_reply,
)
from tests.bench.v21_control_register import open_game, selected_games, verify
from tests.bench.v21_control_replay import discrepancy, offer


def read(path):
    return json.loads(path.read_bytes())


def prefix_windows(frames):
    result = [0]
    for f in frames:
        reply = f.reply
        result.append(result[-1] + len(reply.pixels) // (reply.height * reply.width))
    return result


def verified_result(row, frames, item, command, windows):
    """Recompute costs through the last actual call, also on a shorter mismatched prefix."""
    n = row["at"]
    require(type(n) is int and 0 <= n <= item.index and row["status"] in ("ok", "divergence", "invalid_reply", "sdk_error"),
            "unregistered branch endpoint")
    require(all(type(row[k]) is int and row[k] >= 0 for k in ("wall_ns", "cpu_ns")), "missing branch time")
    failed = row["status"] == "sdk_error"
    if failed:
        require(row["receipt"] is None and row["difference"]["field"] == "sdk" and
                row["difference"]["reason"], "missing SDK failure")
        reply = None
    else:
        reply = Receipt.unpack(row["receipt"])
    require(row["chain"] == (frames[n - 1].chain if n else ""), "wrong matched prefix")
    extra = 0 if failed else len(reply.pixels) // (reply.height * reply.width)
    costs = Counter(sessions=1, matched=n, windows=windows[n] + extra, failed_calls=int(failed))
    if n < item.index:
        if not failed:
            difference = discrepancy(frames[n].reply, reply)
            require(row["status"] == "divergence" and difference is not None and difference == row["difference"],
                    "false divergence")
        current = frames[n]
        costs.update(prefix_receipts=n + 1, ordinary=current.ordinary, isolated=current.isolated,
                     resets=n + 1 - current.ordinary - current.isolated)
    else:
        if not failed:
            require(row["status"] in ("ok", "invalid_reply"), "terminal is not part of the prefix")
            failure = None
            try:
                validate_reply(reply, command)
            except ValueError as error:
                failure = dict(field="reply", reason=str(error))
            require((failure is None) == (row["status"] == "ok") and row["difference"] == failure,
                    "terminal echo or metadata mismatch")
        costs.update(planned_cost(frames, item, 1))
        costs["sessions"] -= 1
    require(Counter(row["costs"]) == costs, "incorrect number of SDK calls")
    return dict(status=row["status"], receipt=reply, costs=costs, difference=row["difference"],
                at=n, wall_ns=row["wall_ns"], cpu_ns=row["cpu_ns"])


def verified_game(folder, game, seal, frames, plan, visit=None):
    start = read(folder / "start.json")
    end = read(folder / "finished.json")
    require(start["game"] == end["game"] == game and start["seal"] == end["seal"] == seal and
            start["started_ns"] == end["started_ns"] <= end["ended_ns"], "wrong replay identity")
    expected = ("branches.jsonl.gz", "progress.jsonl", "start.json")
    fingerprints = {name: digest(folder / name) for name in expected}
    require(fingerprints == end["files"], "damaged physical replay")
    entries = documents(folder / "branches.jsonl.gz")
    totals, outcomes = Counter(), Counter()
    count = 0
    windows = prefix_windows(frames)
    with (folder / "progress.jsonl").open("rb") as journal:
        for item, signed, branches, plan_sha in plan:
            require(canonical(next(entries)) == canonical(offer(item, branches, plan_sha, frames)),
                    "changed branches or original opportunity")
            results = {}
            for command, roles in branches.items():
                count += 1
                row = next(entries)
                before = json.loads(journal.readline())
                after = json.loads(journal.readline())
                require((row["kind"], before["kind"], after["kind"]) == ("result", "start", "end")
                        and before["time_ns"] <= after["time_ns"], "missing physical session record")
                for value in (row, before, after):
                    require(value["session"] == count and value["step"] == item.step and
                            tuple(value["command"]) == command and value["roles"] == roles,
                            "wrong intervention or alias")
                require(row["costs"] == after["costs"] and row["status"] == after["status"],
                        "session log disagrees")
                result = verified_result(row, frames, item, command, windows)
                results[command] = result
                totals.update(result["costs"])
                outcomes[result["status"]] += 1
            if visit is not None:
                visit(item, signed, results, plan_sha)
        require(not journal.read(1) and next(entries, None) is None, "unexpected replay suffix")
    require(totals == Counter(end["counts"]) and count == end["sessions"] and outcomes == Counter(end["outcomes"]),
            "physical accounting mismatch")
    return dict(seal=seal, game=game, attempt=folder.name, finished=digest(folder / "finished.json"),
                sessions=count, costs=totals, outcomes=outcomes)


def previous_cost(folder, selected):
    prior = Counter()
    for attempt in sorted(folder.glob("attempt-*")):
        if attempt.name == selected or not attempt.is_dir():
            continue
        prior["attempts"] += 1
        journal = attempt / "progress.jsonl"
        if not journal.exists():
            prior["no_journal"] += 1
            continue
        open_session = False
        with journal.open("rb") as stream:
            for line in stream:
                if not line.endswith(b"\n"):
                    prior["partial_tail"] += 1
                    break
                item = json.loads(line)
                if item["kind"] == "start":
                    open_session = True
                elif item["kind"] == "end":
                    prior.update(item["costs"])
                    open_session = False
                elif item["kind"] == "error":
                    prior["errors"] += 1
        prior["unfinished_session"] += int(open_session)
    return prior


class Breakdown:
    """Keep physical movements independent of repeated logical roles at one input."""

    def __init__(self, mode, stream):
        self.mode, self.stream = mode, stream
        self.history = Summary()
        self.actual = Summary(active=True)
        self.physical = defaultdict(Counter)
        self.clicks = defaultdict(set)
        self.peak_levels = defaultdict(dict)
        self.first = {}
        for action in range(1, 8):
            self.physical[f"ACTION{action}"] = Counter()

    def observe(self, item, signed, results, plan_sha):
        old = old_counts(item)
        self.history.observe(item, old)
        physical = {}
        values = current_counts(item, signed, results, self.mode, physical=physical)
        self.actual.observe(item, values, signed)
        rows = []
        for command, result in results.items():
            label = f"ACTION{command[0]}"
            reply = result["receipt"]
            state = result["status"]
            stats = Counter(branches=1, wall_ns=result["wall_ns"], cpu_ns=result["cpu_ns"])
            stats[state] += 1
            if command[0] == 6:
                self.clicks[item.capture].add(command[1:])
            original = item.receipt if command == item.action else item.rival if command == item.baseline else None
            if state == "ok":
                stats.update(physical[command])
                peaks = self.peak_levels[item.capture]
                for role, active in (("old", command == item.action), ("baseline", command == item.baseline),
                                     ("selected", command == signed.selected), ("any_branch", True)):
                    if active:
                        peaks[role] = max(peaks.get(role, 0), reply.state[1])
                if original is not None and reply != original:
                    self.first.setdefault("changed_reference", dict(capture=item.capture, step=item.step,
                                          command=command, difference=discrepancy(original, reply)))
            else:
                self.first.setdefault(state, dict(capture=item.capture, step=item.step, command=command,
                                                  at=result["at"], difference=result["difference"]))
            self.physical[label].update(stats)
            rows.append(dict(command=command, counts=stats, state=reply.state if reply else None, at=result["at"],
                             difference=result["difference"]))
        row = dict(capture=item.capture, step=item.step, action=item.action, baseline=item.baseline,
                   selected=signed.selected, reason=signed.reason, plan=plan_sha, old=old, measured=values, rows=rows)
        self.stream.write(canonical(row) + b"\n")


def audit(root, seal, joint, output, names):
    record = verify(root, seal, joint)
    games = selected_games(record, names)
    joint = joint or Path(record["joint"])
    output.mkdir(parents=True, exist_ok=False)
    trajectory = output / "audit.jsonl.gz"
    prior, total, planned = Counter(), Counter(), Counter()
    receipts = {}
    with gzip.open(trajectory, "xb", compresslevel=3) as stream:
        detail = Breakdown(record["mode"], stream)
        for game in games:
            frames, plan = open_game(root, record, joint, game)
            folder = root / "games" / game
            pointer = read(folder / "complete.json")
            require(Path(pointer["attempt"]).name == pointer["attempt"] and pointer["attempt"].startswith("attempt-"),
                    "invalid completed attempt")
            finished = [d.name for d in folder.glob("attempt-*") if (d / "finished.json").is_file()]
            require(finished == [pointer["attempt"]], "ambiguous completed shard")
            current = verified_game(folder / pointer["attempt"], game, seal, frames, plan, detail.observe)
            require(canonical(current) == canonical(pointer), "unverified completed replay")
            receipts[game] = current
            total.update(current["costs"])
            planned.update(record["details"][game]["planned"])
            prior.update(previous_cost(folder, current["attempt"]))
            print("audited", game, current["sessions"], flush=True)
    current, old = detail.actual.report(), detail.history.report()
    require(sum(c["branches"] for c in detail.physical.values()) == total["sessions"] == planned["sessions"] and
            current["totals"]["opportunities"] == len(games) * record["budget"] and
            current["totals"]["fixed"] == old["totals"]["comparable"], "opportunity accounting mismatch")
    complete = games == record["games"]
    if complete:
        require(canonical(old) == canonical(read(root / "history.json")), "old denominator changed")
    ready = complete and not any(current["totals"].get(k) for k in ("invalid_reply", "reference_changed", "divergence", "sdk_error"))
    result = dict(seal=seal, mode=record["mode"], complete=complete, games=receipts, reference=old,
                  measured=current, first_disagreement=detail.first, by_physical_action=detail.physical,
                  peak_levels=detail.peak_levels, distinct_clicks={k: len(s) for k, s in detail.clicks.items()},
                  audit_sha256=digest(trajectory),
                  physical=total, planned=planned, previous_lower_bound=prior, reference_reproduced=ready,
                  gates=current["gates"] if ready else None, end_ns=time.time_ns())
    require(verify(root, seal, joint) == record, "changed control source")
    save(output / "control.json", result)
    print("reviewed", int(complete), int(ready), total, current["rates"], flush=True)
    return result
