"""Independently check an archived V22 generated-reader replay, never a new run.

The compressed traces contain raw pre-dispatch programs followed by their
settlements. The V21 archive supplies every other public input. No answer
column, category name or prior object membership is passed to a learner.
"""

import argparse
from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter_ns

import numpy as np

from scripts.v22_generated_reads import GeneratedReadAudit
from scripts.v22_operational import action, digest, require
from tests.bench.v21_common_online import classify


SOURCE = Path(__file__).resolve().parents[2]/"docs/changelog/2026-12-24-V21相邻动作差分与算子验证/evidence/third"
TIMES = {"freeze_ns", "settlement_ns", "update_ns"}


def checksum(path):
    with path.open("rb") as stream:
        result = sha256()
        while part := stream.read(1 << 20):
            result.update(part)
        return result.hexdigest()


def receipt_of(packet, line):
    receipt = json.loads(line)
    require(receipt["kind"] == "receipt" and receipt["number"] == packet["number"] and
            receipt["time_ns"] > packet["time_ns"], "late dispatch or wrong public packet")
    echo = receipt["value"]["action_input"]
    command = (0, -1, -1) if packet["kind"] == "reset" else tuple(packet["value"]["action"])
    require(action(dict(echo["data"], id=echo["id"])) == command, "changed SDK echo")
    # This archive contains one stream per file without game or session
    # labels. Apply the same fixed identity used by the replay reader.
    observation = dict(receipt["value"], game_id="archive", guid="single")
    return "event-"+str(receipt["time_ns"]), observation


def check_binding(packet, paid, settled, previous, raw):
    ref, value = receipt_of(packet, raw)
    event = settled["event"]
    require(packet["kind"] == "dispatch" and packet["number"] == paid["number"] ==
            settled["number"] == event["sequence"] and event["completion"] == "confirmed" and
            packet["value"]["action"] == paid["command"] == list(action(event["action"])) and
            event["event_id"] == ref and event["before_ref"] == previous and
            event["response_blob"] == sha256(raw.rstrip(b"\n")).hexdigest(), "broken historical binding")
    return ref, value


def verify_counts(recorded, actual):
    expected = {key: n for key, n in recorded.items() if key not in TIMES}
    require(Counter(expected) == Counter(actual), f"different reconstructed results: {expected} != {actual}")


def tally(total, examples, sample_numbers, paid, settled, read, predictions, prior, data, boundary):
    total["dispatches"] += 1
    if boundary != "continuous":
        total["boundary"] += 1
        return
    actual = np.asarray(data["frame"][-1])
    for k, prediction in zip(("plain_errors", "last_errors"), predictions, strict=True):
        total[k] += int(np.sum(actual.ravel() != np.asarray(prediction)))
    result = settled["result"]
    counts = Counter(read["counts"])
    total.update(comparable=1, checks=counts["uses"], history=counts["historical"],
                 joint_conditions=counts["joint"], alternative_supports=counts["alternatives"],
                 same_endpoint_hidden=int(bool(result["omissions"]) and np.array_equal(prior["frame"][-1], actual)),
                 phase_reuse=counts["phase_uses"], feedback_received=counts["received"],
                 feedback_processed=counts["processed"], feedback_reused=counts["used_again"],
                 feedback_improved=counts["revised_gain"], feedback_regressed=counts["revised_loss"])
    for key in ("missing_read", "repairs", "refuted", "supported", "revisits", "improved", "regressed"):
        total[key] += counts.get(key, 0)
    for trial in result["trials"]:
        full, short = trial["full"], trial["reduced"]
        for position, value in zip(trial["sites"], trial["actual"], strict=True):
            total["full_errors"] += int(full != value)
            total["reduced_errors"] += int(short != value)
            if full != short and value in (full, short):
                examples.append(dict(source=sample_numbers[trial["source"]], later=paid["number"],
                                     position=position-1, full=full, reduced=short, actual=value,
                                     removed=trial["removed"]))


def windows(rows):
    for start in range(0, len(rows), 5):
        chunk = rows[start:start+5]
        counts = Counter()
        for row in chunk:
            counts.update((row.get("generated_reads") or {}).get("counts", {}))
        yield dict(first=start+1, last=start+len(chunk), tail=len(chunk)<5, checked=len(chunk),
                   generated_reads=counts)


