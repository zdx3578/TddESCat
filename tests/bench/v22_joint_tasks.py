"""Recover pure preimage calls, with all inverse bindings, from an audited public replay."""
import argparse
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path
import sys
from unittest.mock import patch

if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(root), str(root/"python/src")]

from scripts.v22_operational import audit_domain, digest, verify_joint_images
from scripts.v22_projection import Projections
from tests.bench.v22_role_prefix import EXPERIMENT, records, require


def matrices(rows, joint, counts):
    """Keep source indices outside the pure relation and restore even colliding programs."""
    verify_joint_images(rows, joint, counts)
    scopes, writers = defaultdict(list), defaultdict(set)
    for i, (proposal, proof) in enumerate(rows):
        scopes[tuple(t[:3] for t in proof["targets"])].append(i)
        for x, y, _, color in proof["targets"]:
            writers[tuple(proposal["command"]), x, y].add(color)
    work = {}
    for scope, group in scopes.items():
        goals, rivals = defaultdict(list), set()
        for i in group:
            goals[tuple(t[3] for t in rows[i][1]["targets"])].append(i)
            rivals.update(tuple(cmd) for _, cmd in rows[i][1]["negative"])
        for target, owners in goals.items():
            columns = []
            for (x, y, original), value in zip(scope, target, strict=True):
                readings = [3 if writers[tuple(rows[i][0]["command"]), x, y] == {value} else 1 for i in group]
                columns.append(tuple(readings + [3 if original == value else 1]*len(rivals)))
            key = tuple(sorted(dict.fromkeys(columns), key=lambda c: c.count(3)))
            bindings = {column: j for j, column in enumerate(key, 1)}
            work.setdefault(key, []).append(dict(rows=group, owners=owners, rivals=sorted(rivals),
                                                  obligations=[bindings[c] for c in columns]))
    require(len(work) == counts["joint_computations"] and sum(map(len, work.values())) == counts["joint_uses"],
            "lost joint command or occurrence")
    return work


def parent_reference(targets, members):
    """Independent product on original event names and legal commands.

    Keep the support upper bound and overlapping write/hold conflicts separate.
    Positions are one based, first port varying fastest, including all aliases.
    """
    keys = sorted(targets)
    events = {s["supplier"]: {ref for ref, _ in s["sources"]}
              for group in targets.values() for s in group}
    positions = []
    same_command = incompatible = 0
    for i, k in enumerate(keys, 1):
        for j, other in enumerate(keys[i:], i+1):
            for y, second in enumerate(targets[other], 1):
                for x, first in enumerate(targets[k], 1):
                    if first["command"] != second["command"]:
                        continue
                    same_command += 1
                    if len(events[first["supplier"]] & events[second["supplier"]]) < 2:
                        continue
                    positions.append([i, j, x, y])
                    incompatible += any(members[k][p] != members[other][p]
                                        for p in members[k].keys() & members[other].keys())
    return dict(positions=positions, same_command=same_command, incompatible=incompatible)


def parent_packet(game, step, report, checked):
    """Recover simultaneous claims and their *distinct* raw positive events.

    Keep all suppliers, including two claims on the same command or witness.
    Group by full target (changes and holds). This is a replay of the joint
    support question, without asking the solver to issue a new command.
    """
    by_target = defaultdict(list)
    members = {}
    for row in report["offers"]:
        if not row["admitted"]:
            continue
        proof = checked[row["supplier"]]
        atoms = report["programs"][row["program"]-1]["atoms"]
        sources = [atoms[i] for i in proof["positive"]]
        require(len(sources) == row["positive"] and all(a[0] in report["events"] for a in sources),
                "unbound parent projection")
        key = row["target"]
        members[key] = {(x, y): (old, new) for x, y, old, new in proof["targets"]}
        by_target[key].append(dict(supplier=row["supplier"], command=row["command"], sources=sources))
    return dict(game=game, step=step, report=digest(report), targets=by_target,
                reference=parent_reference(by_target, members))


