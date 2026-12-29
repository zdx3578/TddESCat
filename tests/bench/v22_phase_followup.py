"""Compare two closed trials. The historical tail is opened only after both audits."""
import argparse
import gzip
from hashlib import sha256
import json
from pathlib import Path

from scripts.v21_capture_identity import file_digest
from scripts.v22_operational import require
from scripts.v22_phase_trials import collect, event_key
from tests.bench.v21_unseen_protocol import canonical
from tests.bench.v22_generated_reads import SOURCE


def packets(path):
    with gzip.open(path, "rb") as stream:
        for line in stream:
            row = json.loads(line)
            if row["kind"] == "issued":
                yield row["step"], "issued", row["value"]["command"]
            elif row["kind"] == "reply":
                yield row["step"], "reply", row["value"]


def alignment(fixed, extension, length):
    """Match the entire public response, including empty and intervening frames."""
    following = packets(extension)
    seal = sha256()
    seen, extra = set(), []
    count = 0
    for row in packets(fixed):
        require(row == next(following, None), "changed prefix command or full public response")
        if row[1] == "issued":
            seen.add(tuple(row[2]))
        count += 1
        seal.update(canonical(row))
    require(count == 2*(1+length), "changed matched prefix")
    for n, kind, command in following:
        answer = next(following, None)
        require(n == length+1+len(extra) and kind == "issued" and answer and answer[:2] == (n, "reply") and
                tuple(command) not in seen, "repeated or unconfirmed experimental question")
        seen.add(tuple(command))
        extra.append(command)
    return dict(matched_reset=1, matched_prefix=length, observations=seal.hexdigest(), commands=extra)


def restored(options, plan, events, length, step):
    claim = (plan or {}).get("region")
    if not claim or claim["status"] == "disputed":
        return None
    require(len(claim["options"]) == 1, "ambiguous replacement")
    other = claim["options"][0]
    proof = [events[e] for e in other["proof"]]
    require(proof and all(length < j < step for j in proof), "old or future support used after withdrawal")
    same = any((o["phases"], o["words"]) == (other["phases"], other["words"]) for o in options)
    return dict(proof=proof, kind=other["kind"], same_path=same)


def chronology(path, summary, length):
    claims = {q["step"]: q for q in summary["examples"] if "proposal" in q}
    events, rows = {}, []
    with gzip.open(path, "rb") as stream:
        for line in stream:
            row = json.loads(line)
            n = row["step"]
            if row["kind"] == "reply":
                events[event_key(row["previous"], n, row["value"])] = n
            if n <= length:
                continue
            if row["kind"] == "issued":
                options = row["value"]["decision"]["generated_reads"]["region"]["options"]
            if row["kind"] != "settled":
                continue
            item = claims[n]
            proposal, group = item["proposal"], row["value"]["group"]
            initial = (group or {}).get("initial")
            recovered = restored(options, initial["restored"], events, length, n) if initial else None
            rows.append(dict(step=n, command=item["command"], outcome=item["outcome"]["status"],
                             kind=proposal["kind"], pool=proposal["pool"], pairs=proposal["pairs"],
                             source=events[proposal["loss"]["event"]], parents=[events[e] for e in proposal["parents"]],
                             issued=[events[e] for o in options for e in o["proof"]],
                             mask_lost=(group["masked"] is None) if group else None, cuts=item["cuts"],
                             recovered=recovered))
    return rows


def compare(fixed, extension, game, length, budget):
    a = collect(game, length, fixed)
    b = collect(game, length, extension, questions=budget, prefix_ticket=fixed/"intent.json")
    require(a["intent"] != b["intent"] and a["trace"] != b["trace"], "same experimental trace")
    fixed_path, path = fixed/"paid.jsonl.gz", extension/"paid.jsonl.gz"
    matched = alignment(fixed_path, path, length)
    commands = matched.pop("commands")
    decisions = chronology(path, b, length)
    require(commands == [r["command"] for r in decisions] and
            len(commands) == b["totals"].get("autonomous", 0), "missing or late decision")

    # No historical answers or commands outside the prefix are ever returned
    # to a proposer. The old trace is solely a retrospective novelty check.
    source = SOURCE/(game+".jsonl.gz")
    seed = json.loads((fixed/"intent.json").read_bytes())
    require(file_digest(source) == seed["source"], "changed reference schedule")
    archive = []
    with gzip.open(source, "rb") as stream:
        for line in stream:
            if line.startswith(b'{"kind":"dispatch",'):
                packet = json.loads(line)
                require(packet["number"] == len(archive)+1, "unordered historical action")
                archive.append(packet["value"]["action"])
    require(archive[:length] == seed["commands"] and file_digest(path) == b["trace"] and
            file_digest(fixed_path) == a["trace"], "changed inputs during posthoc review")
    return dict(fixed=a["trace"], extended=b["trace"], full_archive=seed["source"], historical=len(archive),
                historical_unique=len(set(map(tuple, archive))), **matched, questions=len(commands),
                earlier_archive_overlap=[x for x in commands if x in archive], decisions=decisions)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game", required=True)
    parser.add_argument("--fixed", type=Path, required=True)
    parser.add_argument("--extension", type=Path, required=True)
    parser.add_argument("--through", type=int, required=True)
    parser.add_argument("--questions", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    summary = compare(args.fixed, args.extension, args.game, args.through, args.questions)
    with args.output.open("x") as out:
        json.dump(summary, out, ensure_ascii=False, indent=2)
