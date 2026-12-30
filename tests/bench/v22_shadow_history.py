"""离线检查条件留存。固定原命令和普通竞争者，无派发、授权或真实反馈写入。

首次签发必须被单命令原生影子组选中。逐题上界允许其后任选服务子序列。
另列两条确定的假设路径，分别固定影子选题和按当时版本重新选题。两者假设
每次选题都得到独立服务。原历史没有给实验这种权限。
"""
from collections import Counter, defaultdict
from contextlib import ExitStack
import json
from pathlib import Path

import numpy as np

from scripts.v22_generated_reads import original, points
from scripts.v22_generated_routes import frozen_effects
from scripts.v22_growth_evidence import comparison
from scripts.v22_operational import digest, require
from scripts.v22_search_experiments import discover
from tests.bench.v22_experiment_shadow import compare, sealed, route_for
from tests.bench.v22_observed_use import emit
from tests.bench.v22_retention_recheck import inputs, raster, schedule


def reachable(states, first, options, observed, trigger, number):
    """Only the native winner can first obtain history. Skipped offers never create priority."""
    active = dict(states)
    if first:
        active[None, None] = ()
    if not active:
        return {}, {}
    updated, _ = schedule(active, options, observed, trigger, number)
    updated.pop((None, None), None)
    gains = {}
    if next(iter(options.values())) != observed:
        for (previous, port), path in states.items():
            if port in options and options[port] == observed:
                if previous not in gains or len(path)+1 < len(gains[previous]):
                    gains[previous] = (*path, number)
    return updated, gains


def call(store, row):
    previous = store.get(row["problem"])
    options = row["options"]
    first = next(iter(options))
    keep = previous is not None and previous["port"] in options
    port = previous["port"] if keep else first
    return dict(row, previous=previous, port=port, value=options[port], fallback=options[first],
                path="reuse" if keep else "reproof" if previous else "new")


def pay(store, order, actual, event):
    require(len(actual) == len(order["sites"]) > 0 and order["previous"] == store.get(order["problem"]),
            "detached conditional read")
    errors = Counter(actual)
    n = len(actual)
    wrong = n-errors[order["value"]]
    winner = order["port"] if not wrong else next(
        (p for p, v in order["options"].items() if errors[v] == n), None)
    updated = dict(event=event, port=winner, status="restricted" if winner is None else "retained",
                   cause=order["trigger"] if not wrong else "refuted")
    store[order["problem"]] = updated
    peer = order["latest"]
    return dict(problem=order["problem"], path=order["path"], trigger=order["trigger"],
                previous=order["previous"], value=order["value"], port=order["port"], retained=winner,
                errors=wrong, members=n, fallback=n-errors[order["fallback"]],
                ordinary=n-errors[order["reference"]], unchanged=n-errors[order["prior"]],
                latest=None if peer is None else sum(x != y for x, y in zip(peer, actual, strict=True)))


