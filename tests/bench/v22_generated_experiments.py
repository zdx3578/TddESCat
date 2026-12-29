"""Measure changed experiments and replay every observed first-use suffix.

Only the first command varies. The subsequent recorded commands are a fixed
test sequence, not predictions of future choices by a different controller.
All pair and continuation requests are committed before any new SDK result.
"""
import argparse
from contextlib import ExitStack
import gzip
import json
from pathlib import Path
import sys
import tomllib

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT/"python/src"), str(ROOT/"scripts")]
from scripts.v21_collect import plan, save  # noqa: E402
from scripts.v22_forks import capture_arm, file_digest, official, read, read_arm  # noqa: E402
from scripts.v22_generated_forks import review, run, statistics  # noqa: E402
from scripts.v22_generated_routes import frozen_effects, use_key  # noqa: E402
from scripts.v22_operational import require  # noqa: E402
from tests.bench.v21_quotient_live import verify_bundle  # noqa: E402
from tests.bench.v22_generated_partial import authenticate  # noqa: E402
from tests.bench.v22_generated_prefix import raw_samples  # noqa: E402


def select(plans):
    return [p for p in plans if p["served"] and p["mode"] == "changed" and p["kind"] == "experiment"]


def payoff(prior, current, observed, event, key):
    require(observed, "missing successor members")
    first = sum(v != prior["value"] for v in observed)
    last = sum(v != current["value"] for v in observed)
    return dict(key=key, opened=prior["opened"], event=event, old=prior["value"], current=current["value"],
                prior=first, actual=last, avoided=first-last, program=prior["program"], current_program=current["id"])


def contrast(selected, alternative):
    if selected is None or alternative is None:
        return None
    require(selected["members"] == alternative["members"], "reduced joint membership")
    common = selected["matched"] and alternative["matched"]
    return dict(fewer_errors=alternative["errors"]-selected["errors"] if common else None,
                extra_progress=selected["progress"]-alternative["progress"],
                outside_saved=alternative["outside"]-selected["outside"])


def image(history, i):
    return np.asarray(history[i]["response"]["frame"][-1], dtype=np.uint8)


def study(seed):
    """Rebuild predictions and find the first actual use of the identical input key.

    Restrict this diagnosis to single-episode endpoint histories with no lost
    evidence. A suffix disagreement fails closed instead of silently rebasing.
    """
    history = seed["history"]
    authenticate(seed, len(history)-1)
    issued = {r["event"]: r for r in seed["issued"]}
    plans = {p["id"]: p for p in seed["plans"]}
    require(len(issued) == len(seed["issued"]), "repeated event")
    samples = raw_samples(history)
    start = 0
    records, pending = [], {}
    for i, receipt in enumerate(history[1:], 1):
        event = receipt["event"]
        command = list(receipt["action"])
        if command[0] == 7:
            require(event not in issued and not pending, "unaccounted isolated observation")
            start = i
            continue
        row = issued[event]
        require(row["selected"] == command and row["boundary"] == "continuous", "not a continuous study window")
        opening = row["served"] and row["kind"] == "experiment"
        eligible = {key: r for key, r in pending.items() if r["command"] == command}
        if opening or eligible:
            tables = frozen_effects(samples[start:i-1], image(history, i-1), command)
        uses = []
        for effect in tables.values() if eligible else ():
            key = use_key(command, effect)
            if key not in eligible:
                continue
            r = pending.pop(key)
            actual = image(history, i)
            observed = [int(actual[y, x]) for x, y in effect["members"]]
            result = payoff(r, effect, observed, event, key)
            uses.append(result)
            r.update(closed=i, payoff=result, status="used")
        unavailable = [k for k, r in pending.items() if r["command"][0] not in receipt["response"]["available_actions"]]
        for k in unavailable:
            pending.pop(k).update(closed=i, status="unavailable")
        require(row["closed"] == len(uses)+len(unavailable) and row["reused"] == len(uses)
                and row["avoided"] == sum(x["avoided"] for x in uses), "different same-key settlement")
        require(row["evidence"]["reused"] == (min(uses, key=lambda u: u["key"]) if uses else None),
                "unbound reuse attribution")
        if opening:
            p = plans[row["pair"]]
            require(p["step"] == i and p["generated_arm"] == "selected" and p["served"]
                    and p["kind"] == "experiment", "missing payment or projected endpoint")
            proposal = row["evidence"]["proposal"]
            e = tables[proposal["program"]]
            members = {tuple(site) for site in e["members"]}
            guards = sorted({tuple(g) for g in e["guards"] if tuple(g[:2]) not in members})
            require(e["phase"] == 0 and e["members"] == [g[:2] for g in p["goals"]]
                    and all(g[3] == e["value"] for g in p["goals"]) and e["rivals"]
                    and guards == list(map(tuple, p["holds"])) and set(e["sources"]) <= set(proposal["sources"]),
                    "unverified first effect or incomplete protection")
            key = use_key(command, e)
            require(key not in pending, "duplicate unclosed observation")
            counts = [len(entry["sources"]) for entry in e["evidence"]]
            n = sum(counts)
            gain = len(members)*(n-max(counts))/n if n == len(e["sources"]) else None
            r = dict(step=i, start=start, opened=event, program=e["id"], command=command, key=key,
                     value=e["value"], mode=p["mode"], pair=p["id"], members=e["members"],
                     guards=e["guards"], evidence=e["evidence"], potential=gain,
                     status="pending", payoff=None, closed=None)
            pending[key] = r
            records.append(r)
        require(len(pending) == row["pending"], "missing outstanding use")
    return dict(game=seed["game"], steps=len(history)-1, prefix=seed["prefix"],
                plans=select(seed["plans"]), records=records)


