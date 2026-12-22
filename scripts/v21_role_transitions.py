"""Read every support, masked comparison, held-out counterexample and withdrawal from public prefixes."""

from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path

from scripts.check_v13_process import public_response
from scripts.v14_public_validation import semantic_digest
from scripts.v21_order_knowledge import _declare, _group, _prefix, _use, score_role
from scripts.v21_order_transfer import family, next_record, require
from tests.bench.v14_computation_process import canonical, digest, frame_identity

OUTCOMES = (None, "retained", "partial", "replaced")
COLUMNS = ["support", "peers", "port", "contact", "previous", "two_back"]


def _shape(cells):
    xs, ys = zip(*cells, strict=True)
    return len(cells), min(xs), min(ys), max(xs), max(ys)


def columns(role, frame, code, window):
    size, x, y, a, b = _shape(role.cells)
    h, w = len(frame), len(frame[0])
    support = 1 if size == 1 else 2 if x == a or y == b else 3 if (a-x+1)*(b-y+1) == size else 4
    support += 4 * (size * 2 > w*h)
    peers = 1 + min(2, len(role.axes[1]))
    contact = 1 + min(3, len(role.axes[3])) + 4 * (x == 0 or y == 0 or a+1 == w or b+1 == h)
    previous = window[-1]["code"] if window else None
    port = 0 if previous is None else 1 if previous == code else 2 if previous == 6 else 3

    def changes(age):
        if len(window) < age:
            return 0
        before = window[-age]["frame"]
        changed = sum(frame[j][i] != before[j][i] for i, j in role.cells)
        return 1 if not changed else 3 if changed == size else 2

    return (support, peers, port, contact, changes(1), changes(2))


def trace(public, limit):
    window = []
    for request, rows in _prefix(public, limit, 2):
        if request is not None:
            before = request["before"]
            original = json.loads((public / "events" / (before + ".json")).read_bytes())
            frame = public_response(public, original)["frame"][-1]
            view = semantic_digest(frame_identity(frame))
            history = next(iter(rows.values())).history
            if not history:
                window.clear()
            parents = [r["event"] for r in window]
            require(not parents or list(history[-len(parents):]) == parents, "nonadjacent transition")
            code = request["action"]["id"]
            ordered = sorted(rows.values(), key=lambda r: _shape(r.cells)[:3])
            binding = [dict(key=r.key, site=r.site, columns=columns(r, frame, code, window)) for r in ordered]
            packet = dict(request, parents=parents, ancestry=[r["root"] for r in window],
                          views=[r["view"] for r in window]+[view], binding=binding)
            yield packet, None
        else:
            first = next(iter(rows.values()))
            group = _group(public, first)
            values = [rows[b["site"]].value for b in packet["binding"]]
            receipt = dict(event=first.event, group=group, stamp=digest(packet), values=values)
            yield packet, receipt
            if group == first.event and None not in values:
                window = window[-1:] + [dict(frame=frame, event=first.event, code=code, view=view, root=packet["root"])]
            else:
                window.clear()


def training(paths, limit):
    by_game = {}
    for path in paths:
        game = json.loads((path / "arc-source.json").read_bytes())["game_id"]
        require(family(game) not in by_game, "training includes repeated family")
        source = by_game[family(game)] = {}
        for packet, receipt in trace(path, limit):
            if not receipt or not packet["parents"] or receipt["group"] != receipt["event"] or None in receipt["values"]:
                continue
            for b, label in zip(packet["binding"], receipt["values"], strict=True):
                row = {k: packet[k] for k in ("game", "root", "before", "parents", "ancestry", "views")}
                row.update(event=receipt["event"], group=receipt["group"], point=packet["action"]["id"] == 6,
                           site=b["site"], columns=b["columns"], value=label)
                key = (packet["root"], b["site"])
                require(source.setdefault(key, row) == row, "duplicate source identity")
    return by_game


