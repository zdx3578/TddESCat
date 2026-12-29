"""Control for slot preference, missing answers and preemption on identical issued readers.

The direct branches receive all existing readers, original repairs and every
previously authorized sensor for free. Only one-column local bindings vary.
These are conditional comparisons, never trajectories or new authorities.
"""
from collections import Counter
import gzip
import json
from pathlib import Path

from scripts.v21_capture_identity import file_digest
from scripts.v22_generated_methods import MethodReview, ink, observed_row, project, table
from scripts.v22_method_clients import clients, measured
from scripts.v22_operational import digest, require
from tests.bench.v22_gain_tasks import population
from tests.bench.v22_revision_review import legacy_argument, review_revisions
from tests.bench.v22_task_cut import archive

POLICIES = ("live", "first", "eager", "later", "agreed", "same_owner")


def alternatives(r, work):
    """All one-slot extensions of the originally retained key, without a learned column order."""
    keep = list((r["failure"] or {}).get("ports", []))
    if not r["method"] or r["search"]["site"] or len(r["ports"]) != len(keep)+1:
        work["fixed"] += 1
        return [(r["ports"], r["reference"])]
    choices = []
    for p in range(1, len(r["rows"][0])):
        if p in keep:
            continue
        ports = [*keep, p]
        work["candidate_columns"] += 1
        truth = table(r["rows"], r["target"], ports)
        if truth is not None:
            choices.append((ports, truth))
    require((r["ports"], r["reference"]) in choices, "unrestorable issued binding")
    work["local"] += 1
    work["admissible"] += len(choices)
    work["multiple"] += int(len(choices) > 1)
    work["changed"] += int(choices[0][0] != r["ports"])
    return choices


def resolve(requests, work):
    """Return at most one answer per policy, with provenance, before observing the result."""
    issued, all_values = {}, set()
    baseline = work["first_reads"]
    for r, row, available in requests:
        predicted = r["reference"].get(project(row, r["ports"]))
        chosen = predicted is not None and "live" not in issued
        if "live" not in issued:
            work["live_reads"] += 1
        if chosen:
            issued["live"] = predicted, r["id"], r["ports"]
        for offset, (ports, ref) in enumerate(available):
            work["agreed_reads"] += 1
            if not offset and "first" not in issued:
                work["first_reads"] += 1
            if "eager" not in issued:
                work["eager_reads"] += 1
            if chosen and "same_owner" not in issued:
                work["same_owner_reads"] += 1
            value = ref.get(project(row, ports))
            if value is not None:
                pick = value, r["id"], ports
                if not offset:
                    issued.setdefault("first", pick)
                issued.setdefault("eager", pick)
                if chosen:
                    issued.setdefault("same_owner", pick)
                all_values.add(value)
    if len(all_values) == 1:
        issued["agreed"] = issued["eager"]
    if "first" in issued:
        issued["later"] = issued["first"]
        work["later_reads"] += work["first_reads"] - baseline
    else:
        work["later_reads"] += len(requests)
        for r, row, available in requests:
            for ports, ref in available[1:]:
                work["later_reads"] += 1
                value = ref.get(project(row, ports))
                if value is not None:
                    issued["later"] = value, r["id"], ports
                    return issued
    return issued


def freeze(ledger, programs, seq, before, command, image, requests, profile, work):
    prior = ledger.previous
    if not prior or prior["event"] != before or ledger.sequence+1 != seq or command[0] in (0, 7):
        return {}
    todo = {}
    for key, reader in ledger.active.items():
        role = reader["purpose"]
        if role == "aggregate":
            continue
        if key not in programs:
            programs[key] = alternatives(reader, work)
        bound = reader["rows"][0][0]
        sites = requests.get((role, bound), ())
        for member in reader["members"]:
            if role != "terminal" and member not in sites:
                continue
            work["members"] += 1
            if role == "terminal" and ink(image, member) != bound:
                work["foreign_initial_value"] += 1
                continue
            row = observed_row(image, member, command, prior["command"], reader, profile)
            todo.setdefault((role, bound, member), []).append((reader, row, programs[key]))
    answers = {}
    for key, readings in todo.items():
        answers[key] = resolve(readings, work)
    return answers


def settle(scores, differences, samples, actual, offers, params):
    for policy in POLICIES:
        current = offers.get(policy)
        status = ("missing" if current is None else "unknown" if actual is None
                  else "supported" if current[0] == actual else "refuted")
        scores[policy+"_"+status] += 1
        if policy == "live" or actual is None:
            continue
        old = offers.get("live")
        if not old and not current:
            continue
        if old and current and old[0] == current[0]:
            differences[policy+"_shared"] += 1
            continue
        if not old:
            reason = "fill_right" if current[0] == actual else "fill_wrong"
        elif not current:
            reason = "lost_right" if old[0] == actual else "lost_wrong"
        else:
            reason = "regressed" if old[0] == actual else "improved" if current[0] == actual else "both_wrong"
            reason += "_same_reader" if old[1] == current[1] else "_other_reader"
        label = policy+"_"+reason
        differences[label] += 1
        if label not in samples:
            samples[label] = dict(**params, actual=actual, original=old, alternative=current)


