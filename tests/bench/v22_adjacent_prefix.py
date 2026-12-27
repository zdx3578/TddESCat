"""Extract archived alternative commands only after checking each raw ledger."""
import argparse
import json
from pathlib import Path

from tests.bench.v21_common_online import audit, binding, classify, image, require


def prefix(public, file):
    rows = []
    count = 0

    def collect(event, decision, _, prior, actual):
        nonlocal count
        command = binding(event["action"])
        ticket = decision.get("adjacent_effect") if command[0] else None
        if command[0]:
            count += 1
            choices = ticket["route"]["commands"] if ticket else []
            for action, x, y in choices:
                require(action in prior["available_actions"], "illegal alternative")
                require((0 <= x < 64 and 0 <= y < 64) if action == 6 else x == y == -1, "bad parameters")
            rows.append(dict(step=count, commands=choices))
        boundary = classify(prior, event, actual) if command[0] else "reset"
        rows.append(dict(event=event["event_id"], command=command, boundary=boundary,
                         menu=actual["available_actions"], frames=[image(f).tobytes().hex() for f in actual["frame"]]))

    audit(public, on_receipt=collect)
    require(count > 0, "no paid commands")
    print(json.dumps(dict(game=public.parent.name, count=count)), file=file)
    for row in rows:
        print(json.dumps(row, separators=(",", ":")), file=file)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("public", nargs="+", type=Path)
    args = parser.parse_args()
    with args.output.open("x") as stream:
        for path in args.public:
            prefix(path, stream)