def manifest(target, sources):
    rows = [row for g in sorted(sources) if g != family(target) for key, row in sorted(sources[g].items())]
    families = sorted({family(r["game"]) for r in rows})
    owners = {}
    for r in rows:
        origin = family(r["game"])
        for token in [*r["views"], *r["parents"], *r["ancestry"], r["event"], r["root"]]:
            require(owners.setdefault(token, origin) == origin, "source families share roots or observations")
    data = dict(version=1, catalog=digest(rows), rows=len(rows), families=families)
    file = Path(__file__).parents[1] / "julia/TddESCat/src/RoleTransitions.jl"
    program = _declare("program", "TddESCat/RoleTransitions.jl#transition_plan!",
                       dict(version=1, columns=COLUMNS, minimum_families=2,
                            source_sha256=hashlib.sha256(file.read_bytes()).hexdigest()),
                       ["held_out", "bound"], ["history", "sources"], "role_predictions")
    prior = receipt = None
    if rows:
        prior = _declare("experience", "public-transition/" + data["catalog"], data,
                         ["held_out", "independent"], ["target"], "source_index", ["family/"+g for g in families])
        receipt = _use(prior, dict(target=target), data["catalog"], "transition_library", 0,
                       ["family/"+family(target)])
    return dict(target=target, program=program, prior=prior, receipt=receipt, data=data), rows


def _bits(mask):
    return [1 << i for i in range(6) if mask >> i & 1]


def _plan(source, domain, key):
    if key[4] == 0:
        return dict(status="missing_history", proofs=[], visited=0)
    # Independent of the Julia postings. Classify whole input rows by
    # equality pattern, then test all observable sublanguages.
    matched = defaultdict(list)
    for i in domain:
        r = source[i]
        signature = sum(1 << k for k, x in enumerate(key) if x and r["columns"][k] == x)
        matched[signature].append(i)
    available = sum(1 << k for k, x in enumerate(key) if x)
    groups, mixed, pure = {}, set(), {}
    visited = 0
    for m in range(64):
        if m & available != m:
            continue
        visited += all(m ^ bit in mixed for bit in _bits(m))
        ids = sorted(i for pattern, subset in matched.items() if pattern & m == m for i in subset)
        groups[m] = ids
        if len({family(source[i]["game"]) for i in ids}) < 2:
            continue
        answers = {source[i]["value"] for i in ids}
        if len(answers) == 1:
            pure[m] = next(iter(answers))
        else:
            mixed.add(m)
    proofs = []
    for m, value in pure.items():
        if any(k != m and k & m == k for k in pure):
            continue
        ids = groups[m]
        opposite = [next(i for i in groups[m ^ bit] if source[i]["value"] != value) for bit in _bits(m)]
        proofs.append(dict(mask=m, value=value, n=len(ids), roots=len({source[i]["root"] for i in ids}),
                           origins=sorted({family(source[i]["game"]) for i in ids}),
                           evidence=semantic_digest(ids), opposite=opposite))
    status = ("proposed" if proofs else "no_source" if not domain else
              "insufficient_families" if not mixed else "unresolved")
    return dict(status=status, proofs=proofs, visited=visited)


def address(code, key, proof):
    mask = proof["mask"]
    return code, mask, tuple(v if mask >> i & 1 else 0 for i, v in enumerate(key)), proof["value"]


def propose(m, source, packet, cache, retired, n):
    code = packet["action"]["id"]
    seen = {*packet["views"], *packet["parents"], *packet["ancestry"], packet["before"], packet["root"]}
    domain = tuple(i for i, r in source.items() if r["point"] == (code == 6)
                   and seen.isdisjoint([*r["views"], *r["parents"], *r["ancestry"], r["event"], r["root"]]))
    votes = None
    if m["receipt"]:
        votes = []
        for b in packet["binding"]:
            key = b["columns"]
            k = domain, key
            if k not in cache:
                cache[k] = _plan(source, domain, key)
            plan = cache[k]
            paths = [dict(p, removed=sorted(retired.get(address(code, key, p), ()))) for p in plan["proofs"]]
            answers = {p["value"] for p in paths if not p["removed"]}
            status = plan["status"]
            if status == "proposed":
                status = "withdrawn" if not answers else "probe" if len(answers) == 1 else "conflict"
            votes.append(dict(plan, status=status, expected=next(iter(answers)) if status == "probe" else None, proofs=paths))
        query = dict(packet=packet, catalog=m["data"]["catalog"])
        call = _use(m["program"], query, digest(votes), "role_transitions", n,
                    [packet["before"], *packet["parents"], *packet["ancestry"], m["receipt"]["receipt"]["id"]])
    else:
        call = dict(status="missing_premise", value=None, receipt=None)
    return dict(packet=packet, call=call, votes=votes, eligible=len(domain))

