"""Control queries from sealed pre-action material only. No intervention output is imported."""

from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from tests.bench.v21_control_cap_inputs import REGISTER, read, records
from tests.bench.v21_control_protocol import Forecast, Receipt, checked_edits, digest, legal, require
from tests.bench.v21_cross_control_public import DIRECT
from tests.bench.v21_cross_control_sources import unresolved


ARMS = ("local", "projection", "shared", "revised")
PUBLIC = "c457a1f12556873c9d979c613ffa6e14d71e60604e3894565028b0a6ea0c8983"


def family(game):
    return game.split("-", 1)[0]


def opening(row):
    height, width = row["extent"]
    image = bytes.fromhex(row["before"])
    require(len(image) == height*width and sha256(image).hexdigest() == row["image"], "incorrect pre-action frame")
    return Receipt(dict(available_actions=row["menu"]), height, width, image)


@dataclass(frozen=True)
class SourceIndex:
    names: dict
    events: dict
    commands: dict
    first: dict


def catalogue(public, inputs):
    require(digest(public/"public.jsonl.gz") == PUBLIC and read(public/"public.json")["local"] == DIRECT,
            "changed public issue export")
    registry = read(inputs/"inputs.json")
    require(registry["register"] == REGISTER and registry["public"] == PUBLIC
            and all(digest(inputs/p) == sha for p, sha in registry["files"].items()), "changed source fold")
    rows, names, commands, first = {}, {}, {}, {}
    for key, game in registry["names"].items():
        stream = int(key)
        names[stream] = game
        data = records(inputs/(key+".jsonl.gz"))
        header = next(data)
        require((header["game"], header["stream"]) == (game, stream), "unbound training capture")
        for issue in data:
            answer = next(data)
            require(issue["kind"] == "issue" and answer["kind"] == "reply"
                    and issue["step"] == answer["step"], "unbound example")
            if answer["continuous"]:
                require(issue["command"][0] in range(1, 7), "isolated training evidence")
                name = stream, game, issue["step"]
                require(name not in rows, "duplicate source")
                rows[name] = sha256((family(game)+issue["root"]).encode()).hexdigest()
                command = tuple(issue["command"])
                commands[name] = command
                first.setdefault((stream, command), issue["step"])
    return SourceIndex(names, rows, commands, first)


def check_application(row, known):
    data = row["bindings"]
    stream, step, command = data["stream"], data["step"], data["command"]
    require(type(stream) is type(step) is int and stream in known.names and step > 0 and
            family(known.names[stream]) == row["family"] and isinstance(command, list)
            and len(command) == 3 and all(type(i) is int for i in command)
            and 1 <= command[0] <= 6 and row.get("arm", data.get("arm")) in ARMS[2:],
            "invalid application address")
    reader = data["reader"]
    require(type(reader) is int and reader == step-1 and
            known.commands.get((stream, known.names[stream], reader)) == tuple(data["previous"]),
            "unmeasured local predecessor")
    for field in ("first_program", "first_binding", "first_command"):
        witness = row[field]
        require(witness is None or (type(witness) is int and 0 < witness < step
                                   and (stream, known.names[stream], witness) in known.events),
                "future, crossed or absent target reading")
    example = known.first.get((stream, tuple(command)))
    require(row["first_command"] == (example if example is not None and example < step else None),
            "incorrect first local command")
    if row["first_binding"] is not None:
        require(row["first_program"] is not None and row["first_program"] <= row["first_binding"],
                "first binding predates supporting program")


def program_manifest(programs, known):
    bank = {}
    for row in programs:
        key = row["id"]
        require(type(key) is str and key and key not in bank
                and isinstance(row["family"], str) and row["family"]
                and isinstance(row["bindings"], dict) and row["bindings"]
                and isinstance(row["conditions"], (dict, list))
                and isinstance(row["sources"], list) and row["sources"], "incomplete program identity")
        for name in row["sources"]:
            stream, game, step = name
            require(type(stream) is type(step) is int and type(game) is str and tuple(name) in known.events
                    and family(game) != row["family"], "cross-family leak or unknown source")
        check_application(row, known)
        bank[key] = row
    return bank


