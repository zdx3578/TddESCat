"""Account for completed native sessions linked to confirmed ordinary actions."""

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re

from scripts.v14_public_prefix import read_public_file
from scripts.v21_action_category import ACTION_AUTHORITY_WIDTHS


def require(ok, message):
    if not ok:
        raise ValueError(message)


ROW = re.compile(rb"action_cap_work session=([1-9][0-9]*) operation=([a-z_]+) requests=([1-9][0-9]*) "
                 rb"sent=([1-9][0-9]*) received=([1-9][0-9]*) wall_ns=([0-9]+)")
MODE = re.compile(rb"action_cap_authority session=([1-9][0-9]*) mode=([1-9][0-9]*) requests=([1-9][0-9]*) "
                  rb"sent=([1-9][0-9]*) received=([1-9][0-9]*) wall_ns=([0-9]+)")
END = re.compile(rb"action_cap session=([1-9][0-9]*) requests=([0-9]+) sent=([0-9]+) received=([0-9]+) "
                 rb"quotient_blocks=([0-9]+) native_quotients=([0-9]+) factors=([0-9]+) hits=([0-9]+)")
UNITS = ("requests", "sent", "received", "wall_ns")


def completed_sessions(raw, operations, *, require_modes=False):
    """Never attribute a partial report or a different worker to a live decision."""
    completed, pending, transactions = {}, {}, {}
    for line in raw.splitlines():
        if line.startswith(b"action_cap_authority"):
            row = MODE.fullmatch(line)
            require(row, "Malformed native authority counters")
            key, mode, *values = map(int, row.groups())
            require(key not in completed and 1 <= mode <= len(ACTION_AUTHORITY_WIDTHS), "Unregistered mode or closed session")
            modes = transactions.setdefault(key, {})
            require(str(mode) not in modes, "Repeated native authority mode")
            modes[str(mode)] = dict(zip(UNITS, values, strict=True))
        elif line.startswith(b"action_cap_work"):
            row = ROW.fullmatch(line)
            require(row, "Malformed native operation counters")
            session, name, *values = row.groups()
            key, op = int(session), name.decode()
            require(key not in completed and op in operations, "Unregistered operation or closed session")
            calls = pending.setdefault(key, {})
            require(op not in calls, "Repeated native measurements")
            calls[op] = dict(zip(UNITS, map(int, values), strict=True))
        elif line.startswith(b"action_cap session"):
            row = END.fullmatch(line)
            require(row, "Bad session totals")
            key, calls, sent, received, blocks, shapes, factors, hits = map(int, row.groups())
            require(key not in completed and shapes <= min(blocks, 254), "Invalid completed session")
            items = pending.pop(key, {})
            require([calls, sent, received] == [sum(x[k] for x in items.values()) for k in UNITS[:3]],
                    "Requests or bytes differ from native session totals")
            completed[key] = dict(calls=calls, sent=sent, received=received, blocks=blocks,
                                  shapes=shapes, factors=factors, hits=hits, operations=items)
            modes = transactions.pop(key, {})
            if modes or require_modes and "authority" in items:
                require(items.get("authority") == {k: sum(m[k] for m in modes.values()) for k in UNITS},
                        "Incomplete authority breakdown")
                completed[key]["authority_modes"] = modes
    require(not pending and not transactions, "Unfinished native counter block")
    return completed


def verified_traffic(public, steps, operations, *, require_modes=False):
    """Bind counters to the same kernel session and minimum sequence as the dispatched commands."""
    def read(folder, key):
        return json.loads(read_public_file(public, Path("learning/authority") / folder / (str(key)+".json"))[0])

    log = read_public_file(public, "solver.log")[0]
    sessions = completed_sessions(log, operations, require_modes=require_modes)
    settled, transactions = Counter(), {}
    charged, lower, active, summary, slots = Counter(), Counter(), set(), {}, set()
    for step in steps:
        cmd = step["command"]
        require(cmd not in slots and re.fullmatch(r"c[0-9]{9}", cmd), "Duplicate or malformed command")
        slots.add(cmd)
        issue, close = read("issued", cmd), read("closed", cmd)
        s = issue["session"]
        require(type(s) is int and s > 0 and issue["slot"] == close["slot"] == cmd
                and issue["command"] == list(step["action"]) and close.get("issued", close["session"]) == s,
                "Unbound native traffic")
        lower[s] = max(lower[s], issue["issue"])
        charged[s] += 1
        if close["session"] == s:
            settled[s] += 1
            lower[s] = max(lower[s], close["sequence"])
        active.add(s)
    for key in sorted(active & sessions.keys()):
        session = sessions[key]
        metrics = session["operations"]
        require(session["calls"] >= lower[key] and metrics.get("authority", {}).get("requests", 0) >= charged[key],
                "Native counters cannot account for actual dispatch")
        if "authority_modes" in session:
            modes = session["authority_modes"]
            require(modes.get("1", {}).get("requests") == 1 and
                    all(modes.get(str(mode), {}).get("requests", 0) >= charged[key] for mode in (2, 3, 4)) and
                    modes.get("5", {}).get("requests", 0) >= settled[key], "Missing native issue or settlement mode")
            for mode, counts in modes.items():
                transactions.setdefault(mode, Counter()).update(counts)
        for op, stats in metrics.items():
            summary.setdefault(op, Counter()).update(stats)
    # A restarted process may never have reached its final counter print.
    # Retain its actual commands and disclose the missing measurement.
    missing = sorted(active - sessions.keys())
    result = dict(log_sha256=sha256(log).hexdigest(), issued=len(slots), missing=missing,
                uncovered=sum(charged[k] for k in missing),
                sessions=[dict(session=k, commands=charged[k], **sessions[k]) for k in sorted(active & sessions.keys())],
                excluded=sorted(sessions.keys() - active), operations=summary)
    if transactions:
        result["authority_modes"] = transactions
    return result
