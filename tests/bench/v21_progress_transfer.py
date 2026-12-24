"""Replay compressed public command chains from new sessions without their old prefixes.

Each chain is issued three times. Each single deletion and each legal sampled
substitution is issued twice. Counts refer to distinct interventions. Replays
of a deterministic SDK are checks of reproducibility, not independent games.
"""
import argparse
from collections import Counter, defaultdict
import gzip
from importlib.metadata import version
import json
import logging
from pathlib import Path
import sys
import tomllib

from arc_agi import Arcade, OperationMode

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/bench"))
from v21_progress_causes import digest, fingerprint
from v21_adjacent_interventions import archive, issue, load, public_data, require, unpack


def sources(directory, summary):
    path = directory / "trials.jsonl.gz"
    require(digest(path) == summary["ledger_sha256"], "cause log changed")
    position = 0
    with gzip.open(path) as stream:
        for item in map(json.loads, stream):
            if item["kind"] == "goal":
                goal, records = item, []
            elif item["kind"] == "confirmed_receipt":
                records.append(item)
            elif item["kind"] == "result":
                del item["kind"], item["time_ns"]
                require(item == summary["results"][position] and all(
                    item[key] == goal[key] for key in ("game", "step", "level")), "chain identity")
                position += 1
                if item.get("confirmed"):
                    require([row["action"] for row in records] == item["actions"] and
                            [row["step"] for row in records] == item["final_steps"] and
                            all(row["trial"] == item["confirmation_trial"] for row in records), "chain receipts")
                    anchors = [fingerprint(row["header"], unpack(dict(**row["header"], frame=row["frame"]))[1])
                               for row in records]
                    yield item, goal["actions"], anchors
    require(position == len(summary["results"]), "incomplete source ledger")


def alternatives(action, menu, history):
    # These locations are probes drawn from an already archived successful
    # episode. They are never imported as hints into the live policy.
    candidates = {}
    for code in menu:
        if code != 6:
            candidates[(code, -1, -1)] = "undo" if code == 7 else "discrete"
    if 6 in menu:
        for other in history:
            if other[0] == 6:
                candidates[tuple(other)] = "historical_click"
        if action[0] == 6:
            for horizontal, vertical in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                column, row = action[1] + horizontal, action[2] + vertical
                if 0 <= column < 64 and 0 <= row < 64:
                    candidates[(6, column, row)] = "neighbor_click"
    candidates.pop(tuple(action), None)
    return sorted(candidates.items())


class PublicRuns:
    """Store each distinct public reply once and retain trial order by index."""
    def __init__(self, arcade, ledger):
        self.arcade = arcade
        self.ledger = ledger
        self.index = {}
        self.menus = {}
        self.screens = {}
        self.costs = Counter()

    def store(self, header, images):
        mark = fingerprint(header, images)
        if mark not in self.index:
            self.index[mark] = len(self.index)
            self.menus[mark] = header["available_actions"]
            self.screens[mark] = fingerprint({}, images)
            archive(self.ledger, "receipt", index=self.index[mark], header=header,
                    sha256=mark.hex(), frame=images.tolist())
        return mark

    def run(self, game, level, actions, variant, reference=(), common=0):
        self.costs["sessions"] += 1
        serial = self.costs["sessions"]
        archive(self.ledger, "commit", serial=serial, game=game, level=level,
                actions=actions, variant=variant, prefix_receipts=common)
        trace = []
        status, reason, peak, matched = "below", None, 0, 0
        try:
            self.costs["sdk_resets"] += 1
            environment = self.arcade.make(game)
            require(environment is not None, "missing session")
            for position in range(len(actions)+1):
                if position == 0:
                    header, images = public_data(environment.observation_space)
                else:
                    command = actions[position-1]
                    if command[0] not in header["available_actions"]:
                        status, reason = "boundary", "command unavailable"
                        break
                    header, images = issue(environment, command, self.costs, "sdk")
                mark = self.store(header, images)
                trace.append(mark)
                self.costs["public_frames"] += len(images)
                if position < common:
                    if reference[position] != mark:
                        status, reason = "divergence", "different prefix"
                        break
                    self.costs["prefix_frames"] += len(images)
                    self.costs["prefix_receipts"] += 1
                    matched += 1
                peak = max(peak, header["levels_completed"])
                if peak >= level:
                    status = "reached" if position else "already_reached"
                    break
                if (position and header["full_reset"]) or header["state"] != "NOT_FINISHED":
                    status, reason = "boundary", header["state"]
                    break
        except Exception as error:
            status, reason = "failure", str(error)
        if matched < common and status != "failure":
            status = "divergence"
        archive(self.ledger, "outcome", serial=serial, status=status, peak=peak, matched=matched,
                reason=reason, receipt_indices=[self.index[mark] for mark in trace])
        return status, trace