def prior_projection(folder, inputs, catalogue):
    header = read(folder/"projection.json")
    require(header["source"] == digest(Path(__file__).with_name("v21_cross_control_projection.jl"))
            and header["inputs"] == digest(inputs/"inputs.json"), "different projection")
    lookup = {}
    for item in records(folder/"evidence.jsonl.gz"):
        name = item["game"], item["key"]
        require(name not in lookup and item["kind"] in ("projection", "obstruction"), "unbound projection key")
        for source in item["rows"]:
            address = source["stream"], source["game"], source["step"]
            require(family(source["game"]) != family(item["game"]) and catalogue.events.get(address) == source["root"],
                    "unknown or leaked projection supplier")
        lookup[name] = item
    return lookup


def projected(row, received, evidence, cost):
    require((received["game"], received["stream"], received["step"], received["floor"]) ==
            (row["game"], row["stream"], row["step"], row["segment"]), "unbound projection prefix")
    gaps = {v["index"]: set(v["sites"]) for v in unresolved(row)}
    targets = {y*row["extent"][1]+x: [0, x, y, a, a] for x, y, a, _ in row["target"]}
    result = [dict(f, held=f["held"][:], reads=f["reads"][:]) for f in row["local"]["forecasts"]]
    for query in received["results"]:
        index = query["index"]
        source = evidence[row["game"], query["key"]]
        positions = set(query["pixels"])
        require(positions and len(positions) == len(query["pixels"]) and positions <= gaps[index],
                "projection outside requested cells")
        gaps[index].difference_update(positions)
        cost["role_queries"] += 1
        cost["status_"+query["status"]] += 1
        if source["kind"] == "obstruction":
            require(query["status"] == "obstruction" and not query.get("votes"), "admitted conflicting row")
            continue
        actual = set()
        for vote in query["votes"]:
            require(vote["key"] in source["selected"] and vote["hits"]
                    and all(0 < j <= len(source["rows"]) and source["rows"][j-1]["value"] == vote["value"]
                            for j in vote["hits"]), "unbound old transfer")
            require(all(0 < int(s) < row["step"] for s in vote["withdrawn"]), "future withdrawal")
            if not vote["withdrawn"]:
                actual.add(vote["value"])
        expected = next(iter(actual)) if len(actual) == 1 else None
        require(expected == query["expected"] and (expected is not None) == (query["status"] == "probe"),
                "unjustified role outcome")
        if expected == "retained":
            f = result[index-1]
            require(all(row["segment"] < int(s) < row["step"] for s in query["reads"]), "crossed role history")
            f["reads"] = sorted(set(f["reads"]) | set(map(int, query["reads"])))
            f["held"].extend(targets[p] for p in sorted(positions))
            cost["added_holds"] += len(positions)
    return result


def prediction(f, before):
    status = f["status"]
    require(status in ("unknown", "hold", "write") and (status == "write") == bool(f["edits"]),
            "inconsistent prediction status")
    writes = checked_edits(f["edits"], before)
    held = checked_edits(f["held"], before, holds=True)
    require(not {r[:2] for r in writes}.intersection(r[:2] for r in held), "write contradicts issued hold")
    return Forecast(status, frozenset(writes), frozenset(held))


