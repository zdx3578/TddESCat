"""独立核对一次缺答通知被屏蔽后的公开后继，不重发任何命令。"""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from copy import deepcopy
import json
from pathlib import Path

from scripts.v21_collect import save
from scripts.v22_finite_capabilities import DOMAIN, adjudicate, executable, pattern, plan_for
from scripts.v22_operational import digest, require


def counts(row):
    amounts = Counter()
    for a, b, c, n in row["rows"]:
        amounts[pattern((a, b, c))] += n
    return amounts


def definition(proofs):
    return executable(tuple(sorted(DOMAIN.index(k)+1 for k in proofs)))[1] if proofs else None


def append(proofs, row, suppressed=None):
    for key in counts(row):
        if key != suppressed:
            proofs[key].add((row["before"], row["event"]))
    return definition(proofs)


def outcome(proofs, row):
    """Plan once per distinct visible pair, settle only rows whose shape is known."""
    if not proofs:
        return None
    known = {DOMAIN.index(k)+1 for k in proofs}
    weights = Counter()
    for a, b, c, n in row["rows"]:
        weights[pattern((a, b))] += n
    needed = [0, 0]
    for (a, b), n in weights.items():
        plan = plan_for(([a], [b]), known)
        for j in range(2):
            needed[j] += n * plan["needed"][j]
    missing, totals = 0, [0]*3
    for key, n in counts(row).items():
        if key not in proofs:
            missing += n
            continue
        for i, value in enumerate(adjudicate(*key)):
            totals[i] += n * value
    return dict(definition=definition(proofs), sources=sorted({s for group in proofs.values() for s in min(group)}),
                needed=needed, open=[missing]*2, totals=totals, closed=[missing == 0]*2)


def expected(stream):
    # Independent reconstruction per trial. The original failure is still
    # in the public stream. Suppress only the notice for that one orbit.
    proofs = defaultdict(set)
    trials, calls = [], []
    events = set()
    for i, row in enumerate(stream):
        require(row["event"] not in events and (not i or row["at"] > stream[i-1]["at"]),
                "reordered or repeated occurrence")
        events.add(row["event"])
        paid = outcome(proofs, row)
        amounts = counts(row)
        if paid:
            for key in sorted(amounts.keys()-proofs.keys()):
                variant = deepcopy(proofs)
                muted = append(variant, row, key)
                later = []
                for other in stream[i+1:]:
                    positions = counts(other)[key]
                    alternative = outcome(variant, other)
                    after = append(variant, other)
                    later.append(dict(at=other["at"], event=other["event"], positions=positions,
                                      paid=alternative, after=after))
                    if positions:
                        break
                trials.append(dict(at=row["at"], event=row["event"], shape=list(key), positions=amounts[key],
                                   muted=muted, later=later))
        calls.append(dict(at=row["at"], event=row["event"], paid=paid, after=append(proofs, row)))
    return dict(calls=calls, trials=trials)


def summarize(trace):
    calls = {row["event"]: row for row in trace["calls"]}
    counts = Counter(trials=len(trace["trials"]), calls=sum(bool(c["paid"]) for c in calls.values()))
    details = []
    for trial in trace["trials"]:
        issued = calls[trial["event"]]
        category = trial["positions"]
        require(issued["paid"]["open"][0] >= category > 0 and issued["after"] != trial["muted"],
                "missing failure or unchanged definition")
        counts["first_open"] += category
        extra = [0, 0]
        restored = None
        for later in trial["later"]:
            current = calls[later["event"]]
            original, muted = current["paid"], later["paid"]
            require(later["at"] > trial["at"] and original["definition"] != muted["definition"],
                    "change not tied to a later use")
            extra = [cost + m - n for cost, m, n in zip(extra, muted["needed"], original["needed"], strict=True)]
            n = later["positions"]
            require([m-o for m, o in zip(muted["open"], original["open"], strict=True)] == [n, n],
                    "unexpected effect outside suppressed role")
            require((current["after"] == later["after"]) == bool(n), "wrong restoration time")
            if n:
                restored = dict(event=later["event"], at=later["at"], positions=n,
                                closed=all(original["closed"]), after=current["after"])
                counts.update(reappeared=1, positions=n, settled=int(restored["closed"]),
                              still_partial=int(not restored["closed"]))
        if not restored:
            counts["no_reappearance"] += 1
        counts.update(extra_relative=extra[0], extra_joint=extra[1])
        details.append(dict(at=trial["at"], event=trial["event"], shape=trial["shape"],
                            failed=category, previous=issued["paid"]["definition"], changed=issued["after"],
                            muted=trial["muted"], extra=extra, later=len(trial["later"]), restored=restored))
    return dict(counts=dict(counts), details=details)


def verify(source, native, feedback, binding):
    require(digest(source["rows"]) == source["binding"]["inputs"], "changed prior examples")
    require(digest(native) == binding["result"] and source["target"] == binding["target"], "unverified lineage")
    header = {k: v for k, v in binding.items() if k not in ("result", "compared", "prefixes", "target")}
    require(all(digest(obj["binding"]) == digest(header) for obj in (source, native, feedback)), "unbound run")
    trace = expected(source["rows"])
    require(digest(dict(binding=header, **trace)) == digest(feedback), "substituted notification timeline")
    for call, published in zip(trace["calls"], native["results"], strict=True):
        require(call["at"] == published["at"] and call["after"] == published["definition"], "unpaid release")
    return dict(game=binding["game"], producer=binding["producer"], prefixes=binding["prefixes"],
                inputs=binding["inputs"], report=digest(feedback), **summarize(trace))


def read(path):
    return json.loads(path.read_bytes())


def run(cohort, directories):
    # Native directories can have the same name on different hosts. Match by
    # the complete input history and require each sealed record exactly once.
    by_digest = {r["inputs"]: r for r in cohort["records"]}
    require(len(by_digest) == len(cohort["records"]) == cohort["streams"], "ambiguous source")
    games, distinct, raw = [], {}, Counter()
    for path in directories:
        source = read(path/"inputs.json")
        key = source["binding"]["inputs"]
        require(key in by_digest, "unlisted or repeated source")
        game = verify(source, read(path/"native.json"), read(path/"feedback.json"), by_digest.pop(key))
        games.append(game)
        raw.update(game["counts"])
        counts = distinct.setdefault(game["prefixes"], game["counts"])
        require(counts == game["counts"], "conflicting results for repeated prefix stream")
    require(not by_digest, "missing source")
    unique = Counter()
    for counts in distinct.values():
        unique.update(counts)
    return dict(cohort=digest(cohort), raw=dict(raw), unique_streams=dict(unique), games=games)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--cohort", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("directories", type=Path, nargs="+")
    args = parser.parse_args()
    require(not args.output.exists(), "output exists")
    result = run(read(args.cohort), args.directories)
    save(args.output, result)
    print(json.dumps(result["unique_streams"], sort_keys=True))