def references(answers, image):
    """Freeze simple replies exactly where a continued search could fill a genuine omission."""
    selected = {}
    for role, offers in answers.items():
        if "live" in offers or "later" not in offers:
            continue
        purpose, bound, member = role
        visible = ink(image, member)
        still, retain = (visible, visible) if purpose == "terminal" else (int(visible == bound), 1)
        selected[role] = offers["later"][0], still, retain
    return selected


def compare_fill(scores, answers, actual):
    scores["eligible"] += 1
    if actual is None:
        scores["unknown"] += 1
        return
    for name, answer in zip(("later", "still", "retain"), answers, strict=True):
        scores[name+("_supported" if answer == actual else "_refuted")] += 1
        if name != "later" and answer != answers[0]:
            delta = "regression" if actual == answer else "recovery" if actual == answers[0] else "both_wrong"
            scores[name+"_"+delta] += 1


def inspect_case(game, source, stream, version):
    ledger = MethodReview(version)
    programs, examples = {}, {}
    work, scores, counts = Counter(), Counter(), Counter()
    fills = Counter()
    previous = prior = None
    for seq, item in enumerate(archive(game, source)):
        event, command = digest([source, seq]), item["action"]
        if command[0]:
            raw = json.loads(next(stream))
            require(raw["event"] == event, "substituted prefix")
            image, ticket = prior["frame"][-1], raw["issue"]["ticket"]
            issued = raw["issue"]["plan"]
            requests, profile = clients(ticket, previous, command, image, bounded=version >= 5)
            answers = freeze(ledger, programs, seq, previous, command, image, requests, profile, work)
            baseline = references(answers, image)
            tracked = {role: (o["live"][0], o["live"][1]) for role, o in answers.items() if "live" in o}
            original = {(c["purpose"], ledger.active[c["id"]]["rows"][0][0], n): (c["expected"], c["id"])
                        for c in issued["calls"] if c["purpose"] != "aggregate" for n in c["members"]}
            require(tracked == original, "missing or extra local forecast")
            work["steps"] += 1
            work["roles"] += len(answers)
            # No branch above can inspect the settled frame or other readings from this command.
            closed, frames = raw["closed"], item["response"]["frame"]
            continuous = closed["boundary"] == "continuous"
            labels = measured(requests, frames, event, command, closed["check"], profile) if continuous else {}
            for role, offers in answers.items():
                for _, reader, _ in offers.values():
                    r = ledger.active[reader]
                    require(event not in r["teaching"] and event not in r["groups"]
                            and event not in r["events"] and r["at"] < 2*seq, "unpaid local answer")
                actual = None
                if continuous:
                    actual = ink(frames[-1], role[-1]) if role[0] == "terminal" else labels[role]
                if role in baseline:
                    compare_fill(fills, baseline[role], actual)
                settle(scores, counts, examples, actual, offers, dict(event=event, sequence=seq, role=role))
            ledger.verify(seq, previous, event, event, command, image, frames, continuous, issued,
                          closed["receipt"], ticket, closed["check"])
            for loss in closed["receipt"]["withdrawn"]:
                if loss["closed"]:
                    programs.pop(loss["id"], None)
        previous, prior = event, item["response"]
    for name in POLICIES:
        require(sum(scores[name+"_"+s] for s in ("unknown", "supported", "refuted", "missing")) == work["roles"],
                "unmatched output population")
    require(fills["later_supported"] == counts["later_fill_right"] and
            fills["later_refuted"] == counts["later_fill_wrong"] and
            all(fills[k+"_supported"]+fills[k+"_refuted"]+fills["unknown"] == fills["eligible"]
                for k in ("later", "still", "retain")), "different fallback payment populations")
    return dict(work=work, scores=scores, changes=counts, examples=examples, fills=fills)


def inspect(directory, *, legacy=None):
    pins = {directory/n: file_digest(directory/n)
            for n in ("frozen.json", "report.json", "lineages.json", "review.jsonl.gz")}
    contract = json.loads((directory/"frozen.json").read_bytes())
    version = contract["method_protocol"]
    require(4 <= version <= 7, "non-unique reader dispatch")
    pop = population()
    report = review_revisions(directory, pop, Path(contract["command"][-1]).parents[1], legacy=legacy)
    with gzip.open(directory/"review.jsonl.gz") as stream:
        games = {game: inspect_case(game, source, stream, version) for game, source in sorted(pop["captures"].items())}
        require(next(stream, None) is None, "extra payment")
    require(all(file_digest(p) == h for p, h in pins.items()), "substituted order audit")

    def totals(rows):
        return {k: sum((Counter(games[g][k]) for g in rows), Counter())
                for k in ("work", "scores", "changes", "fills")}

    best = max(sorted(games), key=lambda g: games[g]["scores"]["live_supported"]-games[g]["scores"]["first_supported"])
    return dict(scope="same_existing_readers_excluding_aggregate", authority=False, version=version,
                games=games, totals=totals(games), omitted=best, without_best=totals(games.keys()-{best}),
                originals={p.name: h for p, h in pins.items()}, reviewed=report)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("history", type=Path)
    legacy_argument(parser)
    options = parser.parse_args()
    print(json.dumps(inspect(options.history, legacy=options.legacy_source), sort_keys=True,
                     separators=(",", ":"), allow_nan=False))
