"""Follow a refuted same-displacement claim into subsequent signed member calls."""
from collections import Counter
import gzip
import json
from pathlib import Path
import sys

from scripts.v22_operational import digest, require


def compare(previous, current, limit):
    counts, per_game, failures = Counter(), {}, []
    paths = sorted(current.glob("*.jsonl.gz"))
    require(len(paths) == 25 and [f.name for f in paths] == sorted(f.name for f in previous.glob("*.jsonl.gz")),
            "missing comparison game")
    for path in paths:
        game = path.name[:4]
        lost, seen, local, slot = {}, set(), Counter(), 0
        with gzip.open(previous/path.name) as old, gzip.open(path) as new:
            for serial in range(1, limit+1):
                item = json.loads(next(new))
                links = item.pop("relations", [])
                require(item["total"] == serial and item == json.loads(next(old)), "changed signed opportunity")
                local["dispatches"] += 1
                if not item["ok"]:
                    require(not links, "cross-boundary relation")
                    lost.clear()
                    seen.clear()
                    slot = 0
                    continue
                slot += 1
                local["continuous"] += 1
                local["events"] += int(bool(links))
                active = {x["id"]: x for x in links}
                require(len(active) == len(links), "double attribution")
                for m, row in zip(item["plan"]["models"], item["result"]["details"], strict=True):
                    require(m["id"] == row["id"], "detached payment")
                    key = m["id"], m["born"]
                    link = active.pop(m["id"], None)
                    if link:
                        body = {k: v for k, v in link.items() if k != "seal"}
                        require(link["authority"] is False and link["event"] == str(serial)
                                and link["ref"] == m["evidence"]["ref"] and link["command"] == item["command"]
                                and link["seal"] == digest(body) and m["state"] == "ready", "unbound relation")
                        local.update(relations=1, joins=int(bool(link["join"])), splits=int(bool(link["split"])),
                                     both=int(bool(link["join"] and link["split"])),
                                     unresolved_parts=int(None in link["parts"]))
                        if link["join"]:
                            require(link["same"] and link["join"]["step"] == row["actual"], "wrong support step")
                            for block in link["join"]["blocks"]:
                                local[block["status"]] += 1
                        if link["split"]:
                            require(link["split"]["split"]["status"] == "complete", "uncertain separation")
                    actual, frozen = row.get("coupling"), m.get("coupling")
                    if key in lost:
                        mark = lost[key]
                        require(frozen and mark["slot"] in frozen["negative"] and not frozen["unconditional"]
                                and actual and actual["same"] is None, "loss incorrectly restored")
                        match = [h for h in frozen["hypotheses"] if h["command"] == item["command"]]
                        if match and mark["slot"] in match[0]["slots"]:
                            require(all(j < slot for j in match[0]["slots"]), "future conditional source")
                            local["later_calls"] += 1
                            for name in ("coupled", "separate"):
                                local[name + "_" + str(actual[name])] += 1
                            selected = match[0]
                            labels = {i: True for i in frozen["positive"]}
                            labels.update({i: False for i in frozen["negative"]})
                            states = {labels[j] for j in selected["slots"]}
                            expected = next(iter(states)) if len(states) == 1 else None
                            require(expected is selected["conditional"], "different pre-action hypothesis")
                            other = {labels[j] for j in selected["slots"] if j != mark["slot"]}
                            without = next(iter(other)) if len(other) == 1 else None
                            answer, truth = actual["coupled"], actual["observed"]
                            require(answer is (None if expected is None or truth is None else truth == expected),
                                    "changed conditional outcome")
                            if expected is not None and truth is not None:
                                if mark["first_answer"] is None:
                                    mark["first_answer"] = serial
                                    local["answered_revisions"] += 1
                                local["old_correct"] += int(truth)
                                local["gain"] += int(answer and not truth)
                                local["loss"] += int(not answer and truth)
                                local["retained_without"] += int(without is not None)
                                local["needed_correct"] += int(without is None and answer)
                                local["needed_wrong"] += int(without is None and not answer)
                            elif without is not None and truth is not None:
                                local["conflict_withheld"] += 1
                                local["withheld_correct"] += int(without == truth)
                            if key not in seen:
                                mark["first_call"] = serial
                                seen.add(key)
                                local["called_revisions"] += 1
                    if not actual or actual["same"] is not False:
                        continue
                    require(key not in lost and frozen["unconditional"] and frozen["positive"]
                            and not frozen["negative"], "no prior common motion")
                    local["counterexamples"] += 1
                    require(link and link["split"], "lost member conflict")
                    mark = dict(game=game, step=serial, slot=slot, action=item["command"], body=m["id"],
                                origin=m["evidence"]["ref"], positions=link["parts"], witness=link["seal"],
                                joined=link["same"], first_call=None, first_answer=None)
                    lost[key] = mark
                    failures.append(mark)
                    local["preserved"] += int(link["same"])
                require(not active, "unpaid relation")
            require(next(new, None) is next(old, None) is None, "trailing payment")
        if local["relations"]:
            per_game[game] = local
        counts.update(local)
    require(counts["continuous"] == {300: 6954, 50: 1235}[limit], "incomplete history")
    return dict(total=counts, games=per_game, first=failures, control=False)


if __name__ == "__main__":
    print(json.dumps(compare(Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3])), sort_keys=True))
