"""Independent accounting from two sealed method ledgers, including counterfactual rivals."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

from scripts.v22_failure_algebra import require


def contest(issue, paid, accounts):
    """Reprice only the one assigned probe. Do not count agreeing aliases as votes."""
    trial = issue.get("competition")
    result = paid.get("competition")
    if not trial:
        require(not result, "phantom method experiment")
        return issue["answer"]
    groups = {}
    action = issue["command"][0]
    methods, targets = set(), {issue["answer"]}
    for names, owner, _, rows, answer, prior in trial["groups"]:
        require(len(names) == len(set(names)) and not methods.intersection(names)
                and answer not in targets and owner in names and rows > 0, "unmerged competitor")
        key = tuple(names)
        credit = accounts.get((action, key), [0]*5)
        require(credit == prior, "wrong prior utility")
        methods.update(names)
        targets.add(answer)
        groups[key] = (answer, rows, (credit[1]-credit[2])/(1+credit[4]))
    check = tuple(trial["probe"])
    require(check in groups and result, "missing method probe")

    def reopen(drop):
        eligible = (k for k, (_, _, v) in groups.items() if k != drop and v > 0)
        key = max(eligible, key=lambda k: (groups[k][2], -groups[k][1]), default=None)
        return (list(key), groups[key][0]) if key else (None, issue["answer"])

    chosen, answer = reopen(None)
    reopened, rival = reopen(check)
    require(chosen == trial["selected"] and answer == trial["answer"] and reopened == trial["without"],
            "winner or withdrawn alternative was not reopened")
    if paid["status"] == "boundary":
        require(result == {"status": "boundary"}, "boundary credited")
        return answer
    nominee, work, _ = groups[check]
    true = paid["outcome"]
    hit, other = nominee == true, rival == true
    require(nominee != rival and result["correct"] == (true == answer) and result["work"] == work
            and result["probe_correct"] == hit and result["alternative_correct"] == other
            and result["group"] == list(check) and result["exclusive"] == (len(check) == 1)
            and result["charged"] == paid["novel"], "misassigned method contribution")
    if paid["novel"]:
        credit = accounts.setdefault((action, check), [0]*5)
        for i, val in enumerate((1, hit and not other, other and not hit, hit, work)):
            credit[i] += int(val)
    return answer


def entries(report, journal):
    seen = set()
    for archive in report["archives"]:
        digest = sha256()
        issue, segment, accounts = None, None, {}
        while journal.tell() < archive["end"]:
            raw = journal.readline()
            require(raw, "truncated archive")
            digest.update(raw)
            row = json.loads(raw)
            if row["kind"] == "review":
                require(issue is None, "review before settlement")
                continue
            record = row["record"]
            if row["kind"] == "issue":
                require(issue is None, "duplicate issue")
                if row["segment"] != segment:
                    accounts = {}
                    segment = row["segment"]
                issue = record
                continue
            require(row["kind"] == "receipt" and issue is not None and issue["event"] == record["event"]
                    and segment == row["segment"], "unbound receipt")
            key = issue["before"], tuple(issue["command"])
            fresh = key not in seen
            seen.add(key)
            selector = contest(issue, record, accounts)
            before, cmd = key
            if record["status"] != "boundary":
                true = record["outcome"]
                forecasts = issue["recall"]["answers"]
                require((true != before) == bool(record["changed"]) and forecasts["active"] == issue["answer"]
                        and {k: v == true for k, v in forecasts.items()} == record["recall"]["correct"],
                        "outcome drift")
                identity = archive["batch"], archive["name"], row["step"], cmd, before, true
                answers = dict(forecasts, competition=selector)
                if "consensus" in issue:
                    answers["consensus"] = issue["consensus"]["answer"]
                    hit = answers["consensus"] == true
                    require(record["consensus"] == dict(correct=hit, net=int(hit)-int(true == issue["answer"])),
                            "unearned consensus")
                yield identity, fresh, answers, record
            issue = None
        require(issue is None and archive["end"] == journal.tell() and digest.hexdigest() == archive["signed"],
                "unsealed archive")
    require(not journal.read(1), "unbound trailing commands")


def delta(a, b, true):
    return Counter(inputs=1, replaced=int(a != b), added=int(a != b == true), lost=int(b != a == true),
                   wrong_to_wrong=int(a != true and b != true and a != b), net=int(b == true)-int(a == true))


def compare(left, right):
    full, limited = [json.loads(path.read_bytes()) for path in (left, right)]
    require(full["choice"] == "compare" and limited["choice"] == "schedule"
            and full["index"] == limited["index"] and full["native"]["versions"] == limited["native"]["versions"]
            and full["native"]["verifier"] == limited["native"]["verifier"], "different programs or inputs")
    totals, metrics, cases = defaultdict(Counter), Counter(), {}
    windows = [Counter(), Counter()]
    with left.with_suffix(".ledger").open("rb") as first, right.with_suffix(".ledger").open("rb") as second:
        for a, b in zip(entries(full, first), entries(limited, second), strict=True):
            require(a[:2] == b[:2], "different public histories")
            identity, fresh, issued, receipt = a
            _, _, deferred, paid = b
            batch, filename, step, command, _, true = identity
            metrics["aligned"] += 1
            require(all(issued[k] == deferred[k] for k in
                        ("active", "retrieval", "replay", "split", "reactivated", "extracted")),
                    "suppressed unrelated history")
            evidence = paid["sources"].get("demand", {})
            if "covered_by" in evidence:
                require(deferred["competition"] == true != deferred["active"]
                        and paid["problem"]["cause"] != "selection", "unpaid deferral")
                metrics["deferred"] += 1
                metrics["deferred_fresh"] += int(fresh)
            if not fresh:
                continue
            metrics["fresh"] += 1
            for hits, forecasts in zip(windows, (issued, deferred), strict=True):
                hits.update({k: int(v == true) for k, v in forecasts.items()})
            for name in issued:
                totals["schedule/" + name].update(delta(issued[name], deferred[name], true))
            for name in ("competition", "same_type", "reactivated", "generated", "replay"):
                totals["vs_split/" + name].update(delta(issued["split"], issued[name], true))
            task = (receipt["recall"]["demand"] or {}).get("task", "no_failure")
            for name in ("generated", "split", "competition"):
                change = delta(issued["active"], issued[name], true)
                totals["task/" + task + "/" + name].update(change)
                direction = "added" if change["added"] else "lost"
                if change[direction]:
                    cases.setdefault(name + "/" + direction, dict(batch=batch, archive=filename,
                                      step=step, command=command, task=task, target=true))
    for summary, counts in zip((full, limited), windows, strict=True):
        require(metrics["fresh"] == summary["coverage"]["fresh"]
                and metrics["aligned"] == summary["coverage"]["aligned"]
                and all(summary["totals"]["all/" + k]["correct"] == v for k, v in counts.items()),
                "incomplete ledger comparison")
    require(metrics["deferred"] == limited["work"]["reader"].get("avoided_fits", 0), "unpaid or missed job")
    return dict(counts=metrics, comparisons=totals, examples=cases)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("full", type=Path)
    parser.add_argument("scheduled", type=Path)
    args = parser.parse_args()
    print(json.dumps(compare(args.full, args.scheduled), sort_keys=True))
