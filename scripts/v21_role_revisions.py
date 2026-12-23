"""Recover all four role comparisons from public inputs, before reading the paid target."""

from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

from scripts.v14_public_validation import semantic_digest
from scripts.v21_order_knowledge import _declare, _use, score_role
from scripts.v21_order_transfer import family, next_record, require
from scripts.v21_role_transitions import OUTCOMES, _read, manifest, pay, propose, trace, training
from tests.bench.v14_computation_process import canonical, digest


ARMS = ("recent", "prior", "local_only", "combined")


def program():
    path = Path(__file__).parents[1] / "julia/TddESCat/src/RoleRevisions.jl"
    return _declare("program", "TddESCat/RoleRevisions.jl#revision_trial!",
                    dict(version=1, minimum_families=2, previous="retained",
                         source_sha256=sha256(path.read_bytes()).hexdigest()),
                    ["frozen", "bound"], ["transition", "local_observations"], "role_comparison")


def _address(packet, binding):
    support, peers, _, contact, _, _ = binding["columns"]
    return packet["action"]["id"], binding["key"], tuple(binding["site"]), support, peers, contact


def _corroborate(source, packet, key, vote):
    ignored = {packet["root"], packet["before"], *packet["parents"], *packet["ancestry"], *packet["views"]}
    for p in vote["proofs"]:
        if p["removed"] or p["value"] != vote["expected"]:
            continue
        hits = []
        for i, r in source.items():
            if r["point"] != (packet["action"]["id"] == 6) or r["columns"][4] != 1:
                continue
            if any(p["mask"] >> k & 1 and v != r["columns"][k] for k, v in enumerate(key)):
                continue
            if not ignored.isdisjoint([r["event"], r["root"], *r["views"], *r["ancestry"], *r["parents"]]):
                continue
            require(r["value"] == p["value"], "change conflicts with a source")
            hits.append(i)
        families = sorted({family(source[i]["game"]) for i in hits})
        if len(families) >= 2:
            return dict(mask=p["mask"], families=families, rows=len(hits), evidence=semantic_digest(hits))
    return None


def comparison(source, packet, b, witness, vote):
    last = OUTCOMES[b["columns"][4]]
    prediction = vote["expected"] if vote else None
    prior = prediction or last
    independent = combined = last
    correction = None
    if not last:
        status = "no_history"
    elif last != "retained":
        status = "recent_change"
    elif len(witness) > 1:
        status = "local_conflict"
    elif witness:
        independent = combined = witness[0]["value"]
        status = "local_agreement" if independent == last else "local_change"
    elif prior == last:
        status = "agreement" if prediction else "no_projection"
    else:
        correction = _corroborate(source, packet, b["columns"], vote)
        if correction:
            status, combined = "external_change", prior
        else:
            status = "unsupported_binding"
    return dict(recent=last, prior=prior, local_only=independent, combined=combined, status=status, correction=correction)


def forecast(article, raw, source, memory, at):
    packet = raw["packet"]
    reads = [packet["before"], *packet["parents"], *packet["ancestry"]]
    if raw["votes"] is not None:
        reads.append(raw["call"]["receipt"]["id"])
    witnesses, answers = [], []
    for i, b in enumerate(packet["binding"]):
        history = memory.get(_address(packet, b), {}) if packet["parents"] and b["columns"][4] == 1 else {}
        rows = list(history.values())
        witnesses.append(rows)
        for r in rows:
            reads.extend((r["root"], r["event"]))
        vote = raw["votes"][i] if raw["votes"] is not None else None
        answers.append(comparison(source, packet, b, rows, vote))
    query = dict(transition=digest(raw), witnesses=witnesses)
    call = _use(article, query, digest(answers), "role_revision", at, reads)
    return dict(raw=raw, witnesses=witnesses, call=call, answers=answers)


def settle(memory, packet, receipt):
    readable = receipt["event"] == receipt["group"] and None not in receipt["values"]
    if not packet["parents"] or not readable:
        memory.clear()
    if readable:
        for b, value in zip(packet["binding"], receipt["values"], strict=True):
            known = memory.setdefault(_address(packet, b), {})
            known.setdefault(value, dict(event=receipt["event"], root=packet["root"], value=value))
    return readable