def binding(f, row, previous, changes, programs, arm):
    require(isinstance(f["reads"], list) and isinstance(f["programs"], list), "unbound evidence")
    prior = set(previous["reads"])
    require(all(type(s) is int and row["first"] <= s < row["step"]
                and (s in prior or s >= row["segment"]) for s in f["reads"]), "future or crossed candidate read")
    require(not changes or f["programs"], "changed prediction has no transferred program")
    require(all(type(key) is str and key in programs and programs[key]["family"] == family(row["game"])
                for key in f["programs"]), "unknown transfer or wrong target family")
    require(len(set(f["programs"])) == len(f["programs"]), "repeated program application")
    for key in f["programs"]:
        record = programs[key]
        application = record["bindings"]
        require(record.get("arm", application.get("arm")) == arm and application["stream"] == row["stream"]
                and application["step"] == row["step"] and application["command"] == f["command"],
                "program moved to another arm, prefix or action")
        require(application["prefix"] == row["prefix"] and row["segment"] < application["reader"] < row["step"],
                "program crossed segment or prefix")
        before = opening(row)
        dx, dy = application["transform"]
        members = application["members"]
        require(members and len(set(map(tuple, members))) == len(members)
                and all(type(v) is int for v in (dx, dy, application["content"], application["substrate"]))
                and application["content"] != application["substrate"], "invalid support or displacement")
        for x, y in members:
            require(type(x) is type(y) is int and 0 <= x < before.width and 0 <= y < before.height
                    and 0 <= x+dx < before.width and 0 <= y+dy < before.height
                    and before.image[y*before.width+x] == application["content"]
                    and before.image[(y+dy)*before.width+x+dx] == application["substrate"],
                    "unbound source or destination support")


def actions(row, supplied, projection, programs):
    names = ("game", "step", "prefix")
    require(all(supplied[k] == row[k] for k in names) and set(supplied["arms"]) == set(ARMS[2:]),
            "changed opening or test arms")
    before = opening(row)
    commands = row["commands"] if row["target"] else []
    require(not commands or all(list(legal(c, before)) == c and 1 <= c[0] <= 6 for c in commands),
            "unavailable or isolated candidate")
    offered = [row["local"]["forecasts"], projection, *(supplied["arms"][a]["forecasts"] for a in ARMS[2:])]
    require(all([f["command"] for f in block] == commands for block in offered), "changed candidate set or order")
    parsed = [[prediction(f, before) for f in block] for block in offered]
    for arm, block, forecasts in zip(ARMS[2:], offered[2:], parsed[2:], strict=True):
        for j, f in enumerate(block):
            binding(f, row, offered[0][j], forecasts[j] != parsed[0][j], programs, arm)
    return dict(zip(ARMS, offered, strict=True)), dict(zip(ARMS, parsed, strict=True))


def relation(read, rival):
    stat = Counter(hit=0, miss=0, unknown=0, distinct=0, shared=0, different=0, both_known=0,
                   both_unknown=0, single_unknown=0)
    for a, b in zip(read, rival, strict=True):
        stat["unknown" if a is None else "hit" if a else "miss"] += 1
        if a is None or b is None:
            stat["both_unknown" if a is None and b is None else "single_unknown"] += 1
        else:
            stat["both_known"] += 1
            stat["different"] += a != b
            stat["distinct"] += a and not b
            stat["shared"] += a and b
    return stat


def scores(row, forecasts):
    older = row["commands"].index(row["baseline"])
    answers = [f.answer(row["target"]) for f in forecasts]
    rival = answers[older]
    return [relation(a, rival) for a in answers]


def select(row, summary, verdicts):
    """Reproduce compare_controls. Unknown cells never count as rival misses."""
    commands = row["commands"]
    anchor = row["action"]
    baseline = row["baseline"]
    size = len(row["target"])
    old = commands.index(anchor)
    rival = commands.index(baseline)
    possible = [j for j, value in enumerate(verdicts) if value in "15" and j != rival]
    if old in possible:
        choice, reason = old, "covered"
    elif not possible:
        choice, reason = old, "no_complete_substitute" if summary[old]["miss"] else "unresolved"
    else:
        def difference(j):
            distances = [abs(x-y) for x, y in zip(commands[j], anchor, strict=True)]
            return sum(v > 0 for v in distances), sum(distances), tuple(commands[j])

        choice, reason = min(possible, key=difference), "complete_substitute"
    active = summary[choice]
    strict = "refuted" if active["miss"] or summary[rival]["hit"] else (
        "supported" if verdicts[choice] == "5" else "unknown")
    require((strict == "supported") == (active["distinct"] == size), "unknown became a strict forecast")
    return dict(selected=commands[choice], reason=reason, strict=strict, possible=possible, scores=summary)
