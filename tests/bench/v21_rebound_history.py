"""Freeze each historical command before the receipt, then settle both arms."""
import argparse
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path

from scripts.v21_dimension_program import encode, require
from tests.bench.v21_rebound_control import restore, tables
from tests.bench.v21_rebound_gaps import original
from tests.bench.v21_rebound_sources import output, sources
from tests.bench.v21_unseen_protocol import Issue, RESET, digest, events

ARMS = ("local", "shared", "revised")


def sign(step, command, model, last, base, hold):
    decisions = model.decisions(last.menu, command, last.image, last.width, base, protected=hold)
    entries = []
    for d in decisions:
        p, guard = d["proposal"], d["guard"]
        r = p.role
        entries.append(dict(reader=r.event, ports=p.ports, power=p.powers, proposal=p.edits,
                            role=(r.members, r.offset, r.value, r.substrate), command=r.command,
                            input=d["features"], parameter=d["source"]["id"], conflicts=d["conflicts"],
                            guard=guard and guard["proof"], when=guard and guard["when"],
                            **{k: d[k] for k in ("first_program", "first_binding", "first_command")}))
    return dict(step=step, command=command, width=last.width, protected=hold,
                local=sorted(base.items()), extensions=entries), decisions


def dispatched(row):
    base = dict(row["local"])
    shared, revised = base.copy(), base.copy()
    for entry in row["extensions"]:
        require(not row["protected"], "violated a certified hold")
        for k, value in entry["proposal"]:
            require(shared.setdefault(k, value) == value, "contradictory dispatch")
            if entry["guard"]:
                revised[k] = value
    return dict(local=base, shared=shared, revised=revised)


def counts(truth, base, provided):
    correct = sum(truth.get(k) == v for k, v in provided.items())
    original = sum(truth.get(k) == v for k, v in base.items())
    return Counter(steps=1, nonempty=int(bool(truth)), actual=len(truth), writes=len(provided), correct=correct,
                   exact=int(bool(truth) and provided == truth), false_empty=int(not truth and bool(provided)),
                   new_correct=correct-original, new_wrong=len(provided)-len(base)-correct+original,
                   changed=int(provided != base), gained=int(bool(truth) and provided == truth and truth != base),
                   lost=int(bool(truth) and provided != truth and truth == base),
                   new_false_empty=int(not truth and not base and bool(provided)))


def settle(stats, by, first, stream, game, row, forecasts, last, reply):
    identity = game.split("-")[0]
    actual = {k: v for k, (u, v) in enumerate(zip(last.image, reply.image, strict=True)) if u != v}
    groups = ("all", "action/"+str(row["command"][0]), "family/"+identity)
    for arm, proposal in forecasts.items():
        stats_now = counts(actual, forecasts["local"], proposal)
        for k in groups:
            stats[k][arm].update(stats_now)
        if arm != "local":
            for entry in row["extensions"]:
                if arm == "revised" and not entry["guard"]:
                    continue
                new = {k: v for k, v in entry["proposal"] if k not in forecasts["local"]}
                full = all(actual.get(k) == v for k, v in entry["proposal"])
                mark = "correct" if full else "failed"
                origin = f"{arm}/{identity}/{mark}"
                first.setdefault(origin, [stream, game, row["step"]])
                for label in ("program", "binding", "command"):
                    kind = "first" if entry["first_"+label] is None else "repeated"
                    by[arm+"/"+label+"/"+kind].update(
                        dict(executions=1, full=int(full), added=len(new),
                             hits=sum(actual.get(k) == v for k, v in new.items())))
    if row["extensions"]:
        return dict(game=game, stream=stream, step=row["step"],
                    changes={arm: counts(actual, forecasts["local"], p) for arm, p in forecasts.items()})


def replay(root, batch, tickets, parameters, guards, folder):
    actions, conditions = tables(parameters, guards)
    folder.mkdir(exist_ok=False, parents=True)
    stats = defaultdict(lambda: defaultdict(Counter))
    by, first, totals = defaultdict(Counter), {}, Counter()
    with gzip.open(tickets) as archive, output(folder/"issued.jsonl.gz") as inst, output(folder/"pairs.jsonl.gz") as pairs:
        local = map(json.loads, archive)
        for stream, group, game, path in sources(root):
            if group != batch:
                continue
            model = restore(actions, conditions, game.split("-")[0])
            last = None
            for item in events(path):
                if isinstance(item, Issue):
                    command = item.command
                    if command != RESET:
                        base, hold = original(local, game, item.step, command, last)
                        frozen, pending = sign(item.step, command, model, last, base, hold)
                        forecast = dispatched(frozen)
                        inst.write((encode(dict(frozen, game=game, stream=stream))+"\n").encode())
                        totals["issued"] += 1
                    continue
                if command != RESET:
                    if item.aligned:
                        pair = settle(stats, by, first, stream, game, frozen, forecast, last, item)
                        if pair:
                            pairs.write((encode(pair)+"\n").encode())
                    else:
                        totals["isolated" if command[0] == 7 else "boundary"] += 1
                    model.settle(item.step, command, last.menu, last.image, last.width, item.aligned, item.image, pending)
                else:
                    model.settle(item.step, command, (), b"", 0, False, item.image)
                last = item
        require(next(local, None) is None, "unconsumed local proposals")
    summary = dict(totals=totals, metrics=stats, application=by, first=first, batch=batch,
                   files={p.name: digest(p) for p in (tickets, parameters, guards, folder/"issued.jsonl.gz",
                                                       folder/"pairs.jsonl.gz")})
    (folder/"summary.json").write_text(encode(summary)+"\n")
    print(encode(summary["metrics"]["all"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("repository", "batch", "tickets", "parameters", "guards", "output"):
        parser.add_argument(name, type=str if name == "batch" else Path)
    args = parser.parse_args()
    replay(args.repository, args.batch, args.tickets, args.parameters, args.guards, args.output)
