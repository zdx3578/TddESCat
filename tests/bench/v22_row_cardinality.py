"""Audit cardinality obstructions in a sealed one-row/one-output language.

The unit for roles is one label already present before an issued command.
A newly appearing label counts in the frame bound, never as an extra
forecast. Historical failed fits and current endpoint obstructions are
separate. Nothing in this reader is sent back to the generator.
"""

import argparse
from collections import Counter, defaultdict
import gzip
from pathlib import Path

from tests.bench import v22_blind_review as b
from tests.bench.v21_unseen_protocol import canonical, digest, require, save


def histogram(before, after):
    counts = Counter(after)
    counts.subtract(before)
    require(len(before) == len(after), "carrier changed")
    positive = sum((+counts).values())
    changed = sum(x != y for x, y in zip(before, after, strict=True))
    require(
        positive == sum((-counts).values()) and positive <= changed, "bad lower bound"
    )
    return dict(
        deficit=positive,
        changed=changed,
        added_labels=sorted(set(after) - set(before)),
        lost_labels=sorted(set(before) - set(after)),
    )


def witness(before, after, cmd, label, event, step):
    old, new = set(before), set(after)
    require(
        len(old) == len(before) and len(new) == len(after) and len(old) != len(new),
        "not a distinct-position count obstruction",
    )
    return dict(
        label=label,
        command=list(cmd),
        event=event,
        step=step,
        before=len(old),
        after=len(new),
        removed=sorted(old - new),
        added=sorted(new - old),
    )


def kind(old, new):
    if len(old) < len(new):
        return "grow"
    if len(old) > len(new):
        return "shrink"
    return "same" if old == new else "rearranged"


def verdict(prediction, actual):
    return (
        "unknown"
        if prediction is None
        else "right"
        if prediction == actual
        else "wrong"
    )


class History:
    def __init__(self):
        self.first = {}
        self.bound = {}

    def check(self, plan):
        cmd, label = plan["port"]
        key = tuple(cmd), str(label)
        earlier = self.first.get(key)
        blocked = plan.get("gap") == "row_correspondence"
        require(
            blocked == (earlier is not None), "count gate and observed prefix disagree"
        )
        if not blocked:
            return
        cause = earlier["event"]
        require(
            cause in plan["evidence"]
            and cause < plan["event"]
            and plan["witness"] == [cause, earlier["before"], earlier["after"]],
            "wrong initiating command, size or occurrence",
        )
        self.bound[plan["id"]] = earlier

    def consume(self, d, p, prior, reply, step):
        # All commands have already been frozen. Check proposals before
        # inspecting this reply, including the commands with no receipt.
        actor = d["offers"]["learn"]
        for plan in actor["plans"]:
            self.check(plan)
        for row in actor["offers"]:
            for label, proposal in row["fibres"].items():
                expected = self.first.get((tuple(row["command"]), label))
                real = self.bound.get(proposal.get("plan"))
                require(
                    real == expected
                    and (
                        (real is not None)
                        == (proposal["state"] == "row_correspondence")
                    ),
                    "missing or stale obstruction",
                )
        if not reply.aligned:
            return None
        left, right = b.fibres(prior.image), b.fibres(reply.image)
        frame = histogram(prior.image, reply.image)
        cmd = d["command"]
        answers = d["answers"]["learn"]
        actual = {k: b.sha(items) for k, items in right.items()}
        predicted = answers if None not in answers.values() else None
        outcome = verdict(predicted, actual)
        require(
            not frame["deficit"] or outcome != "right",
            "nonconserving frame claimed as exact",
        )
        declaration = b.selected(d, "learn")
        roles = []
        for label, z in p["transitions"]["learn"]["settlements"].items():
            before, after = left[label], right.get(label, [])
            change = kind(before, after)
            prior_gap = self.first.get((tuple(cmd), label))
            plan = z["plan"]
            new = answers[label]
            tag = verdict(new, b.sha(after))
            require(
                plan == declaration[label].get("plan")
                and z["state"] == declaration[label]["state"]
                and self.bound.get(plan) == prior_gap
                and tag == z["verdict"],
                "different paid role",
            )
            if len(before) != len(after):
                require(tag != "right", "pointwise exactness despite unequal sizes")
                if not prior_gap:
                    self.first[tuple(cmd), label] = witness(
                        before, after, cmd, label, d["event"], step
                    )
            if prior_gap:
                require(
                    new is None and prior_gap["event"] < d["event"],
                    "correspondence was not withheld",
                )
            roles.append(
                dict(
                    label=label,
                    before=len(before),
                    after=len(after),
                    change=change,
                    state=z["state"],
                    verdict=tag,
                    prior_gap=prior_gap["event"] if prior_gap else None,
                    cut=verdict(d["answers"]["cut"][label], b.sha(after)),
                    plan=plan,
                )
            )
        require(len(roles) == len(left), "lost before role")
        return dict(
            frame,
            roles=roles,
            verdict=outcome,
            first=[v for v in self.first.values() if v["event"] == d["event"]],
        )