def assess(runner, case, history, archived):
    game, level, chain = case["game"], case["level"], case["actions"]
    identity = dict(game=game, step=case["step"], target=level, length=len(chain),
                    old_prefix_receipts=case["fixed_prefix_receipts"])
    archive(runner.ledger, "chain", **identity, actions=chain)
    original = runner.run(game, level, chain, "fresh")
    status, trace = original
    repeated = runner.run(game, level, chain, "repeat")
    counts = Counter()
    families = defaultdict(Counter)
    steps = []
    for offset, action in enumerate(chain):
        record = dict(position=offset+1, action=action)
        steps.append(record)
        if offset+1 >= len(trace):
            record["unavailable"] = True
            counts["unavailable_positions"] += 1
            continue
        menu = runner.menus[trace[offset]]
        variants = alternatives(action, menu, history)
        if 6 in menu and not any(command[0] == 6 for command, _ in variants):
            counts["unprobed_click_positions"] += 1
        retained = Counter()
        for alternate, family in [(None, "delete"), *variants]:
            commands = chain[:offset] + ([] if alternate is None else [list(alternate)]) + chain[offset+1:]
            variant = dict(position=offset+1, family=family, substitute=alternate)
            first, second = [runner.run(game, level, commands, variant, trace, offset+1) for _ in range(2)]
            category = first[0] if first == second else "unstable"
            purpose = "delete" if alternate is None else "replace"
            counts[purpose] += 1
            counts[purpose+"_"+category] += 1
            families[family][category] += 1
            if alternate is None:
                record["delete"] = category
            else:
                retained[category] += 1
                if category == "reached":
                    identical = (runner.screens[first[1][offset+1]] == runner.screens[trace[offset+1]])
                    counts["successful_same_frames" if identical else "successful_other_frames"] += 1
                    record.setdefault("successful", []).append(dict(action=alternate, same_frames=identical))
        record["replacements"] = dict(retained)
        if retained["reached"]:
            counts["positions_with_substitute"] += 1
        elif retained and retained["below"] == sum(retained.values()):
            counts["positions_all_tested_below"] += 1
    closing = runner.run(game, level, chain, "closing")
    stable = original == repeated == closing and status in ("reached", "below")
    successful = int(status == "reached") + int(repeated[0] == "reached") + int(closing[0] == "reached")
    counts.update(chains=1, fresh_attempts=3, fresh_reached=successful,
                  stable_success=int(stable and status == "reached"),
                  stable_below=int(stable and status == "below"),
                  exactly_as_archived=int(trace[1:] == archived),
                  fresh_single_irreducible=int(stable and status == "reached" and
                                               counts["delete_below"] == len(chain)))
    result = dict(**identity, counts=counts, families=families, steps=steps,
                  statuses=[status, repeated[0], closing[0]], stable=stable)
    archive(runner.ledger, "result", **result)
    print(game, level, result["statuses"], counts["replace_reached"], counts["replace"], flush=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("causes", type=Path)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    summary = load(args.causes / "summary.json")
    require(set(summary["inputs"]) == set(tomllib.loads(
        (ROOT / "config/acceptance/arc_public25.toml").read_text())["game_ids"]), "wrong public suite")
    require(digest(args.bundle / "offline_public_games_manifest.json") == summary["catalog_sha256"] ==
            load(ROOT / "config/official-public25-sources.json")["catalog_sha256"], "wrong public catalog")
    require({name: version(name) for name in summary["sdk"]} == summary["sdk"], "SDK mismatch")
    args.output.mkdir(parents=True, exist_ok=False)
    arcade = Arcade(operation_mode=OperationMode.OFFLINE, environments_dir=str(args.bundle / "environment_files"),
                    recordings_dir=str(args.output / "sdk"), logger=logging.getLogger("transfer"))
    require(arcade.operation_mode == OperationMode.OFFLINE, "offline public SDK required")
    path = args.output / "transfers.jsonl.gz"
    totals = Counter()
    families = defaultdict(Counter)
    with gzip.open(path, "xt", encoding="utf-8", compresslevel=6) as ledger:
        runner = PublicRuns(arcade, ledger)
        results = [assess(runner, *source) for source in sources(args.causes, summary)]
    for result in results:
        totals.update(result["counts"])
        for name, counts in result["families"].items():
            families[name].update(counts)
    require(runner.costs["sessions"] == 3*len(results)+2*(totals["delete"]+totals["replace"]), "unmatched sessions")
    report = dict(causes_sha256=digest(args.causes / "summary.json"), transfers_sha256=digest(path),
                  sdk=summary["sdk"], catalog_sha256=summary["catalog_sha256"],
                  unconfirmed_source=len(summary["results"])-len(results), counts=totals,
                  families=families, costs=runner.costs, results=results)
    (args.output / "summary.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(dict(counts=totals, families=families, costs=runner.costs)))


if __name__ == "__main__":
    main()
