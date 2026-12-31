"""Pair two signed prefix streams and invert only the part-coordinate extension."""
from collections import Counter
import gzip
import json
from pathlib import Path
import sys

from scripts.v22_operational import digest, require


def checked(row):
    require(row["seal"] == (digest([row["plan"], row["image"]]) if row["plan"] else None)
            and row["measured"] == (digest(row["result"]) if row["result"] else None), "changed prefix")


def restore(item, seen, count, failures):
    models = (item["plan"] or {}).get("models", [])
    details = (item["result"] or {}).get("details", []) if item["ok"] else [None]*len(models)
    active = False
    for model, result in zip(models, details, strict=True):
        if result is not None:
            require(result["id"] == model["id"], "wrong component")
        trial = model.get("coupling") or {}
        paid = (result or {}).get("coupling") or {}
        evidence = paid.pop("refined", None)
        for call in trial.get("hypotheses", []):
            meta = call.pop("refinement", None)
            if not meta:
                continue
            active = True
            count["calls"] += 1
            ref = meta.pop("ref")
            old = meta["old"]
            indices = call["slots"]
            require(call["command"] == item["command"] and ref == digest([
                call["command"], indices, call["conditional"], call["parts"], meta])
                and meta["authority"] is False and meta["version"] == 1, "detached refinement")
            require(sorted(set(indices)) == indices and indices and 0 < indices[0] <= indices[-1] <= len(seen)
                    and [seen[i-1] for i in indices] == meta["events"]
                    and set(indices) <= set(trial["positive"]+trial["negative"]), "invalid history")
            require(len(set(meta["labels"])) > 1 and (old is None or old is call["conditional"]),
                    "changed prior answer")
            for proof in (meta["precise"], meta["general"], (meta["anchored"] or {}).get("proof")):
                if proof is None:
                    continue
                for alt in proof["alternatives"]:
                    require(all(1 <= j <= len(indices) for j in alt["support"])
                            and (alt["answer"] is None) == (not alt["support"]) and
                            len(alt["key"]) == len(alt["deletions"]) and all(
                                1 <= a < b <= len(indices) for a, b in alt["deletions"]), "no support or deletion")
            count[meta["precise"]["status"]] += 1
            absolute = meta["anchored"]
            require((absolute is not None) == (meta["precise"]["status"] == "inseparable")
                    and (not absolute or (absolute["authority"] is False and call["parts"] is None)),
                    "opened absolute coordinates without conflict")
            if result is not None:
                require(paid and evidence and evidence["ref"] == ref and evidence["authority"] is False,
                        "lost settlement")
                require(evidence["known"] == (None not in paid["parts"]) and
                        evidence["positions"] is paid["separate"] and
                        evidence["conditional"] is (paid["coupled"] if old is None else None), "different score")
                candidate = (absolute or {}).get("candidate")
                require(evidence["absolute"] is (None if not evidence["known"] or candidate is None else
                                                  candidate == paid["parts"]), "unbound expanded score")
                if call["parts"] is not None:
                    require(call["conditional"] in (None, len(set(map(tuple, call["parts"]))) == 1),
                            "incompatible coarse answer")
                for metric in ("conditional", "positions", "absolute"):
                    count[metric+"_"+str(evidence[metric])] += 1
                    if evidence[metric] is False:
                        failures.append(dict(serial=item["total"], metric=metric, command=call["command"],
                                             claimed=call["parts"], absolute=candidate, actual=paid["parts"],
                                             events=meta["events"]))
                evidence = None
                paid["coupled"] = None if old is None or paid["observed"] is None else old == paid["observed"]
                paid["separate"] = None
            call.update(conditional=old, parts=None)
        require(evidence is None, "unmatched receipt")
    if active:
        count["dispatches_with_calls"] += 1
        item["seal"] = digest([item["plan"], item["image"]])
        if item["result"] is not None:
            item["measured"] = digest(item["result"])


def compare(previous, current, limit):
    paths = sorted(current.glob("*.jsonl.gz"))
    require(len(paths) == 25 and [f.name for f in paths] == sorted(f.name for f in previous.glob("*.jsonl.gz")),
            "incomplete game pair")
    games, totals = {}, Counter()
    for path in paths:
        seen, count, failures = [], Counter(), []
        with gzip.open(previous/path.name) as old, gzip.open(path) as new:
            for serial in range(1, limit+1):
                base, item = json.loads(next(old)), json.loads(next(new))
                checked(item)
                checked(base)
                restore(item, seen, count, failures)
                require(item["total"] == serial and digest(item) == digest(base), "changed unrelated behavior")
                count["dispatches"] += 1
                if item["ok"]:
                    count["continuous"] += 1
                    seen.append(str(serial))
                else:
                    seen.clear()
            require(not old.read(1) and not new.read(1), "extra dispatch")
        if count["calls"]:
            games[path.name[:4]] = dict(stats=count, failures=failures)
        totals.update(count)
    return dict(total=totals, games=games)


if __name__ == "__main__":
    print(json.dumps(compare(Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3])), sort_keys=True))
