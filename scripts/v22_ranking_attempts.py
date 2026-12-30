"""Verify the frozen click catalogue before restoring ordinary declaration groups."""
from copy import deepcopy
from hashlib import sha256
import json
import re


CODEC = "public-click-attempts/v1"
COUNTERS = ("attempted", "active", "withdrawn", "dormant", "protected", "programs", "aliases")


def _require(condition, reason):
    if not condition:
        raise ValueError(reason)


def _checked_row(row, version, demand):
    _require(isinstance(row, dict) and len(row) == 8 + demand and ("demand" in row) == demand
             and row.get("version") == version
             and all(type(row.get(k)) is int and 0 <= row[k] < 2**63 for k in COUNTERS)
             and (row.get("demand") is not None or any(row[k] for k in COUNTERS)),
             "Invalid ranking exception")
    _require(row["attempted"] == row["active"] + row["dormant"] + row["withdrawn"]
             and row["protected"] <= row["active"] + row["withdrawn"]
             and row["aliases"] <= max(0, row["active"] - 1)
             and (not (row["protected"] or row["aliases"] or row["dormant"]) or row["programs"])
             and (not row["dormant"] or row["active"]), "Changed ranking counts")


def expand_ranking_attempts(record):
    work = record.get("scalar_work")
    if not isinstance(work, dict):
        return record
    competition = work.get("competition", ())
    if "attempt_storage" not in work:
        _require(not any(isinstance(v.get("attempts"), dict) for v in competition), "Missing ranking column")
        return record
    header = work["attempt_storage"]
    _require(isinstance(header, dict) and len(header) == 3 and header.get("codec") == CODEC
             and isinstance(header.get("digest"), str) and re.fullmatch(r"[0-9a-f]{64}", header["digest"])
             and isinstance(competition, list), "Invalid ranking column")
    versions = header.get("versions")
    _require(isinstance(versions, list) and versions
             and all(isinstance(v, str) and re.fullmatch(r"mechanism-[0-9a-f]{64}", v) for v in versions)
             and len(set(versions)) == len(versions), "Invalid ranking version column")
    before, command = record.get("before_ref"), record.get("command_id")
    protocol = record.get("count_branch_demand_version", 0)
    _require(isinstance(before, str) and before == work.get("before") and isinstance(command, str)
             and type(work.get("version")) is int and work["version"] == 2
             and type(protocol) is int and protocol in (0, 1), "Invalid scalar ranking scope")
    demand = protocol == 1
    cells, seen = [], set()
    changed = 0
    for i, vote in enumerate(competition, 1):
        _require(isinstance(vote, dict), "Invalid ranking vote")
        groups, action = vote.get("attempts"), vote.get("action")
        _require(isinstance(action, list) and len(action) == 3 and all(type(x) is int for x in action),
                 "Invalid ranking action")
        if action[0] != 6:
            _require(not isinstance(groups, dict), "Unexpected ranking column")
            continue
        _, x, y = action
        _require(0 <= x < 64 and 0 <= y < 64 and (x, y) not in seen, "Invalid ranking click")
        seen.add((x, y))
        _require(isinstance(groups, dict) and len(groups) == 2
                 and isinstance(groups.get("slots"), list) and isinstance(groups.get("rows"), list),
                 "Missing ranking vote")
        slots, rows = groups["slots"], groups["rows"]
        previous = 0
        for slot, row in zip(slots, rows, strict=True):
            _require(type(slot) is int and previous < slot <= len(versions), "Invalid ranking position")
            _checked_row(row, versions[slot-1], demand)
            previous = slot
        cells.append((i, action, slots, rows))
        changed += len(rows)
    n, width = len(cells), len(versions)
    content = (CODEC, before, command, demand, versions, cells)
    canonical = json.dumps(content, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    digest = sha256(canonical.replace("\x7f", "\\u007f").encode()).hexdigest()
    _require(n > 1 and 160*(width*n-changed) > 80*width + 40*n + 24*changed + 320
             and digest == header["digest"], "Changed ranking scope or declaration inventory")

    # Each group owns its mutable evidence, even when its counts are empty.
    votes = list(competition)
    empty = dict.fromkeys(COUNTERS, 0)
    if demand:
        empty["demand"] = None
    for i, _, slots, rows in cells:
        exceptions = dict(zip(slots, rows, strict=True))
        attempts = [deepcopy(exceptions[j]) if j in exceptions else dict(empty, version=v)
                    for j, v in enumerate(versions, 1)]
        votes[i-1] = dict(votes[i-1], attempts=attempts)
    expanded = dict(work, competition=votes)
    del expanded["attempt_storage"]
    return dict(record, scalar_work=expanded)
