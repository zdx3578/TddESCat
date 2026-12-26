"""Replay historical logged commands only. This measures predicted writes, never control."""
from collections import Counter
from hashlib import sha256
from itertools import chain
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    sys.path[:0] = [str(ROOT/"python/src"), str(ROOT/"scripts"), str(ROOT)]

from tddesc_tools.toolchain import runtime_config
from tests.bench.v22_partition_audit import kernel
from tests.bench.v22_response_audit import EXPERIMENT, records
from tests.bench.v22_transfer_audit import continuous, digest, require
from tests.bench.v22_transfer_receipts import observed
from tests.bench.v22_transfer_sequences import Sequences, movement, directed


def native(talk, header, rows):
    return talk(40, len(rows), "transfer", [[8], header, list(chain.from_iterable(rows))])


def check_successors(talk, previous, changes, past, current):
    if not (previous or changes):
        return
    result = native(talk, [1, len(previous), 0, 0], previous+changes)
    reference = [len(past)]
    for pair, witness in past.items():
        reference.extend(movement(witness, current.get(pair)))
    indices = {row[:2]: i for i, row in enumerate(changes, 1)}
    for witness in current.values():
        reference.extend([len(witness.members), *(indices[p] for p in witness.members)])
    require(result == reference, "changed non-reciprocal correspondence")


def check_assignment(talk, frame, witness, prior, local, trial):
    dx, dy = prior[0].displacement
    h, w = frame.shape
    header = [2, len(witness.members), witness.u, witness.v]
    history = [(side, *r.displacement, 0, 0, 0) for side, rows in enumerate((prior, local)) for r in rows]
    query = [(x, y, i, j, int(frame[y, x]),
              int(frame[y+dy, x+dx]) if 0 <= x+dx < w and 0 <= y+dy < h else -1)
             for (x, y), (i, j) in zip(witness.members, prior[0].previous.members, strict=True)]
    level = trial["level"]
    peer = next((i for i, r in enumerate(prior, 1)
                 if r.event == trial["peer"] and r.previous.members[0] == trial["peer_origin"]), 0)
    block = [i for i, r in enumerate(local, 1) if r.event in level["blockers"]]
    expected = [level["status"], 6, 2, peer, len(block), *block, *chain.from_iterable(level["changes"])]
    require(native(talk, header, history+query) == expected, "different cross-level hypothesis")
    wrong = [*header[:2], *header[2:][::-1]]
    require(native(talk, wrong, history+query)[0] == 6, "swapped target roles admitted")
    require(native(talk, header, query) == [2, 6, 2, 0, 0], "empty source used")


def replay(game, stream, talk):
    history = Sequences()
    previous = []
    prior = before = None
    counts, trials = Counter(), []
    for i, issue in enumerate(stream):
        cmd = tuple(issue["value"].get("action", [0, -1, -1]))
        current = str(i)
        pending = []
        if cmd[0]:
            counts["actions"] += 1
            decision = issue["value"]["decision"]
            image = np.asarray(prior["frame"][-1], np.uint8)
            require(issue["kind"] == "dispatch" and list(cmd) == decision["command"]
                    and issue["value"]["input"] == sha256(image.tobytes()).hexdigest(), "changed historical input")
            base = set(map(tuple, decision["composed"]))
            locations = {e[:2] for e in base}
            level = prior["levels_completed"]
            counts["after_transition"] += int(bool(level))
            for witness, earlier, own, trial in history.assignments(image, before, cmd, level):
                check_assignment(talk, image, witness, earlier, own, trial)
                counts["misbinding_rejected"] += 1
                counts["empty_rejected"] += 1
                changes = set(trial["changes"])
                veto = decision["held"] or any(e not in base and e[:2] in locations for e in changes)
                writes = set() if veto else changes
                dx, dy = earlier[0].displacement
                same = trial["level"]["status"] == 10
                local = {(x+dx, y+dy, witness.u, witness.v) for x, y in witness.members} if same else set()
                pending.append(dict(trial=trial, veto=veto, writes=sorted(writes), local=sorted(local)))
        receipt, payment = next(stream), next(stream)
        require(receipt["kind"] == "receipt" and payment["kind"] == "settlement", "unpaid receipt")
        result = receipt["value"]
        if continuous(prior, result, cmd):
            after = np.asarray(result["frame"][-1], np.uint8)
            truth = observed(image, after)
            # Withdrawing the transported program must preserve the original
            # composition exactly, even if two attempted explanations agree.
            additions = set()
            for item in pending:
                claim = item["trial"]
                written, local = set(item["writes"]), set(item["local"])
                counts["questions"] += 1
                counts["status_"+str(claim["level"]["status"])] += 1
                counts["used"] += int(bool(written))
                counts["exact"] += int(bool(written) and written <= truth)
                counts["local_exact"] += int(bool(local) and local <= truth)
                counts["local_already_composed"] += int(bool(local) and local <= base)
                additions |= written-base
                trials.append(dict(step=counts["actions"], before=before, cmd=cmd, original=sorted(base),
                                   truth=sorted(truth), **item))
            restored = sorted((base | additions) - additions)
            require(restored == sorted(map(tuple, decision["composed"])), "withdrawal removed base predictions")
            if pending:
                counts["baseline_writes_preserved"] += len(restored)
            counts["additional_correct"] += len(additions & truth)
            counts["additional_wrong"] += len(additions-truth)
            current_groups = directed(image, after, before, current, cmd)
            changes = sorted(truth)
            check_successors(talk, previous, changes, history.previous, current_groups)
            previous = changes
            history.observe(image, after, before, current, cmd, level)
        else:
            counts["unsettled"] += len(pending)
            history.boundary()
            previous = []
        before, prior = current, result
    return dict(game=game, counts=counts, trials=trials)


def check(output):
    book = EXPERIMENT/"final"
    raw = (book/"summary.json").read_bytes()
    checksum = sha256(raw).hexdigest()
    require(checksum == json.loads((EXPERIMENT/"closure-final/summary.json").read_bytes())["source"],
            "different historical source")
    captures = json.loads(raw)["captures"]
    with kernel(runtime_config(ROOT).with_name("action-category.toml")) as (talk, metrics):
        rows = [replay(g, records(book/"public"/(g+".jsonl.gz"), key), talk) for g, key in captures.items()]
    totals = Counter()
    for row in rows:
        totals.update(row["counts"])
    report = dict(historical=True, source=checksum, games=len(rows), totals=totals,
                  rows=digest(rows), control_credit=0, native=metrics)
    output.mkdir(parents=True, exist_ok=False)
    (output/"rows.json").write_text(json.dumps(rows, indent=2)+"\n")
    (output/"summary.json").write_text(json.dumps(report, indent=2)+"\n")
    return report


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    print(json.dumps(check(parser.parse_args().output), ensure_ascii=False))
