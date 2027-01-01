"""Check omitted members without the producer's maximal-window algorithm.

Read the public archive, enumerate reachable observations and compute
which generators occur on *every* path. Only strict down-steps are
needed, since removing a self-loop cannot change the end state.
"""

from collections import Counter
from pathlib import Path
import argparse
import json

from scripts.v22_generated_reads import original
from scripts.v22_recursive_wholes import interface, readings
from scripts.v22_operational import require
from tests.bench.v22_whole_prefixes import history
from tests.bench.v22_whole_history import HISTORY


def mandatory(a, data):
    letters = [data.get(sites[0], frozenset()) for sites in a.members]
    # Incoming paths either require this generator or do not. Intersect
    # these requirements across *all* ways to reach the same state.
    paths = {a.states[0]: 0}
    both = {}
    for i in sorted(range(len(a.states)), key=lambda i: -len(a.states[i])):
        state, label = a.states[i], a.partition[i]
        need = paths[state]
        both[label] = both.get(label, need) & need
        if not state:
            continue
        for j, gen in enumerate(letters):
            new = state & gen
            if new != state:
                via = need | (1 << j)
                paths[new] = paths.get(new, via) & via
    require(len(paths) == len(a.states), "unreachable whole state")
    return {
        i: [j for j in a.paths[i] if not (both[a.partition[i]] >> j) & 1]
        for i in a.strict
    }


def check(a, data, i, omissions, entry):
    def expand(indices):
        return a.states[0].intersection(*(data[k] for k in indices))

    row = entry["proof"]
    old = a.decompose(i)
    alt = row["sites"]
    original_set = expand(old)
    changed = expand(alt)
    require(
        entry["sites"] == old
        and entry["output"] == sorted(original_set)
        and row["output"] == sorted(changed)
        and row["raw_equal"] is (changed == original_set)
        and original_set == a.states[i],
        "changed constituent witnesses",
    )
    require(
        any(data[a.members[j][0]] not in [data[p] for p in alt] for j in omissions),
        "alias or reordered decomposition",
    )
    outcomes = [bool(s & changed) for s in a.states]
    require(
        outcomes == [bool(s & original_set) for s in a.states]
        and entry["parents"] == len(outcomes)
        and entry["positives"] == sum(outcomes),
        "inconsistent parent",
    )
    require(
        len(alt) == len(set(alt)) == len(row["witnesses"]) == len(row["contexts"]) >= 2,
        "incomplete removal witnesses",
    )
    for member, key, context in zip(
        alt, row["witnesses"], row["contexts"], strict=True
    ):
        reduced = expand([x for x in alt if x != member])
        continuation = expand(context)
        require(
            key in continuation & reduced and not continuation & changed,
            "unobservable removal",
        )
    return Counter(
        substitutes=1,
        private_witnesses=len(alt),
        changed_support=int(not row["raw_equal"]),
        parents=len(outcomes),
        deep=int(max(len(old), len(alt)) >= 3),
        joint=sum(outcomes),
        no_joint=len(outcomes) - sum(outcomes),
    )


def review(source):
    counts = Counter()
    games = Counter()
    paths = sorted(HISTORY.glob("*.jsonl.gz"))
    for batch, tick, menu, command, frames in history():
        event = f"{batch[0]}/{tick}"
        counts.update(events=1, windows=len(frames) - 1)
        if len(frames) <= 2:
            continue
        sample = original(
            dict(event_id=event, before_ref=f"{batch[0]}/{tick - 1}"),
            list(command),
            frames[0],
            frames[1:],
        )
        a = interface(sample, 1)
        if not a.strict:
            continue
        counts.update(strict_events=1, strict=len(a.strict))
        data = readings(sample, 1)
        choices = mandatory(a, data)
        counts["substitute_events"] += any(choices.values())
        for i, omissions in choices.items():
            if not omissions:
                continue
            raw = source.readline()
            require(raw, "missing substitute")
            entry = json.loads(raw)
            require(
                (entry["game"], entry["number"], entry["command"], entry["event"])
                == (batch[0], tick, list(command), event),
                "different public input",
            )
            counts.update(check(a, data, i, omissions, entry))
            games[paths[batch[0] - 1].name[:4]] += 1
    require(
        counts["events"] == 6954
        and counts["windows"] == 19381
        and counts["strict"] == 1559
        and not source.read(1),
        "incomplete or extended exchange corpus",
    )
    return dict(counts=counts, substitutions_by_game=games, control=False)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("file", type=Path)
    with cli.parse_args().file.open("rb") as stream:
        print(json.dumps(review(stream), sort_keys=True))
