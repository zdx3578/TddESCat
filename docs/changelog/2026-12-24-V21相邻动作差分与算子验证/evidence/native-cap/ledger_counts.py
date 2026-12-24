"""Group previously stored observations and settlements. No solver or simulation."""
from collections import Counter, defaultdict
from pathlib import Path
import gzip
import json
import sys


def archived_breakdown(directory):
    counts = defaultdict(Counter)
    by_action = defaultdict(Counter)
    repetitions = Counter()
    for path in sorted(directory.glob("*.jsonl.gz")):
        previous = None
        frame = None
        inputs = defaultdict(set)
        with gzip.open(path, "rb") as lines:
            for line in lines:
                record = json.loads(line)
                value = record["value"]
                if record["kind"] == "dispatch":
                    action = tuple(value["action"])
                    binding = frame, action
                if record["kind"] == "receipt":
                    frame = tuple(map(bytes, value["frame"][-1]))
                if record["kind"] != "settlement":
                    continue
                if not value.get("continuous"):
                    previous = None
                    inputs.clear()
                    continue
                if previous is None:
                    group = "start"
                elif not previous["changed"]:
                    group = "empty_predecessor"
                elif not value["predicted"]:
                    group = "no_net_output"
                elif value["wrong"]:
                    group = "wrong_output"
                else:
                    group = "only_correct_output"
                counts[group].update(steps=1, nonempty=int(value["changed"] > 0),
                                     **{name:value[name] for name in ("changed","hits","wrong","missed")})
                by_action[action[0]][group] += value["missed"]
                endpoints = inputs[binding]
                if endpoints:
                    repetitions["recurring_input"] += 1
                    if len(endpoints) > 1:
                        repetitions["prior_disagreement"] += 1
                    if frame not in endpoints:
                        repetitions["new_endpoint"] += 1
                endpoints.add(frame)
                previous = value
    return dict(groups=counts, missed_by_action=by_action, recurrences=repetitions)


root = Path(sys.argv[1])
print(json.dumps({name:archived_breakdown(root/name) for name in ("third","second","first")}, indent=2))