def score_comparison(answers, paid, scores, totals):
    values = paid["receipt"]["values"]
    totals["actions"] += 1
    totals["roles"] += len(values)
    if not paid["bound"] or None in values:
        category = "unread" if paid["bound"] else "unconfirmed"
        totals[category+"_actions"] += 1
        totals[category+"_roles"] += len(values)
        return
    totals["confirmed_actions"] += 1
    flags = defaultdict(list)
    for result, value in zip(answers, values, strict=True):
        totals["status_" + result["status"]] += 1
        for arm in (*ARMS, "retention"):
            expected = result[arm] if arm in ARMS else "retained"
            score_role(scores[arm], value, expected)
            if expected:
                flags[arm].append(expected == value)
        if result["recent"] is None:
            continue
        for k, v in (("prior", "recent"), ("combined", "local_only"), ("combined", "recent"), ("combined", "prior")):
            a, b = result[k], result[v]
            if a != b:
                prefix = k + "_vs_" + v
                totals[prefix+"_disagree"] += 1
                totals[prefix+"_gain"] += (a == value)
                totals[prefix+"_loss"] += (b == value)
                totals[prefix+"_change_gain"] += (value != "retained" and a == value)
                totals[prefix+"_change_loss"] += (value != "retained" and b == value)
        interaction = sum((result[k] == value) * w for k, w in zip(ARMS, (1, -1, -1, 1), strict=True))
        totals["interaction"] += interaction
        totals["interaction_changed"] += interaction * (value != "retained")
    for arm in (*ARMS, "retention"):
        answered = flags[arm]
        state = "abstained" if not answered else "clean" if all(answered) else "any_conflict"
        scores[arm]["actions_" + state] += 1


def verify(spec, stream):
    payload = Path(spec).read_bytes()
    plan = json.loads(payload)
    first = next_record(stream, "training")
    require(set(first) == {"kind", "version", "plan", "elapsed_ns", "allocated"}
            and first["plan"] == sha256(payload).hexdigest() and first["version"] == 1
            and all(type(first[f]) is int and first[f] >= 0 for f in ("allocated", "elapsed_ns")),
            "changed revision plan")
    limit, after, fit = plan["limit"], plan["after"], plan["fit_until"]
    require(0 < fit <= after < limit and len(plan["training"]) > 1 and plan["targets"], "invalid revision split")
    sources = training([Path(p) for p in plan["training"]], fit)
    prices = Counter()
    seen, folds = set(), []
    summary = defaultdict(lambda: defaultdict(Counter))
    for path in map(Path, plan["targets"]):
        game = json.loads((path / "arc-source.json").read_bytes())["game_id"]
        require(family(game) not in seen, "repeated target")
        seen.add(family(game))
        m, data = manifest(game, sources)
        source = dict(enumerate(data, 1))
        article = program()
        expected = dict(manifest=m, program=article)
        require(canonical(expected) == canonical(_read(stream, "library", prices)), "changed revision library")
        cache, memory, retired, price = {}, {}, defaultdict(set), Counter()
        raw_counts, raw_scores = Counter(), defaultdict(Counter)
        by_phase = defaultdict(lambda: defaultdict(Counter))
        offer = None
        for packet, receipt in trace(path, limit):
            if not receipt:
                require(offer is None, "overwritten comparison")
                at = raw_counts["actions"] + 1
                raw = propose(m, source, packet, cache, retired, at)
                offer = forecast(article, raw, source, memory, at)
                require(canonical(_read(stream, "before", price)) == canonical(offer),
                        f"altered role comparison {game} {packet['before']}")
                continue
            require(offer is not None, "missing comparison")
            paid = pay(offer["raw"], receipt, retired, raw_scores, raw_counts)
            expected = dict(paid=paid, live=True, readable=settle(memory, packet, receipt))
            require(canonical(expected) == canonical(_read(stream, "after", price)), "altered role settlement")
            sequence = json.loads((path / "events" / (receipt["event"] + ".json")).read_bytes())["sequence"]
            scores = by_phase["later" if sequence > after else "prefix"]
            score_comparison(offer["answers"], paid, scores, scores["totals"])
            offer = None
        require(offer is None, "unpaid revisions")
        for phase, records in by_phase.items():
            for key, value in records.items():
                summary[phase][key].update(value)
        prices.update(price)
        folds.append(dict(game=game, phases=by_phase, raw=raw_counts, retired=len(retired), price=price))
    require(next(stream, None) is None, "extra revisions")
    return dict(training=first, folds=folds, summary=summary, prices=prices)


if __name__ == "__main__":
    import sys
    with Path(sys.argv[1]).open() as stream:
        print(json.dumps(verify(sys.argv[2], stream), sort_keys=True))
