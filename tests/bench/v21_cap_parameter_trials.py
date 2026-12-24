"""Single-parameter substitutions from the actual prior menu of unchanged actions."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import gzip
from hashlib import sha256
from importlib.metadata import version
import json
import logging
from pathlib import Path
import sys
import tomllib

from arc_agi import Arcade, OperationMode

sys.path.insert(0, str(Path.cwd() / "scripts"))
from v21_adjacent_interventions import archive, issue, load, observations, outcome, replay, require


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def nearest(command, menu):
    candidates = []
    for position, other in enumerate(menu):
        if other[0] != command[0]:
            continue
        changed = [index for index in range(1, len(command)) if other[index] != command[index]]
        if len(changed) == 1:
            field = changed[0]
            if min(command[field], other[field]) >= 0:
                candidates.append((abs(command[field] - other[field]), position, field))
    if not candidates:
        return None
    distance, position, field = min(candidates)
    ties = sum(item[0] == distance for item in candidates)
    return dict(alternative=menu[position], distance=distance, field=field, ties=ties)


def plans(source, counts):
    # No settlement fields or post-action pictures are used to select a pair.
    with gzip.open(source) as ledger:
        for line in ledger:
            entry = json.loads(line)
            if entry["kind"] != "dispatch":
                continue
            counts["issued"] += 1
            dispatch = entry["value"]
            command = dispatch["action"]
            if not any(field >= 0 for field in command[1:]):
                continue
            counts["parameterized"] += 1
            route = dispatch["route"]
            menu = route["commands"]
            require(command == route["proposal"] == dispatch["forecast"]["command"]
                    and menu[0] == route["baseline"] and command in menu
                    and route["changed"] == (command != menu[0]), "unbound menu")
            if route["changed"]:
                counts["changed_command"] += 1
                continue
            targets = [edit for edit in dispatch["forecast"]["edits"] if edit[0] == 0]
            if not targets:
                counts["empty_target"] += 1
                continue
            require(len({tuple(edit[1:3]) for edit in targets}) == len(targets), "target collision")
            counts["nonempty"] += 1
            match = nearest(command, menu)
            if match:
                counts["paired"] += 1
                counts["ties"] += match["ties"] > 1
            else:
                counts["missing"] += 1
            yield dict(step=entry["number"], selected=command, targets=targets, match=match)


def hit_indices(images, targets):
    return {index for index, (_, column, row, _, after) in enumerate(targets)
            if images[-1, row, column] == after}


def summarize(summary, targets, selected, alternative):
    total = len(targets)
    summary["comparable"] += 1
    summary["target_cells"] += total
    for side, hits in (("selected", selected), ("alternative", alternative)):
        size = len(hits)
        kind = "full" if size == total else "partial" if size else "zero"
        summary[side + "_" + kind] += 1
        summary[side + "_cells"] += size
        if kind == "partial":
            summary[side + "_partial_hits"] += size
            summary[side + "_partial_targets"] += total
    summary["selected_only_cells"] += len(selected - alternative)
    summary["alternative_only_cells"] += len(alternative - selected)
    summary["both_cells"] += len(selected & alternative)
    summary["neither_cells"] += total - len(selected | alternative)
    if len(selected) == total:
        status = "both" if len(alternative) == total else "selected_only"
    else:
        status = "alternative_only" if len(alternative) == total else "neither"
    summary[status] += 1
    return status


def run_game(task):
    game, capture, prior, verified, output, bundle = task
    name = game + ".jsonl.gz"
    source, reference = capture / name, prior / name
    require(digest(source) == verified["source_sha256"] and digest(reference) == verified["ledger_sha256"],
            "changed public replay")
    with gzip.open(reference) as records:
        start, checked = json.loads(next(records)), json.loads(next(records))
    require(start["kind"] == "start" and start["game"] == game
            and start["source_sha256"] == verified["source_sha256"]
            and checked["kind"] == "selected" and checked["mismatch"] is None
            and checked["expected"] == checked["matched"] == verified["expected"] == verified["matched"],
            "selected-side replay missing")
    summary, costs = Counter(), Counter()
    cases = list(plans(source, summary))
    if not cases:
        return game, dict(counts=summary, costs=costs)
    rows = observations(source)
    require(len(rows) == checked["matched"], "truncated source")
    index = {row["number"]: position for position, row in enumerate(rows) if row["action"][0]}
    arcade = Arcade(operation_mode=OperationMode.OFFLINE, environments_dir=str(bundle / "environment_files"),
                    recordings_dir=str(output / "sdk" / game), logger=logging.getLogger("parameter"))
    require(arcade.operation_mode == OperationMode.OFFLINE, "offline SDK required")
    path = output / name
    with gzip.open(path, "xt", encoding="utf-8", compresslevel=3) as ledger:
        archive(ledger, "start", game=game, source_sha256=verified["source_sha256"],
                replay_sha256=verified["ledger_sha256"], selected_matched=checked["matched"])
        for case in cases:
            step, targets, match = case["step"], case["targets"], case["match"]
            position = index[step]
            prior_row, original = rows[position - 1], rows[position]
            require(original["action"] == case["selected"] and all(
                prior_row["images"][-1, row, column] == before != after
                for _, column, row, before, after in targets), "unbound preimage")
            archive(ledger, "commit", **case, prefix_receipts=position)
            held = outcome(prior_row, case["selected"], original["header"], original["images"], targets)
            if not match:
                summary["missing_cells"] += len(targets)
                if held is not None:
                    summary["missing_selected_hits"] += held
                    summary["missing_selected_full"] += held == len(targets)
                else:
                    summary["missing_selected_boundary"] += 1
                archive(ledger, "missing", step=step, selected_hits=held)
                continue
            env, matched, mismatch = replay(arcade, game, rows, position, "alternative", costs)
            if mismatch is not None:
                summary["divergence"] += 1
                archive(ledger, "divergence", step=step, matched=matched, mismatch=mismatch)
                continue
            alternative = match["alternative"]
            header, images = issue(env, alternative, costs, "alternative")
            alternate = outcome(prior_row, alternative, header, images, targets)
            if held is None or alternate is None:
                status = "boundary"
                summary[status] += 1
            else:
                selected = hit_indices(original["images"], targets)
                substituted = hit_indices(images, targets)
                require(len(selected) == held and len(substituted) == alternate, "inconsistent target counts")
                status = summarize(summary, targets, selected, substituted)
            archive(ledger, "receipt", step=step, command=alternative, matched=matched, header=header,
                    frame=images.tolist(), selected_hits=held, alternative_hits=alternate, status=status)
    return game, dict(counts=summary, costs=costs, sha256=digest(path))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("capture", "verified", "bundle", "output"):
        parser.add_argument("--" + key, type=Path, required=True)
    args = parser.parse_args()
    identity = load(args.capture / "identity.json")
    verification = load(args.verified / "summary.json")
    games = identity["games"]
    config = Path("config/acceptance/arc_public25.toml")
    require(identity == verification["identity"] and games == tomllib.loads(config.read_text())["game_ids"]
            and len(set(games)) == 25, "wrong public suite")
    require(digest(args.bundle / "offline_public_games_manifest.json") == identity["catalog_sha256"]
            and {key: version(key) for key in identity["sdk"]} == identity["sdk"], "SDK or catalog mismatch")
    args.output.mkdir(exist_ok=False)
    tasks = [(game, args.capture, args.verified, verification["games"][game], args.output, args.bundle)
             for game in games]
    with ProcessPoolExecutor(max_workers=6) as pool:
        details = dict(pool.map(run_game, tasks))
    counts = sum((row["counts"] for row in details.values()), Counter())
    costs = sum((row["costs"] for row in details.values()), Counter())
    require(counts["issued"] == len(games) * identity["ordinary_actions"]
            and counts["parameterized"] == counts["nonempty"] + counts["empty_target"] + counts["changed_command"]
            and counts["nonempty"] == counts["missing"] + counts["paired"]
            and counts["paired"] == counts["comparable"] + counts["boundary"] + counts["divergence"]
            and counts["comparable"] == sum(counts[key] for key in ("selected_only", "alternative_only", "both", "neither"))
            and counts["target_cells"] == sum(counts[key + "_cells"] for key in
                                             ("selected_only", "alternative_only", "both", "neither")), "incomplete accounting")
    summary = dict(counts=counts, costs=costs, games=details, selected_verification=digest(args.verified / "summary.json"))
    (args.output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(counts, costs)


if __name__ == "__main__":
    main()