class Prefix:
    def __init__(self, i, initial, *, discrimination=False):
        self.discrimination = discrimination
        self.anchor = self.before = "a"+str(i)
        self.codes = initial.astype(np.int64)
        self.seen = np.zeros(len(initial), bool)
        self.frame = initial
        self.samples, self.by_button, self.by_command = [], defaultdict(list), {}
        self.possible, self.fixed, self.ranked = {}, {}, {}

    def append(self, i, command, frames):
        event = dict(before_ref=self.before, event_id="r"+str(i))
        data = original(event, command, self.frame, frames)
        self.samples.append(data)
        self.by_button[command[0]].append(data)
        self.by_command[tuple(command)] = frames[-1]
        self.before = event["event_id"]
        self.seen |= self.frame != frames[-1]
        self.frame = frames[-1]
        self.codes = np.unique(16*self.codes + self.frame, return_inverse=True)[1]

    def prepare(self, issue, quota, work):
        command, plan, route = issue["command"], issue["plan"], issue["route"]
        cold = plan["choice"]
        require(self.before == plan["before"] and self.anchor == plan["anchor"] and
                plan["proposal_inventory"] == [command] and plan["protection"]["remaining"] == quota and
                plan["mode"] == "shadow" and not plan["offers"], "changed shadow boundary")
        # Reordering cannot turn an empty candidate set into an admissible trial.
        if cold is None:
            return {}, {}
        frame = self.frame.reshape(64, 64)
        effects = frozen_effects(self.samples, frame, command)
        require(digest(route_for(effects, command, quota)) == digest(route) and quota > 1, "changed ordinary competitor")
        ref = {1+x+64*y: e["value"] for e in effects.values() if e["phase"] == 0
               for x, y in e["members"][:1]}
        touched = np.flatnonzero(self.seen)
        _, positions = np.unique(self.codes[touched], return_index=True)
        leaders = touched[np.sort(positions)]
        last = self.by_command.get(tuple(command))
        ranked = {}
        for sites, cause, options in inputs(self.by_button[command[0]], command, self.frame,
                                            self.codes, leaders, work):
            if not options:
                continue
            prior = int(self.frame[sites[0]-1])
            reference = ref.get(sites[0], prior)
            values = set(options.values())
            if values == {reference}:
                continue
            if (route and route["effect"]["phase"] == 0 and route["effect"]["members"] == points(64, sites)
                    and values.issubset(route["trial"]["answers"])):
                continue
            key = digest([self.anchor, command[0], sites, prior, 0])
            ranked[key] = dict(problem=key, sites=sites, trigger=cause, prior=prior, reference=reference,
                               options=options, latest=None if last is None else [int(last[i-1]) for i in sites],
                               score=(cause == "failure", len(sites), len(values)))
        require(bool(ranked), "unexplained native trial")
        params = {}
        if self.discrimination:
            from scripts.v22_search_reach import Scope
            # The single-command archive supplies no confirmation groups.
            # Every guarantee and every priced consumer count is zero.
            # Each projection type retains all minima and the first tie.
            costs = {}
            for r in ranked.values():
                paths = r["options"]
                kind = 0 in paths
                costs[kind] = min(len(paths), costs.get(kind, len(paths)))
            new = warm = next(r for r in ranked.values() if len(r["options"]) == costs[0 in r["options"]])
            params = dict(pending={}, scope=Scope((), {}, {}), discrimination=True)
        else:
            new = max(ranked.values(), key=lambda row: row["score"])
            warm = max(ranked.values(), key=lambda row: (row["problem"] in self.ranked, *row["score"]))
        independent = discover(self.samples, frame, [command], self.ranked, "shadow", quota, route,
                               projections={tuple(command): effects}, **params)["choice"]
        for row, expected, book in ((new, cold, {}), (warm, independent, self.ranked)):
            active = call(book, row)
            require(expected and row["problem"] == expected["problem"]
                    and row["trigger"] == expected.get("legacy_trigger", expected["trigger"])
                    and active["port"] == expected["ports"][0] and active["value"] == expected["values"][0]
                    and row["reference"] == expected["reference"] and active["path"] == expected["path"]
                    and set(row["options"].values()) == set(expected["values"]), "different pre-receipt rank")
        if self.discrimination:
            require(cold["trigger"] == independent["trigger"], "changed trigger after replay")
            new["trigger"] = cold["trigger"]
        return ranked, dict(fixed=call(self.fixed, new), ranked=call(self.ranked, warm))

    def observe(self, i, number, command, offers, calls, frames):
        decisions = {}
        first = calls["fixed"]["problem"] if calls else None
        gains = []
        for key, row in offers.items():
            if key != first and key not in self.possible:
                continue
            values = {int(frames[-1][k-1]) for k in row["sites"]}
            answer = next(iter(values)) if len(values) == 1 else None
            self.possible[key], paths = reachable(self.possible.get(key, {}), key == first, row["options"],
                                                   answer, row["trigger"], number)
            for origin, path in paths.items():
                gains.append(dict(problem=key, origin=origin, path=path, observed=answer,
                                  ordinary_right=row["reference"] == answer,
                                  unchanged_right=row["prior"] == answer,
                                  latest_right=None if row["latest"] is None else set(row["latest"]) == values))
        for name, order in calls.items():
            actual = [int(frames[-1][k-1]) for k in order["sites"]]
            decisions[name] = pay(getattr(self, name), order, actual, "r"+str(i))
        self.append(i, command, frames)
        return dict(i=i, number=number, decisions=decisions, possible=gains)


def counts(step):
    delta = Counter(actions=1)
    if step["decisions"]:
        fixed, ranked = (step["decisions"][k] for k in ("fixed", "ranked"))
        delta["selected"] += 1
        delta["changed_question"] += int(fixed["problem"] != ranked["problem"])
    for name, q in step["decisions"].items():
        prefix = name+"_"
        delta[prefix+q["path"]] += 1
        delta[prefix+q["trigger"]] += 1
        delta[prefix+"errors"] += q["errors"]
        delta[prefix+"members"] += q["members"]
        delta[prefix+("refuted" if q["errors"] else "supported")] += 1
        delta[prefix+"change_in_errors"] += q["errors"]-q["fallback"]
        delta[prefix+"saved_errors"] += max(0, q["fallback"]-q["errors"])
        delta[prefix+"added_errors"] += max(0, q["errors"]-q["fallback"])
        for peer in ("ordinary", "fallback", "unchanged", "latest"):
            delta[prefix+peer+"_"+comparison(q["errors"], q[peer])] += 1
        if q["previous"]:
            origin = q["previous"]["cause"]
            if not q["errors"]:
                delta[prefix+"correct_after_"+origin] += 1
                if q["fallback"] and q["ordinary"]:
                    delta[prefix+"improved_after_"+origin] += 1
                    if q["latest"] and q["unchanged"]:
                        delta[prefix+"ahead_of_all_after_"+origin] += 1
    better, stronger = set(), set()
    for event in step["possible"]:
        delta["reachable_"+event["origin"]] += 1
        if not event["ordinary_right"]:
            better.add(event["problem"])
            delta["reachable_vs_ordinary_"+event["origin"]] += 1
            if not event["unchanged_right"] and event["latest_right"] is False:
                stronger.add(event["problem"])
                delta["reachable_vs_all_"+event["origin"]] += 1
    delta["distinct_vs_ordinary"] = len(better)
    delta["distinct_vs_all"] = len(stronger)
    return delta