def add(tallies, row):
    for t in tallies:
        t["events"] += 1
        t["deficit"] += row["deficit"]
        t["changed_cells"] += row["changed"]
        t["first_gaps"] += len(row["first"])
        t["events_new_labels"] += bool(row["added_labels"])
        t["events_lost_labels"] += bool(row["lost_labels"])
        t["frames/" + row["verdict"]] += 1
        family = (
            "different"
            if row["deficit"]
            else "unchanged"
            if not row["changed"]
            else "rearranged"
        )
        t["frame/" + family + "/" + row["verdict"]] += 1
        for item in row["roles"]:
            status = item["verdict"]
            change = item["change"]
            t["roles"] += 1
            t["role/" + change + "/" + status] += 1
            t["state/" + item["state"] + "/" + status] += 1
            t["outcome/" + status] += 1
            if item["prior_gap"] is not None:
                t["blocked/" + change] += 1
            if change in ("grow", "shrink"):
                t["obstructed/" + item["state"] + "/" + status] += 1


def review(folder, verified, index, pilot, output):
    spec, logs = b.registered(folder)
    original = b.read(verified / "report.json")
    require(
        original["seal"] == b.sha(spec)
        and original["spec"] == spec
        and original["stages"] == digest(verified / "stages.jsonl.gz")
        and original["old_index"] == digest(index),
        "detached frozen study",
    )
    training = b.old_inputs(b.specification(spec["stage"]), index, pilot)
    output.mkdir(parents=True, exist_ok=False)
    stream = output / "counts.jsonl.gz"
    all_data, new = Counter(), Counter()
    games = {}
    scores = defaultdict(b.Balance)
    origins = b.Origins()
    seen = set()
    event = 0
    earliest = None
    with gzip.open(stream, "xb") as f:
        for slot, log in enumerate(logs):
            game = log["game"]
            source = folder / "public" / (game + ".jsonl.gz")
            require(log["raw"] == digest(source), "changed public delivery")
            counts = games[game] = Counter()
            n = 0
            for n, prior, reply, offer, settled in b.replay(source, spec, slot, event):
                if n == 1 or not prior.aligned:
                    history = History()
                    baseline = b.Baselines()
                event += 1
                d, p = offer["dispatch"], settled["payment"]
                group = b.previous(prior, d["command"])
                unique = group not in seen and group not in training
                seen.add(group)
                forecasts = b.forecasts(
                    d, p, prior, reply, baseline, scores, game, unique
                )
                origins.observe(
                    slot + 1,
                    game,
                    event,
                    d,
                    p,
                    group,
                    training,
                    prior,
                    reply,
                    forecasts,
                )
                record = history.consume(d, p, prior, reply, n)
                if record is None:
                    continue
                row = dict(
                    record,
                    game=game,
                    step=n,
                    event=event,
                    command=d["command"],
                    input=group,
                    unique=unique,
                )
                add([counts, all_data] + ([new] if unique else []), row)
                f.write(canonical(row) + b"\n")
                if earliest is None and any(t["prior_gap"] for t in row["roles"]):
                    evidence = []
                    for item in row["roles"]:
                        if item["prior_gap"]:
                            w = history.bound[item["plan"]]
                            evidence.append(dict(w, plan=item["plan"], queried=event))
                    earliest = dict(game=game, step=n, causes=evidence)
            require(n == log["steps"], "changed episode length")
            print(game, counts["events"], counts["roles"], flush=True)
    frozen = original["balances"]

    def same(c, kind):
        return Counter(
            {
                k.split("/", 1)[1]: v
                for k, v in all_data.items()
                if k.startswith(kind + "/")
            }
        ) == Counter(c)

    require(
        event == original["steps"]
        and all_data["events"] == original["counts"]["continuous"]
        and new["events"] == original["observations"]["new_aligned"]
        and same(original["states"], "state")
        and same(frozen["learn-cut"]["all"]["candidate"], "outcome")
        and same(frozen["frames-cut"]["all"]["candidate"], "frames"),
        "frozen score mismatch",
    )
    result = dict(
        seal=original["seal"],
        build=spec["build"],
        endpoint="supplementary size diagnostic",
        data=digest(stream),
        all=all_data,
        novel=new,
        games=games,
        first=earliest,
        control=False,
    )
    save(output / "report.json", result)
    print(all_data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for name in ("folder", "verified", "index", "pilot", "output"):
        parser.add_argument(name, type=Path)
    review(**vars(parser.parse_args()))