def replay(info, folder, out, *, strict_regions=True, strict_projection=True, strict_availability=True):
    source = SOURCE/info["source"]
    require(source.parent == SOURCE and source.is_file() and not source.is_symlink() and
            checksum(source) == info["digest"], "detached public archive")
    trace = folder/("events-"+source.name)
    require(trace.is_file() and not trace.is_symlink(), "trace requires --trace on the Julia replay")
    identity = checksum(trace)
    game = source.name.split("-")[0]
    rows, examples, sample_numbers = [], [], {}
    total, counts = Counter(), Counter()
    previous = prior = None
    from scripts.v22_phase_contract import verify_version
    verify_version(info, strict_regions, field="phase_version")
    verify_version(info, strict_projection, field="phase_projection_version")
    verify_version(info, strict_availability, field="phase_availability_version")
    verifier = GeneratedReadAudit(strict_regions=strict_regions, strict_projection=strict_projection,
                                  strict_availability=strict_availability)
    clock = perf_counter_ns()
    with gzip.open(source, "rb") as archive, gzip.open(trace, "rb") as tickets:
        for raw in archive:
            packet = json.loads(raw)
            if packet["kind"] == "reset":
                verifier.reset()
                previous, prior = receipt_of(packet, next(archive))
                continue
            if packet["kind"] != "dispatch":
                continue
            paid, settled = json.loads(next(tickets)), json.loads(next(tickets))
            ref, data = check_binding(packet, paid, settled, previous, next(archive))
            require(prior and ref not in sample_numbers, "repeated or unanchored historical event")
            sample_numbers[ref] = packet["number"]
            event = settled["event"]
            boundary = classify(prior, event, data)
            decision = dict(adjacent_effect=dict(version=57))
            check = {}
            if paid["issue"] is not None:
                decision.update(generated_read_version=1, generated_reads=paid["issue"])
                check["generated_reads"] = settled["result"]
            else:
                require(settled["result"] is None, "settlement without issue")
            read = verifier.verify(event, decision, check, prior, data, boundary)
            row = dict(event=ref, before=previous, action=paid["command"], boundary=boundary, step=len(rows)+1)
            if read is not None:
                counts.update(read["counts"])
                row["generated_reads"] = read
            tally(total, examples, sample_numbers, paid, settled, read, verifier.predictions, prior, data, boundary)
            rows.append(row)
            previous, prior = ref, data
        require(next(tickets, None) is None, "extra historical issue")
    verify_counts(info["counts"], total)
    require(info["examples"] == examples and checksum(source) == info["digest"] and checksum(trace) == identity,
            "changed archive, trace or individual comparison")
    result = dict(game=game, actions=len(rows), partial=False, windows=list(windows(rows)), archive=info["digest"],
                  trusted_source="archived_dispatch_only", trace=identity, commitments=digest(rows),
                  elapsed_ns=perf_counter_ns()-clock, generated_reads=counts, counts=total)
    dest = out/game
    dest.mkdir(parents=True, exist_ok=False)
    for name, contents in (("steps", rows), ("summary", result)):
        with (dest/(name+".json")).open("x") as handle:
            json.dump(contents, handle, ensure_ascii=False, separators=(",", ":"))
    return result


def run(manifest, out, *, producer=None):
    from scripts.v22_phase_contract import availability_at, contract_at, projection_at
    strict = True if producer is None else contract_at(producer)
    projected = True if producer is None else projection_at(producer)
    available = True if producer is None else availability_at(producer)
    records = json.loads(manifest.read_bytes())["results"]
    require(records and len({r["source"] for r in records}) == len(records), "empty or repeated archive")
    totals = Counter()
    for info in records:
        row = replay(info, manifest.parent, out, strict_regions=strict, strict_projection=projected,
                     strict_availability=available)
        totals.update(row["counts"])
        print(json.dumps(dict(game=row["game"], actions=row["actions"], elapsed_ns=row["elapsed_ns"],
                              commitments=row["commitments"])), flush=True)
    print(json.dumps(dict(archived_games=len(records), counts=totals)), flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("manifest", type=Path)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--producer", help="原始签发构建的完整 Git 提交，省略时强制新版")
    options = cli.parse_args()
    run(options.manifest, options.output, producer=options.producer)
