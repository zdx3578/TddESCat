"""Independent native reviews over already closed game directories."""
import os
import resource
from time import process_time_ns, time_ns


def source_bytes(captures, game):
    """Use only public file sizes for scheduling, never to decide review coverage."""
    case = captures / game / game
    total = 0
    for attempt in (case, case / "transport-retry"):
        for name in ("decisions", "checks", "predictions"):
            directory = attempt / "public" / name
            if directory.resolve() == directory and directory.is_dir():
                total += sum(path.lstat().st_size for path in directory.glob("*.json"))
    return total


def _timed(work):
    game, size, reader, task = work
    started, cpu = time_ns(), process_time_ns()
    result = reader(task)
    if result["game"] != game:
        raise ValueError("Different reviewed game")
    cost = dict(pid=os.getpid(), public_input_bytes=size, started_ns=started, ended_ns=time_ns(),
                cpu_ns=process_time_ns() - cpu, process_peak_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    return dict(game=game, result=result, cost=cost)


def review_cases(captures, work, reader, jobs, journal=None):
    """Keep a separate process pool per pass. Return the original order even after a retry."""
    games = [task[0] for task in work]
    if type(jobs) is not int or jobs < 1 or len(games) != len(set(games)):
        raise ValueError("Invalid review worker count or duplicate game")
    if jobs == 1 or not games:
        return [reader(task) for task in work]

    # The acceptance module imports both readers. Resolve it only at dispatch,
    # after those modules have loaded, and reuse native RAM admission unchanged.
    from scripts.v22_acceptance import PROFILE, collectors, dispatch_public, read

    jobs = min(len(games), jobs)
    tasks = [(t[0], source_bytes(captures, t[0]), reader, t) for t in work]
    tasks.sort(key=lambda w: -w[1])
    with collectors(jobs) as pool:
        rows = dispatch_public(pool, tasks, jobs, read(PROFILE)["resources"], journal, reviewer=_timed)
    results = {r["game"]: r["result"] for r in rows}
    if len(rows) != len(games) or results.keys() != set(games):
        raise ValueError("Incomplete or repeated independent review")
    return [results[game] for game in games]


def verify_schedule(log, sizes, jobs, policy, earliest, latest):
    """Check a sealed pass against the same public files and native admission rule."""
    from scripts.v22_acceptance import admission_limit, require

    costs = log["review_costs"]
    require(log["version"] == 1 and type(jobs) is int and jobs == log["jobs"] > 1
            and jobs <= len(sizes) and log["policy"] == policy and set(costs) == sizes.keys()
            and sorted(log["completed"]) == sorted(sizes), "unbound closed review or repeated game")
    issued, last = {}, earliest
    for decision in log["decisions"]:
        available, active, when = (decision[k] for k in ("available", "active", "time_ns"))
        require(all(type(x) is int for x in (available, active, when)) and available >= 0
                and last <= when <= latest and 0 <= active <= min(len(issued), jobs),
                "invalid closed review admission")
        limit = admission_limit(policy, available, jobs)
        start = decision["start"]
        require(decision["limit"] == limit and len(start) == min(len(sizes)-len(issued), max(0, limit-active))
                and len(set(start)) == len(start) and issued.keys().isdisjoint(start),
                "changed closed review capacity or duplicate start")
        issued.update(dict.fromkeys(start, when))
        last = when
    require(list(issued) == sorted(sizes, key=lambda g: -sizes[g]), "changed closed review order")
    for game, row in costs.items():
        fields = ("pid", "public_input_bytes", "started_ns", "ended_ns", "cpu_ns", "process_peak_kib")
        require(set(row) == set(fields) and all(type(row[k]) is int and row[k] >= 0 for k in fields)
                and row["pid"] > 0 and row["process_peak_kib"] > 0
                and issued[game] <= row["started_ns"] <= row["ended_ns"] <= latest
                and row["public_input_bytes"] == sizes[game], "invalid independent review measurements")
    return max(row["ended_ns"] for row in costs.values())
