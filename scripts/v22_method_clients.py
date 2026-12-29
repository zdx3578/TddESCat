"""Raw replay of the actual obligations offered to the learner."""
from collections import defaultdict

from scripts.v22_operational import require
from tests.bench.v14_computation_process import digest


def clients(decision, before, command, frame):
    if not decision:
        return {}
    requests = defaultdict(set)
    w = len(frame[0])
    cache = decision.get("generated_reads")
    if cache:
        require(cache["before"] == before and cache["command"] == command, "foreign cache")
        for r in cache["rows"]:
            if r["status"] == "known" and r["causes"]:
                for n in r["sites"]:
                    y, x = divmod(n-1, w)
                    require(0 <= y < len(frame) and frame[y][x] == r["prior"], "unbound cached read")
                    requests["reuse", r["value"]].add(n)
    route = decision.get("generated_route")
    if route:
        require(route["before"] == before and route["selected"] == command, "foreign guard")
        if route["served"] and route["offer"]["kind"] == "prepare":
            for x, y, value in route["offer"]["plan"]["holds"]:
                require(0 <= x < w and 0 <= y < len(frame), "unbound held site")
                requests["protection", value].add(y*w+x+1)
    return dict(requests)


def client_seal(requests):
    return digest([(purpose, v, sorted(n)) for (purpose, v), n in sorted(requests.items())])


def measured(requests, frames, event, cmd, check):
    if not requests:
        return {}
    result = {}
    w = len(frames[-1][0])
    cache, held = set(), set()
    damage = set()
    for (purpose, value), sites in requests.items():
        for n in sites:
            y, x = divmod(n-1, w)
            if purpose == "reuse":
                cache.add((n, value))
                correct = frames[-1][y][x] == value
            else:
                held.add((n, value))
                broken = [(i, x, y, value, f[y][x]) for i, f in enumerate(frames, 1) if f[y][x] != value]
                damage.update(broken)
                correct = not broken
            result[purpose, value, n] = int(correct)
    if cache:
        reads = check.get("generated_reads") or {}
        require(reads.get("status") == "settled" and reads.get("event") == event, "unsettled cache")
        for use in reads["uses"]:
            if use["phase"] == 0:
                for x, y in use["members"]:
                    value = frames[-1][y][x]
                    status = "supported" if use["expected"] == value else "refuted"
                    require(use["actual"] == value and use["status"] == status, "invalid cached outcome")
                    cache.discard((1+y*w+x, use["expected"]))
        require(not cache, "missing cache payment")
    if held:
        route = check.get("generated_route") or {}
        require(route.get("event") == event and route["boundary"] == "continuous" and route["selected"] == cmd
                and {tuple(x) for x in route["damage"]} == damage, "invalid held outcome")
    return result


def bindings(row, item):
    if item["purpose"] == "terminal":
        return row
    return (item["rows"][0][0], *row[1:], row[0])


def conflicts(library, active, old, measured, observe, before, event, group, settled, paid):
    occupied = {(r["purpose"], r["rows"][0][0], n) for r in active.values()
                if r["purpose"] != "terminal" for n in r["members"]}
    demands = defaultdict(list)
    for role, value in measured.items():
        if role in occupied or old["answers"].get(role, value) == value:
            continue
        purpose, claimed, n = role
        a, b = observe(n)
        u = (claimed, *a[1:], a[0])
        v = (claimed, *b[1:], b[0])
        demands[purpose, u, v, old["answers"][role], value].append(n)
    for (purpose, a, b, x, y), sites in sorted(demands.items()):
        events = [old["event"], event]
        sites.sort()
        paid["conflicts"].append(dict(members=sites, events=events, purpose=purpose))
        proposal = library.repair(active, settled, sites, events, [old["group"], group], [old["before"]],
                                  [a, b], [x, y], purpose)
        if proposal:
            paid["repairs"].append(proposal)
