"""Issue-only export. The current reply is never consumed until the current row is written."""

import argparse
from collections import Counter
from hashlib import sha256
from pathlib import Path

from tests.bench.v21_control_cap_inputs import SERIES, writer
from tests.bench.v21_control_protocol import (
    RESET, Forecast, Receipt, canonical, checked_edits, digest, documents, eligible, identity, legal, require,
    save, validate_reply,
)


# Published protocol-41 pre-dispatch candidate forecasts, not its measured outcomes.
DIRECT = "5c40441e3e1b89ec0bf14dcbba349f1fee558cd6a2ab1732076c833074a73159"
SCHEMA = "cross-control-opportunities-v1"


def local(before, signed, row):
    """Rebind every pre-existing local prediction, preserving silence and witnessed holds."""
    require((signed["capture"], signed["step"], signed["input"]) == (row["game"], row["step"], row["image"])
            and all(signed[k] == row[k] for k in ("action", "baseline", "commands"))
            and checked_edits(signed["target"], before) == tuple(map(tuple, row["target"])), "changed local problem")
    commands = row["commands"] if row["target"] else []
    require([f["command"] for f in signed["forecasts"]] == commands, "changed local candidate order")
    result = []
    sources = {str(i) for i in range(row["first"], row["step"])}
    for f in signed["forecasts"]:
        p = Forecast.parse(f, before, sources)
        result.append(dict(command=f["command"], status=p.status, edits=[[0, *r] for r in sorted(p.edits)],
                           held=[[0, *r] for r in sorted(p.held)], reads=sorted(map(int, f["reads"])), programs=[]))
    require((not commands and signed["selected"] is None) or signed["selected"] in commands,
            "unlicensed local selection")
    return dict(forecasts=result, selected=signed["selected"])


def opportunities(filename, game, stream, previous):
    history = documents(filename)
    before = None
    first = segment = step = 0
    prefix = b""
    for item in history:
        if item["kind"] == "window":
            continue
        if before is None or before.state[0] == "GAME_OVER":
            require(item["kind"] == "reset" and item["number"] == step, "missing reset")
            action = RESET
        else:
            step += 1
            require(item["kind"] == "dispatch" and item["number"] == step, "missing dispatch")
            route = item["value"]["route"]
            action = legal(item["value"]["action"], before)
            baseline = legal(route["baseline"], before)
            commands = [legal(c, before) for c in route["commands"]]
            target = checked_edits(route["target"], before)
            require(action in commands and baseline in commands and len(set(commands)) == len(commands)
                    and (action != baseline) == bool(target) == route["changed"]
                    and (not target or all(c[0] in range(1, 7) for c in commands)), "invalid original offer")
            issue = dict(stream=stream, game=game, step=step, first=first, segment=segment, prefix=prefix.hex(),
                         image=sha256(before.image).hexdigest(), before=before.image.hex(),
                         extent=[before.height, before.width], menu=before.menu, action=list(action),
                         baseline=list(baseline), target=list(map(list, target)), commands=list(map(list, commands)))
            issue["local"] = local(before, next(previous), issue)
            yield issue
        receipt = next(history)
        settled = next(history)
        require(receipt["kind"] == "receipt" and settled["kind"] == "settlement"
                and receipt["number"] == settled["number"] == step and item["time_ns"] < receipt["time_ns"],
                "crossed public receipt")
        actual = Receipt.archived(receipt["value"], action, before)
        validate_reply(actual, action)
        if before is None or before.state[1] != actual.state[1]:
            first = step
        if before is None or not eligible(before, action, actual):
            segment = step
        prefix = sha256(prefix+canonical(action)+actual.fingerprint()).digest()
        before = actual


def export(joint, signed, output):
    require(digest(signed) == DIRECT, "changed pre-dispatch archive")
    archive = identity(joint)
    games = archive["games"]
    previous = documents(signed)
    totals = Counter()
    rows = Counter()
    output.mkdir(parents=True)
    target = output/"public.jsonl.gz"
    with writer(target) as write:
        for j, game in enumerate(games, 1):
            stream = (SERIES[:-1].index("joint"))*len(games)+j
            source = joint/"live"/(game+".jsonl.gz")
            for row in opportunities(source, game, stream, previous):
                rows[game] += 1
                totals.update(dispatch=1, target=int(bool(row["target"])), isolated=int(row["action"][0] == 7),
                              forecasts=len(row["local"]["forecasts"]))
                totals.update(f["status"] for f in row["local"]["forecasts"])
                write(row)
    require(next(previous, None) is None and set(rows) == set(games)
            and all(n == archive["ordinary_actions"] for n in rows.values()), "lost or extra opportunity")
    report = dict(schema=SCHEMA, file=digest(target), source=digest(Path(__file__)), local=DIRECT,
                  games=games, totals=totals, streams=list(SERIES[:-1]))
    save(output/"public.json", report)
    print(report["file"], totals)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("joint", "signed", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    export(args.joint, args.signed, args.output)