def replay(lines, output, *, parents=None):
    source = EXPERIMENT/"final"
    games = json.loads((source/"summary.json").read_bytes())["captures"]
    totals = Counter()
    for game, checksum in sorted(games.items()):
        events = records(source/"public"/(game+".jsonl.gz"), checksum)
        for issue in events:
            if issue["kind"] == "reset":
                before = next(events)["value"]
                require(next(events)["kind"] == "settlement", "incomplete reset")
                current, known, attempts = None, [], Counter()
                projections = Projections()
                continue
            totals["steps"] += 1
            step = totals["steps"]
            data = json.loads(next(lines))
            require(data["number"] == step and data["game"] == game, "changed history order")
            report = data["report"]
            current = current or f"root-{step}"
            work = {}

            def collect(rows, joint, counts):
                require(not work, "repeated joint dispatch")
                work.update(matrices(rows, joint, counts))

            with patch("scripts.v22_operational.verify_joint_images", collect):
                checked = audit_domain(report, known, before["frame"][-1], data["candidates"], before=current,
                                       menu=before["available_actions"], attempts=attempts)
            projections.verify(report, known, before["frame"][-1], data["projection"])
            require(bool(work) == ("joint" in report), "unseen preimage")
            if parents is not None:
                packet = parent_packet(game, step, report, checked)
                parents.write(json.dumps(packet, separators=(",", ":"))+"\n")
            if work:
                key = digest(report)
                for index, (columns, uses) in enumerate(work.items(), 1):
                    output.write(json.dumps(dict(game=game, number=step, report=key, call=index, columns=columns,
                                                 access=[2]*len(columns[0]), uses=uses), separators=(",", ":"))+"\n")
                    totals.update(calls=1, uses=len(uses), columns=len(columns), commands=len(columns[0]))
            action = issue["value"]["action"]
            result = next(events)["value"]
            if next(events)["value"]["aligned"]:
                totals["eligible"] += 1
                frames = result["frame"]
                known.append(dict(before=current, event=str(step), command=action,
                                  prior=before["frame"][-1], after=frames[-1], frames=frames))
                current = str(step)
                attempts[tuple(action)] += 1
            else:
                current = None
            before = result
        print(game, dict(totals), flush=True)
    require(next(lines, None) is None and totals["steps"] == 1250 and totals["eligible"] == 1235,
            "partial replay")
    return totals


def replay_live(batch, games, output):
    """Re-read sealed dispatches. Keep their original source independently of pure table identity."""
    from hashlib import sha256
    from scripts.v14_public_prefix import ordered_event_paths, read_public_check, read_public_decision_and_prediction
    from scripts.v21_queries import continuous
    from scripts.v22_operational import OperationalAudit

    totals = Counter()
    for game in games:
        state = json.loads((batch/"checks"/game/"status.json").read_bytes())
        require(state["game"] == game and state["status"] == "audited" and not state["receipts"]["partial"]
                and state["receipts"]["actions"] == state["budget"], "unsealed source game")
        public = batch/"captures"/game/game/"public"
        audit, previous, prior = OperationalAudit(), None, None
        step = 0
        for path in ordered_event_paths(public):
            event = json.loads(path.read_bytes())
            encoded = (public/"blobs"/event["response_blob"]).read_bytes()
            require(event["event_id"] == path.stem and sha256(encoded).hexdigest() == event["response_blob"]
                    and event["before_ref"] == previous, "changed public response or order")
            current = json.loads(encoded)
            if event["action"]["id"] == 0:
                audit.reset(prior, current)
            else:
                step += 1
                filename = event["command_ref"]+".json"
                raw = (public/"decisions"/filename).read_bytes()
                require(sha256(raw).hexdigest() == event["dispatch"]["decision_sha256"], "changed dispatch")
                decision, _ = read_public_decision_and_prediction(public, filename, decision_bytes=raw)
                check = read_public_check(public, filename)
                work = {}

                def collect(rows, joint, counts):
                    require(not work, "repeated joint dispatch")
                    work.update(matrices(rows, joint, counts))

                aligned = continuous(event, prior, current)
                with patch("scripts.v22_operational.verify_joint_images", collect):
                    audit.verify(decision, prior, event, current, aligned, check)
                report = decision.get("operational_domain") or {}
                require(bool(work) == ("joint" in report), "unseen live preimage")
                for index, (columns, uses) in enumerate(work.items(), 1):
                    row = dict(game=game, number=step, call=index, report=digest(report), columns=columns,
                               access=[2]*len(columns[0]), uses=uses, event=path.stem,
                               commit=state["commit"], parent=previous, decision=sha256(raw).hexdigest(),
                               receipt=event["response_blob"], prefix=state["receipts"]["last_prefix"])
                    output.write(json.dumps(row, separators=(",", ":"))+"\n")
                    totals.update(calls=1, uses=len(uses), columns=len(columns), commands=len(columns[0]))
                totals.update(steps=1, eligible=int(aligned))
            audit.blobs[path.stem] = event["response_blob"]
            prior, previous = current, path.stem
        require(step == state["budget"], "missing public actions")
        totals.update(games=1)
    return totals


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--live", nargs="+", help="Read these audited games from the specified batch")
    parser.add_argument("--parents", type=Path, help="Export same-prefix, admitted parent projections for replay")
    args = parser.parse_args()
    if args.parents and args.live:
        parser.error("Parent projection requires a complete history replay")
    with gzip.open(args.output, "xt") as log:
        if args.live:
            print(json.dumps(replay_live(args.trace, args.live, log)))
        else:
            with gzip.open(args.trace, "rb") as stream:
                if args.parents:
                    with args.parents.open("x", encoding="utf-8") as parents:
                        print(json.dumps(replay(stream, log, parents=parents)))
                else:
                    print(json.dumps(replay(stream, log)))