def follow_measurement(history, record):
    """Use the same identity before considering either branch's terminal colours."""
    start, first, final = record["start"], record["step"], record["closed"]
    before, current, actual = (image(history, k) for k in (first-1, final-1, final))
    command = list(history[final]["action"])
    samples = raw_samples(history[start:final])
    projections = frozen_effects(samples, current, command)
    matches = [e for e in projections.values() if use_key(command, e) == record["key"]]
    require(len(matches) <= 1, "ambiguous continuation")
    effect = matches[0] if matches else None
    members = record["members"]
    observed = [int(actual[y, x]) for x, y in members]
    difference = before != actual
    for x, y in members:
        difference[y, x] = False
    return dict(members=len(members), matched=effect is not None,
                prediction=None if effect is None else effect["value"],
                program=None if effect is None else effect["id"], observed=observed,
                prior_errors=sum(v != record["value"] for v in observed),
                errors=None if effect is None else sum(v != effect["value"] for v in observed),
                guards_missing=[g for g in record["guards"] if current[g[1], g[0]] != g[2]],
                outside=int(difference.sum()), progress=history[final]["response"]["levels_completed"]
                - history[first-1]["response"]["levels_completed"])


def continuation(folder, seed, row, p, index, identities, seal, bundle=None, *, inputs=None):
    """Each new prefix uses a separate scorecard. Submitted commands are frozen."""
    game, history = seed["game"], seed["history"]
    root = folder/game/"generated"
    if inputs is None:
        tag = file_digest(root/"scheduled.json")
        inputs = {key: (root/key/(str(index)+".jsonl.gz"), tag) for key in ("selected", "alternative")}
    first, last = row["step"], row["closed"]
    evidence, outcomes = {}, {}
    with ExitStack() as stack:
        sub = folder/game/("reuse-"+str(first))
        if bundle is not None:
            sub.mkdir()
            endpoint = stack.enter_context(official(bundle, sub))
        for label in ("selected", "alternative"):
            original, after = read_arm(game, history[:first], p[label], *inputs[label])
            evidence[label] = [original]
            outcomes[label] = None
            if original["status"] != "aligned":
                continue
            branch = history[:first]+[dict(action=tuple(p[label]), response=after, event="branch-"+str(first))]
            for j in range(first+1, last+1):
                cmd = history[j]["action"]
                if cmd[0] not in branch[-1]["response"]["available_actions"]:
                    evidence[label].append(dict(status="unavailable", step=j))
                    break
                # The selected trajectory is already independently sealed. An
                # alternative prefix may advance only via its own witnessed reply.
                if label == "selected" and j < last:
                    branch.append(history[j])
                    continue
                wire = sub/(label+"-"+str(j)+".jsonl.gz")
                require(file_digest(folder/"commit.json") == seal, "changed follow-up commands")
                if bundle is not None:
                    capture_arm(endpoint, game, branch, cmd, wire, seal)
                arm, reply = read_arm(game, branch, cmd, wire, seal)
                evidence[label].append(arm)
                for field in ("guid", "card"):
                    tag = field, arm[field]
                    require(tag[1] and tag not in identities, "repeated physical arm")
                    identities.add(tag)
                if arm["status"] != "aligned":
                    break
                require(label != "selected" or reply == history[j]["response"], "original successor failed to repeat")
                branch.append(dict(action=cmd, response=reply, event="branch-"+str(j)))
            else:
                result = follow_measurement(branch, row)
                if label == "selected":
                    prior = row["payoff"]
                    require(result["matched"] and result["program"] == prior["current_program"]
                            and result["errors"] == prior["actual"] and result["prior_errors"] == prior["prior"],
                            "wrong actual first use")
                outcomes[label] = result
    return dict(step=first, reuse=last, arms=evidence, measurements=outcomes,
                differences=contrast(outcomes["selected"], outcomes["alternative"]))


