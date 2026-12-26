"""Settle fixed questions only after sealing. Preserve archived and fresh physical arms separately."""

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import resource
import time

from tests.bench import v21_cross_control_dispatch as dispatch
from tests.bench import v21_cross_control_protocol as protocol
from tests.bench.v21_control_cap_inputs import read, records, stamp, writer
from tests.bench.v21_control_metrics import forecast_stats, old_counts, pair_stats, prefix
from tests.bench.v21_control_protocol import digest, eligible, endpoint, require, save
from tests.bench.v21_control_register import open_game, verify
from tests.bench.v21_control_review import verified_game


OLD = "b44196e45bbff4810cd21bab49121d68f46c8da2c1c43b8b9a888c60dab687e6"


def restore(item, signed, table, choice):
    result = {}
    require(table["game"] == item.capture and table["step"] == item.step and stamp(table) == choice["table"],
            "wrong commitment")
    if not item.target:
        require(not choice["choices"] and not choice["branches"], "new target")
        return result
    require(list(signed.selected) == choice["choices"]["local"]["selected"], "different local baseline")
    for arm in protocol.ARMS:
        data = signed.forecasts.copy()
        seen = set()
        for change in table["delta"][arm]:
            i = change["index"]
            command = item.commands[i]
            f = change["forecast"]
            require(i not in seen and f["command"] == list(command), "mixed command")
            seen.add(i)
            data[command] = protocol.prediction(f, item.before)
        result[arm] = data
    return result


def edit_delta(item, before, current, reply):
    """Treat an unsigned position as unknown. Never reward a guessed hold on an empty endpoint."""
    added = current.edits-before.edits
    removed = before.edits-current.edits
    new_holds = current.held-before.held
    retracted = before.held-current.held
    actual = endpoint(item.before, reply)
    counters = Counter(added_writes=len(added), added_correct=len(added & actual),
                       added_wrong=len(added-actual), withdrawn_writes=len(removed),
                       lost_correct=len(removed & actual), removed_wrong=len(removed-actual),
                       added_holds=len(new_holds), withdrawn_holds=len(retracted))
    for x, y, _, b in new_holds:
        counters["new_hold_correct" if reply.image[y*reply.width+x] == b else "new_hold_wrong"] += 1
    old = before.resolved(item.target)
    new = current.resolved(item.target)
    differences = []
    for i, (a, b) in enumerate(zip(old, new, strict=True)):
        if a == b:
            continue
        x, y, _, desired = item.target[i]
        actual_value = reply.image[y*reply.width+x]
        differences.append((i, a, b, actual_value))
        counters["target_changed"] += 1
        counters["target_old_correct"] += a == actual_value
        counters["target_new_correct"] += b == actual_value
        counters["target_new_wrong"] += b is not None and b != actual_value
        counters["target_new_unknown"] += b is None
        counters["target_hit_claims"] += b == desired
        counters["target_hit_confirmed"] += b == desired == actual_value
    return counters, differences


