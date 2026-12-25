"""Reconcile new context writes with precommitted targets and their actual alternatives."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

from v21_progress_audit import checked_events, require
from v21_rival_audit import audit, target_hits


def subset_score(indices, selected, other):
    if not indices:
        return Counter()
    if selected is None or other is None:
        return Counter(groups=1, boundary=1)
    return Counter(groups=1, comparable=1, sites=len(indices), hits=len(indices & selected),
                   unique_sites=len((indices & selected) - other),
                   selected_all=int(indices <= selected),
                   strict_unique=int(indices <= selected and indices.isdisjoint(other)))


def check(live, paired):
    # First verify all commits, terminal outcomes, replays, digests and scores.
    verified = audit(live, paired)
    summary = json.loads((live / "identity.json").read_bytes())
    by_subset = defaultdict(Counter)
    partition = defaultdict(Counter)
    for game in summary["games"]:
        name = game + ".jsonl.gz"
        alternatives = (event for event in checked_events(paired / name, sha256()) if event["kind"] == "intervention")
        previous = pending = None
        for event in checked_events(live / name, sha256()):
            if event["kind"] == "dispatch":
                pending = event["value"]
            if event["kind"] != "receipt":
                continue
            selected = event["value"]
            if pending:
                route = pending["route"]
                context = route["context"]
                spatial = context["spatial"]
                choice = spatial["choice"]
                sources = spatial["sources"] + choice["positive"] + choice["negative"]
                require(set(sources) <= set(pending["forecast"]["reads"]) and
                        all(int(source) < event["number"] for source in sources), "uncommitted context source")
                require(all(previous["frame"][-1][row][column] == value
                            for column, row, value in choice["guards"]), "unsatisfied guard")
                shifted = set(map(tuple, spatial["added"]))
                local = set(map(tuple, context["local_edits"]))
                extra = shifted | local
                forecast = {tuple(edit[1:]) for edit in pending["forecast"]["edits"] if edit[0] == 0}
                require(not shifted & local and extra <= forecast and
                        not {edit[:2] for edit in extra} & set(map(tuple, spatial["ambiguous"])), "write mismatch")
                require(not {tuple(edit[1:]) for edit in route["clock"]} & extra, "clock overlap")
                target = route["target"]
                if target:
                    alternative = next(alternatives)
                    require(alternative["step"] == event["number"], "misaligned trial")
                    first = target_hits(previous, selected, pending["action"], target)
                    other = target_hits(previous, dict(alternative["header"], frame=alternative["frame"]),
                                        route["baseline"], target)
                    complete = set(range(len(target)))
                    part = {index for index, edit in enumerate(target) if tuple(edit[1:]) in extra}
                    category = "previous" if not part else "new" if part == complete else "mixed"
                    partition[category].update(subset_score(complete, first, other))
                    for label, writes in (("spatial", shifted), ("local", local), ("combined", extra)):
                        indices = {index for index, edit in enumerate(target) if tuple(edit[1:]) in writes}
                        by_subset[label].update(subset_score(indices, first, other))
            pending, previous = None, selected
        require(next(alternatives, None) is None, "extra intervention")
    total = sum(partition.values(), Counter())
    for key in ("groups", "comparable", "sites", "strict_unique", "selected_all"):
        require(verified["totals"][key] == total[key], "incomplete partition")
    return dict(full_targets=partition, new_targets=by_subset, totals=verified["totals"])


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("live", type=Path)
    parser.add_argument("paired", type=Path)
    args = parser.parse_args()
    print(json.dumps(check(args.live, args.paired), indent=2, sort_keys=True))