def run(source, seal, output):
    path = source/"experiment-shadow.json"
    require(sealed(path) == seal, "wrong shadow digest")
    report = json.loads(path.read_bytes())
    limit = report["budget"]
    names = ("index.jsonl", "frames.jsonl", "shadow.jsonl", "checked.jsonl")
    inputs_sealed = report["provenance"]["inputs"]
    require(report["kind"] == "archived_single_command_shadow" and not report["formal_acceptance"] and
            report["dispatches"] == 0 and limit in (50, 300) and not report["provenance"]["retention"] and
            digest(report["provenance"]) == report["build"] and limit == report["provenance"]["budget"] and
            all(report["files"][k] == inputs_sealed[k] for k in ("index.jsonl", "frames.jsonl")) and
            all(sealed(source/k) == report["files"][k] for k in names), "unbound conditional history")
    from scripts.v22_step_contract import discrimination_supplied
    discrimination = discrimination_supplied(report["provenance"]["commit"])
    output.mkdir(parents=True, exist_ok=False)
    work, totals, games = Counter(), Counter(), {}
    last, state = None, None
    with ExitStack() as group:
        index, frames, issues, checked = [map(json.loads, group.enter_context((source/k).open())) for k in names]
        before = group.enter_context((output/"before.jsonl").open("x"))
        after = group.enter_context((output/"after.jsonl").open("x"))
        for i, (meta, issue) in enumerate(zip(index, issues, strict=True), 1):
            game = Path(meta["archive"]).name.removesuffix(".jsonl.gz")
            n, row = meta["number"], next(frames)
            prior = raster(row["prior"])
            require(i == meta["i"] == issue["i"] == row["i"] and row["command"] == issue["command"] and
                    report["build"] == issue["plan"]["build"], "misplaced shadow")
            if row["reset"]:
                state = Prefix(i, prior, discrimination=discrimination)
            else:
                require(game == last and np.array_equal(prior, state.frame), "different public prefix")
            last = game
            offers, calls = state.prepare(issue, limit+1-n, work)
            # A prior problem can outrank a different native winner. Keep the
            # eligible alternatives needed to check that claim before the answer.
            visited = {k: v for k, v in offers.items() if k in state.possible}
            emit(before, dict(i=i, anchor=state.anchor, before=state.before, calls=calls, visited=visited))
            before.flush()
            receipt = next(frames)
            require(receipt["i"] == i and receipt["windows"], "wrong response")
            images = [raster(t) for t in receipt["windows"]]
            verification = next(checked)
            winner = issue["plan"]["choice"]
            require(i == verification["i"] and verification["reset"] == row["reset"]
                    and verification["status"] == issue["plan"]["status"]
                    and verification["problem"] == (winner and winner["problem"])
                    and verification["result"] == (winner and compare(winner, images)), "changed shadow result")
            step = state.observe(i, n, row["command"], offers, calls, images)
            emit(after, dict(step, game=game))
            delta = counts(step)
            totals.update(delta)
            windows = games.setdefault(game, [Counter() for _ in range(limit//5)])
            windows[(n-1)//5].update(delta)
        require(next(frames, None) is None and next(checked, None) is None and len(games) == 25
                and totals["selected"] == report["status"]["shadow"]
                and totals["actions"] == report["source"]["comparable"], "incomplete conditional history")
    require(sealed(path) == seal and all(sealed(source/k) == report["files"][k] for k in names),
            "changed shadow during analysis")
    manifest = dict(shadow=seal, budget=limit, reader=sealed(Path(__file__)), dispatches=0, control=False,
                    fixed="every_selection_served", ranked="every_selection_served_with_prior_priority",
                    possible="any_service_subsequence_per_problem", independent=None, formal_acceptance=False,
                    work=work, counts=totals, games=games, before=sealed(output/"before.jsonl"),
                    after=sealed(output/"after.jsonl"))
    with (output/"summary.json").open("x") as out:
        emit(out, manifest)
    print(sealed(output/"summary.json"), totals)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("seal")
    parser.add_argument("output", type=Path)
    run(**vars(parser.parse_args()))