class Report:
    def __init__(self, name):
        self.name = name
        self.arms = defaultdict(Counter)
        self.games = defaultdict(Counter)
        self.delta = defaultdict(Counter)
        self.pairs = defaultdict(Counter)
        self.earliest = {}

    def settle(self, item, forecast, table, planned, replies, emit, *, matched=True):
        if not item.target:
            require(not replies, "unrequested result")
            return None
        cache = {}
        results = {}
        for arm in protocol.ARMS:
            current = forecast[arm]
            active_command = tuple(planned["choices"][arm]["selected"])
            scores = {}
            counts = Counter(targets=1, fixed=int(item.comparable), fixed_boundary=int(not item.comparable))
            for command, packet in replies.items():
                guess = current[command]
                reply = packet["receipt"] if packet["status"] == "ok" else None
                key = command, guess
                if key not in cache:
                    cache[key] = forecast_stats(item, command, guess, reply)
                scores[command] = cache[key]
                counts.update(prefix(cache[key][1], "candidate"))
                if reply is None:
                    counts["missing"] += 1
                if arm == "local" or guess == forecast["local"][command]:
                    continue
                position = item.commands.index(command)
                note = dict(panel=self.name, arm=arm, game=item.capture, step=item.step, command=command,
                            index=position, eligible=False, fixed=item.comparable, matched=matched,
                            target_change=position in table["target_changes"][arm])
                change = Counter(affected=1, selected=int(command == active_command),
                                 comparator=int(command == item.baseline), anchor=int(command == item.action))
                if reply is not None and eligible(item.before, command, reply):
                    stats, values = edit_delta(item, forecast["local"][command], guess, reply)
                    change.update(stats)
                    change["continuous"] += 1
                    old = cache[command, forecast["local"][command]][1]
                    new = cache[key][1]
                    note.update(eligible=True, values=values, old=old, new=new)
                    for metric in ("exact", "target_exact", "hit_set_exact", "answered"):
                        label = ("both" if old[metric] and new[metric] else "gained" if new[metric]
                                 else "lost" if old[metric] else "neither")
                        change[metric+"_"+label] += 1
                    for key in ("added_correct", "added_wrong", "target_new_correct", "target_new_wrong",
                                "new_hold_correct", "new_hold_wrong", "exact_lost", "exact_gained"):
                        if stats[key]:
                            self.earliest.setdefault(arm+"."+key, [item.capture, item.step, command])
                else:
                    change["boundary_or_missing"] += 1
                note["counts"] = change
                self.delta[arm].update(change)
                self.delta[arm+"."+item.capture].update(change)
                emit(note)
            choice = planned["choices"][arm]
            active = tuple(choice["selected"])
            require(active in scores and item.baseline in scores, "unmeasured control")
            answer = pair_stats(item, active, scores)
            index = item.commands.index(active)
            choice_data = table["readings"][arm][index]
            if answer["comparable"]:
                require(bool(answer["predicted_unique"]) == (choice["strict"] == "supported"),
                        "inconsistent a priori uniqueness")
            counts.update(switched=int(active != item.action), supplied=int(choice["strict"] == "supported"))
            counts.update(prefix(answer, "measured"))
            for j, reading in enumerate(table["readings"][arm]):
                if item.commands[j] in replies and item.commands[j] != item.baseline:
                    counts.update(prefix(reading, "candidate_contrast"))
            if item.comparable:
                counts.update(prefix(choice_data, "signed"))
                if matched:
                    counts.update(prefix(answer, "fixed"))
                else:
                    counts["fixed_unmatched"] += 1
            self.arms[arm].update(counts)
            self.games[item.capture+"."+arm].update(counts)
            results[arm] = dict(command=active, support=choice["strict"], answer=answer)
        if item.comparable and matched:
            for base, challenger in (("local", "projection"), ("local", "shared"), ("local", "revised"),
                                     ("projection", "shared"), ("projection", "revised"), ("shared", "revised")):
                a, b = results[base], results[challenger]
                stats = self.pairs[base+"."+challenger]
                stats.update(fixed=1, switched=int(a["command"] != b["command"]))
                if not a["answer"]["comparable"] or not b["answer"]["comparable"]:
                    stats["unresolved"] += 1
                for key in ("exact", "strict", "joint", "reached", "confirmed_unique"):
                    old, new = a["answer"][key], b["answer"][key]
                    stats[key+("_both" if old and new else "_gained" if new else "_lost" if old else "_neither")] += 1
        return results

    def summary(self):
        return dict(arms=self.arms, games=self.games, delta=self.delta, paired=self.pairs,
                    earliest_in_issue_order=self.earliest)


def collect_new(root, game, expected, frames, plan):
    material = {}

    def remember(item, _, results, sha):
        require(item.step not in material, "duplicate fresh branch")
        material[item.step] = results

    report = dispatch.verified(root/"games"/game, game, expected, frames, plan, remember)
    return material, report