def trial(sources, folder, *, collect):
    games, selections, evidence = [], [], set()
    for source in sources:
        with gzip.open(source) as stream:
            [seed] = json.load(stream)
        item = study(seed)
        item["source"] = file_digest(source)
        for record in item["records"]:
            if record["status"] == "used" and record["mode"] == "changed":
                record["commands"] = [list(r["action"]) for r in
                                      seed["history"][record["step"]+1:record["closed"]+1]]
        games.append(seed)
        selections.append(item)
    require(games and len(games) == len({g["game"] for g in games}), "duplicate study game")
    target = folder/"commit.json"
    bundle = None
    if collect:
        names, bundle = plan()
        verify_bundle(bundle, names)
        require(all(g["game"] in names for g in games), "unlisted public game")
        folder.mkdir(parents=True)
        save(target, selections)
    require(read(target) == selections, "changed experimental opportunities")
    seal = file_digest(target)
    batches, after = [], []
    for seed, assignment in zip(games, selections, strict=True):
        require(seal == file_digest(target), "changed precommitment")
        game, history, plans = seed["game"], seed["history"], assignment["plans"]
        root = folder/game
        if collect:
            root.mkdir()
            save(root/"scheduled.json", [])
            run(bundle, root, game, history, plans)
        batches.append(review(root, game, history, plans, [], evidence))
        by_id = {r["pair"]: r for r in assignment["records"]}
        after.append(dict(game=game, continuations=[continuation(folder, seed, by_id[p["id"]], p, i,
                                                                 evidence, seal, bundle)
                     for i, p in enumerate(plans) if by_id[p["id"]]["status"] == "used"]))
    options = tomllib.loads((ROOT/"config/v22_public25.toml").read_text())["stages"]
    report = dict(seal=seal, metrics=statistics(batches, options), reuse=after, identifier_count=len(evidence))
    if collect:
        save(folder/"summary.json", report)
    require(read(folder/"summary.json") == json.loads(json.dumps(report)) and seal == file_digest(target),
            "changed experimental outcome")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["collect", "review"])
    parser.add_argument("folder", type=Path)
    parser.add_argument("sources", type=Path, nargs="+")
    args = parser.parse_args()
    print(json.dumps(trial(args.sources, args.folder, collect=args.mode == "collect"), sort_keys=True))
