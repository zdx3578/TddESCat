"""Raw replay of the actual obligations offered to the learner."""
from collections import defaultdict

from scripts.v22_operational import require
from tests.bench.v14_computation_process import digest


def clients(decision, before, command, frame, *, bounded=False):
    if not decision:
        return {}, None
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
        if route["served"] and route["offer"]["kind"] in ("prepare", "continue"):
            plan = route["offer"]["plan"]
            protected = plan["holds"] if route["offer"]["kind"] == "prepare" else plan.get("protected", ())
            for x, y, value in protected:
                require(0 <= x < w and 0 <= y < len(frame), "unbound held site")
                requests["protection", value].add(y*w+x+1)
    profile = None
    issued = decision.get("capability")
    if issued and issued["proof"]["definition"] is not None:
        require(issued["before"] == before and issued["command"] == command, "unbound count request")
        proof = issued["proof"]
        count = len(proof["program"]["roots"])
        shapes = [len(v) for v in issued["edits"]] + issued["plan"]["needed"]
        binding = (proof["question"], count, len(shapes))
        profile = dict(before=before, seal=issued["seal"], definition=proof["definition"], binding=binding,
                       requested=shapes)
        if bounded:
            profile["basis"] = dict(proof=dict(program=proof["program"]), plan=dict(groups=issued["plan"]["groups"]))
        requests["aggregate", w*len(frame)].update(range(1, count+1))
    return dict(requests), profile


def client_seal(requests, profile):
    body = [(purpose, v, sorted(n)) for (purpose, v), n in sorted(requests.items())]
    if profile is not None and "basis" in profile:
        profile = {k: v for k, v in profile.items() if k != "basis"}
    return digest(body if profile is None else dict(body=body, profile=profile))


def measured(requests, frames, event, cmd, check, profile):
    if not requests:
        return {}
    result = {}
    w = len(frames[-1][0])
    cache, held = set(), set()
    damage = set()
    for (purpose, value), sites in requests.items():
        if purpose == "aggregate":
            paid = check.get("capability") or {}
            require(paid.get("event") == event and all(paid[k] == profile[k] for k in ("seal", "before", "definition")),
                    "foreign count settlement")
            if paid["status"] == "settled":
                amounts = paid["values"]["totals"]
                require(len(amounts) == len(sites) and all(type(n) is int and 0 <= n <= value for n in amounts),
                        "mismatched count outputs")
                result.update({(purpose, value, n): amounts[n-1] for n in sites})
            continue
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


def compatible(item, profile):
    return item["purpose"] != "aggregate" or (profile is not None and profile["binding"] == item["binding"])


def conflicts(library, active, old, measured, observe, profile, event, group, settled, paid, issued=None):
    occupied = {(r["purpose"], r["rows"][0][0], n) for r in active.values()
                if r["purpose"] != "terminal" and compatible(r, profile) for n in r["members"]
                if issued is None or r["at"] == settled or (r["id"], n) in issued}
    demands = defaultdict(list)
    for role, value in measured.items():
        if role in occupied or old["answers"].get(role, value) == value:
            continue
        purpose, claimed, n = role
        if purpose == "aggregate" and (not old["profile"] or old["profile"]["binding"] != profile["binding"]):
            continue
        u, v = observe(n, purpose, claimed)
        demands[purpose, u, v, old["answers"][role], value].append(n)
    for (purpose, a, b, x, y), sites in sorted(demands.items()):
        events = [old["event"], event]
        sites.sort()
        paid["conflicts"].append(dict(members=sites, events=events, purpose=purpose))
        proposal = library.repair(active, settled, sites, events, [old["group"], group], [old["before"]],
                                  [a, b], [x, y], purpose,
                                  binding=profile["binding"] if purpose == "aggregate" else None)
        if proposal:
            paid["repairs"].append(proposal)