def audit(args):
    clock = time.perf_counter_ns()
    expected = digest(args.verified)
    frozen = dispatch.gate(args.frozen, args.verified, expected)
    agenda = dispatch.tables(args.frozen, frozen)
    prior = verify(args.old, OLD, args.joint)
    require(prior["mode"] == "replay-all" and list(agenda) == prior["games"], "changed comparison frame")
    args.output.mkdir(parents=True)
    readings = records(args.frozen/"readings.jsonl.gz")
    history, fresh = Report("historical"), Report("fresh")
    details = {}
    original, totals, checks = Counter(), Counter(), Counter()
    with writer(args.output/"outcomes.jsonl.gz") as write, writer(args.output/"changes.jsonl.gz") as emit:
        for game in prior["games"]:
            frames, before = open_game(args.old, prior, args.joint, game)
            entries = agenda[game]
            plan = dispatch.plan_for(entries, frames, [v[0] for v in before])
            new = {}
            if plan:
                new, report = collect_new(args.sdk, game, expected, frames, plan)
                details[game] = report
                totals.update(report["costs"])
            old = args.old/"games"/game
            reference = read(old/"complete.json")
            require(Path(reference["attempt"]).name == reference["attempt"], "invalid old branch address")

            def visit(item, signed, responses, _):
                header = entries[item.step-1]
                table = next(readings)
                predictions = restore(item, signed, table, header)
                original.update(old_counts(item))
                checks.update(old_sessions=len(responses), openings=1, targets=int(bool(item.target)))
                if item.target:
                    require(responses[item.action]["receipt"] == item.receipt and
                            responses[item.baseline]["receipt"] == item.rival, "old principal or control changed")
                result = history.settle(item, predictions, table, header, responses, emit)
                observed = None
                if header["changed"]:
                    current = new.pop(item.step)
                    differences = []
                    for cmd, r in current.items():
                        checks["fresh_sessions"] += 1
                        if r["status"] != "ok":
                            checks["missing"] += 1
                            differences.append(dict(command=cmd, failure=r["status"]))
                        elif responses[cmd]["receipt"] != r["receipt"]:
                            checks["changed_outcome"] += 1
                            differences.append(dict(command=cmd, failure="different_return"))
                        else:
                            checks["same_receipt"] += 1
                    checks["fresh_groups"] += 1
                    observed = dict(differences=differences, outcome=fresh.settle(
                        item, predictions, table, header, current, emit, matched=not differences))
                write(dict(game=item.capture, step=item.step, comparable=item.comparable, historical=result,
                           agenda=stamp(header), fresh=observed))

            report = verified_game(old/reference["attempt"], game, OLD, frames, before, visit)
            require(report == reference and not new, "lost new or old physical session")
            print(game, dict(checks), flush=True)
    require(next(readings, None) is None and checks["openings"] == frozen["totals"]["dispatch"] and
            checks["targets"] == frozen["totals"]["targets"] and checks["fresh_sessions"] == totals["sessions"] ==
            frozen["totals"]["sessions"] and checks["fresh_groups"] == frozen["totals"]["affected"],
            "incomplete accounting")
    require(original["comparable"] == 4220 and original["strict"] == 3405 and original["joint"] == 2554
            and checks["old_sessions"] == 23100 and history.arms["local"]["fixed_strict"] == 3420
            and history.arms["local"]["fixed_joint"] == 3371, "old registered benchmark differs")
    data = dict(schema=frozen["schema"], source=digest(Path(__file__)), verified=expected,
                old=OLD, original=original, registration=frozen["totals"], old_panel=history.summary(),
                fresh=fresh.summary(), comparisons=checks, physical=totals, games=details,
                artifacts={n: digest(args.output/n) for n in ("outcomes.jsonl.gz", "changes.jsonl.gz")})
    save(args.output/"summary.json", data)
    save(args.output/"resources.json", dict(elapsed_ns=time.perf_counter_ns()-clock,
                                           rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss))
    print(digest(args.output/"summary.json"), checks, totals)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("joint", "old", "frozen", "verified", "sdk", "output"):
        parser.add_argument(key, type=Path)
    audit(parser.parse_args())