def pay(offer, receipt, retired, score, counts):
    packet, votes = offer["packet"], offer["votes"]
    code = packet["action"]["id"]
    bound = receipt["event"] == receipt["group"]
    flags = defaultdict(list)
    withdrawals = []
    counts["actions"] += 1
    counts["confirmed_actions"] += bound
    for i, (role, val) in enumerate(zip(packet["binding"], receipt["values"], strict=True)):
        v = votes[i] if votes is not None else dict(expected=None, status="no_library", proofs=[])
        counts["offers"] += 1
        counts["status_" + v["status"]] += 1
        if not bound or val is None:
            counts["unconfirmed" if not bound else "unread"] += 1
            continue
        for j, p in enumerate(v["proofs"]):
            if not p["removed"] and p["value"] != val:
                withdrawals.append([i+1, j+1])
        last = OUTCOMES[role["columns"][4]]
        external = v["expected"]
        for label, value in (("retention", "retained"), ("local_repeat", last), ("external", external)):
            score_role(score[label], val, value)
            if value is not None:
                flags[label].append(value == val)
        if external is not None:
            require(last is not None, "vote without confirmed history")
            counts["external_on_answered"] += external == val
            counts["repeat_on_answered"] += last == val
            counts["retention_on_answered"] += val == "retained"
            counts["repeat_corrected"] += last != val and external == val
            counts["repeat_lost"] += last == val and external != val
            counts["opposing_answers"] += last != external
            counts["change_corrected"] += val != "retained" and last != val and external == val
            counts["change_lost"] += val != "retained" and last == val and external != val
    if bound:
        for name in ("retention", "local_repeat", "external"):
            complete = flags[name]
            status = "any_conflict" if False in complete else "clean" if complete else "abstained"
            score[name]["actions_"+status] += 1
    counts["withdrawals"] += len(withdrawals)
    for i, j in withdrawals:
        key = packet["binding"][i-1]["columns"]
        p = votes[i-1]["proofs"][j-1]
        retired[address(code, key, p)].add(receipt["event"])
    return dict(root=packet["root"], receipt=receipt, bound=bound, live=votes is not None, withdrawals=withdrawals)


def _read(stream, kind, prices):
    item = next_record(stream, kind)
    require(set(item) == {"kind", "value", "price"} and set(item["price"]) == {"elapsed_ns", "allocated"}
            and all(type(x) is int and x >= 0 for x in item["price"].values()), "changed transition work")
    for label, x in item["price"].items():
        prices[kind+"_"+label] += x
    return item["value"]


def verify(paths, limit, stream):
    row = next_record(stream, "training")
    require(set(row) == {"kind", "version", "limit", "inputs", "elapsed_ns", "allocated"}
            and all(type(v) is int and v >= 0 for k, v in row.items() if k != "kind")
            and row["version"] == 1 and row["limit"] == limit and row["inputs"] == len(paths) > 1,
            "changed transition inputs")
    sources = training(paths, limit)
    totals, counts, prices = defaultdict(Counter), Counter(), Counter()
    folds = []
    for path in paths:
        game = json.loads((path / "arc-source.json").read_bytes())["game_id"]
        m, data = manifest(game, sources)
        source = dict(enumerate(data, 1))
        receipt = _read(stream, "library", prices)
        require(canonical(m) == canonical(receipt), "changed held-out certificate " + game)
        stats, score, retired, cache = Counter(), defaultdict(Counter), defaultdict(set), {}
        offer = None
        for packet, payment in trace(path, limit):
            if payment is None:
                require(offer is None, "unpaid transfer overwritten")
                proposal = _read(stream, "before", prices)
                offer = propose(m, source, packet, cache, retired, stats["actions"]+1)
                require(canonical(offer) == canonical(proposal), f"changed transition forecast {game} {packet['before']}")
            else:
                require(offer is not None, "unrequested payment")
                measured = _read(stream, "after", prices)
                expected = pay(offer, payment, retired, score, stats)
                require(canonical(measured) == canonical(expected), "changed outcome, ancestry or withdrawal")
                offer = None
        require(offer is None, "missing payment")
        stats["retired"] = len(retired)
        counts.update(stats)
        folds.append(dict(game=game, scores=score, counts=stats))
        for k, v in score.items():
            totals[k].update(v)
    require(next(stream, None) is None, "extra transfer")
    return dict(training=row, folds=folds, scores=totals, counts=counts, prices=prices)


if __name__ == "__main__":
    import sys
    with Path(sys.argv[1]).open() as stream:
        print(json.dumps(verify([Path(p) for p in sys.argv[3:]], int(sys.argv[2]), stream), sort_keys=True))
