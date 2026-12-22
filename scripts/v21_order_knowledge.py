"""Replay scoped knowledge reads and both local and transferred answers."""

from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path

from scripts.v21_order_transfer import (
    evaluate_vote, family, minimal_keys, next_record, order_prefix, require,
)
from tests.bench.v14_computation_process import canonical, digest


DOMAIN = "public-relative-port/v1/"
RIGHTS = {"theorem": "deduction", "program": "computation", "experience": "prior", "advice": "question"}


def _axes(role):
    return [sorted(axis) if isinstance(axis, frozenset) else axis for axis in role.axes]


def _group(public, sample):
    event = json.loads((public / "events" / (sample.event + ".json")).read_bytes())
    require(event["event_id"] == sample.event, "renamed event")
    return _confirmation(public, event)


def _confirmation(public, event):
    file = public / "checks" / (event["command_ref"] + ".json")
    if not file.is_file():
        return None
    check = json.loads(file.read_bytes())
    require(check["event_ref"] == event["event_id"], "unrelated confirmation source")
    row = check.get("coverage")
    if row is None:
        return None
    require(row["before"] == event["before_ref"] and row["action"] == event["action"], "moved confirmation")
    group = row.get("confirmation_group")
    require(group is None or type(group) is str and group, "malformed confirmation")
    return group


def _prefix(path, limit, version):
    if version == 1:
        return order_prefix(path, limit)
    return order_prefix(path, limit, confirmed=lambda p, e: _confirmation(p, e) == e["event_id"])


def _dataset(paths, limit, version=2):
    # No labels are made available for the evaluated family. In the other
    # folds the same source is only a library of already-paid observations.
    sources, missing, repeated = defaultdict(dict), Counter(), Counter()
    for path in paths:
        game = json.loads((path / "arc-source.json").read_bytes())["game_id"]
        name = family(game)
        require(name not in sources, "repeated target family")
        stored = sources[name]
        for before, rows in _prefix(path, limit, version):
            if before is not None:
                binding = before
                continue
            group = _group(path, next(iter(rows.values())))
            if group is None:
                missing[name] += len(rows)
                continue
            if group != next(iter(rows.values())).event:
                repeated[name] += len(rows)
                continue
            for site, sample in rows.items():
                key = sample.root, site
                row = dict(game=game, root=sample.root, event=sample.event, group=group, key=sample.role.key,
                           site=site, axes=_axes(sample.role), value=sample.value)
                if version == 2:
                    row.update(before=binding["before"], action=binding["action"], history=sample.role.history,
                               reads=sample.role.reads)
                require(stored.setdefault(key, (row, sample)) == (row, sample), "repeated role changed")
    return sources, missing, repeated


def _declare(kind, locator, material, premises, inputs, output, groups=()):
    body = dict(kind=kind, locator=locator, version=1, acquired=0, definition=digest(material),
                purpose=RIGHTS[kind], premises=premises, inputs=inputs, output=output, effect="pure",
                groups=sorted(groups), distance=1 if kind == "experience" else None, parents=[])
    return dict(body=body, id="knowledge-source/" + digest(body))


def _use(source, query, answer, reader, at, refs):
    body = dict(source=source["id"], version=1, reader=reader, at=at, purpose=source["body"]["purpose"],
                argument=digest(query), answer=digest(answer), reads=sorted(set([source["id"], *refs])))
    return dict(status="read", value=answer, receipt=dict(body, id="knowledge-use/" + digest(body)))


def _manifest(target, sources, missing, repeated, version=2):
    foreign = sorted((k, v) for g in sources if g != family(target) for k, v in sources[g].items())
    records = [row for _, (row, _) in foreign]
    families = sorted({family(r["game"]) for r in records})
    catalog = defaultdict(list)
    for _, (_, sample) in foreign:
        catalog[sample.role.key].append(sample)
    data = dict(version=version, domain=DOMAIN, catalog=digest(records), rows=len(records), families=families)
    source = Path(__file__).parents[1] / "julia/TddESCat/src/OrderTransfer.jl"
    program = _declare("program", "TddESCat/OrderTransfer.jl#transfer_proposal",
                       dict(version=1, inputs=["roles", "prior"], output="hypotheses",
                            procedure="transfer_proposal", domain=DOMAIN,
                            source_sha256=hashlib.sha256(source.read_bytes()).hexdigest()),
                       ["pinned", "bound"], ["roles", "prior"], "hypotheses")
    premise = ["same_binding", "all_hits", "one_value"]
    theorem = _declare("theorem", "TddESCat/OrderKnowledge.jl#projection",
                       dict(property="projection_single_valued_on_matches", version=1, premises=premise),
                       premise, ["role", "hits"], "single_value")
    advice = _declare("advice", "v21/role-change-vs-retention",
                      dict(problem="find_disagreement_with_retention", version=1),
                      ["readable", "disagreement"], ["proposal"], "role_question")
    prior = receipt = None
    if records:
        prior = _declare("experience", "public-order/" + data["catalog"], data,
                         ["held_out", "prefixes", "confirmation"], ["target"], "source_index",
                         ["family/" + g for g in families])
        receipt = _use(prior, dict(target=target), data["catalog"], "order_transfer_library",
                       0, ["family/" + family(target)])
    return dict(version=version, target=target, data=data, missing=sum(n for g, n in missing.items() if g != family(target)),
                repeated=sum(n for g, n in repeated.items() if g != family(target)),
                program=program, theorem=theorem, advice=advice, prior=prior, receipt=receipt), catalog


def _local(role, code):
    return role.key, code, role.site, role.axes[:4]


def _binding(manifest, root, prior, code, n, memory, role, vote, program):
    records = memory.get(_local(role, code), ())
    groups = sorted({g for g, v in records})
    observed = {v for g, v in records}
    local = next(iter(observed)) if len(observed) == 1 else None
    baseline = dict(groups=groups, status="observed" if local else "ambiguous" if observed else "unseen", value=local)
    external = vote["expected"] if vote else None
    conflict = bool(local and external and local != external)
    combined = None if conflict else local or external
    test = question = None
    if external:
        bind = dict(root=root, key=role.key, site=role.site)
        witnesses = [h["address"] for h in vote["hypotheses"] if not h["withdrawn"]]
        claim = dict(bind=bind, expected=external, addresses=witnesses)
        test = _use(manifest["theorem"], claim, external, "order_projection", n, [program["receipt"]["id"]])
        issue = dict(bind=bind, external=external, local_value=local)
        question = (_use(manifest["advice"], issue, bind, "order_disagreement", n,
                         [test["receipt"]["id"], *groups, prior]) if external != "retained" or conflict
                    else dict(status="missing_premise", value=None, receipt=None))
    return dict(key=role.key, site=role.site, baseline=baseline, external=external, combined=combined,
                conflict=conflict, test=test, question=question)


def _offer(original, roles, sites, manifest, catalog, plans, revoked, memory, n):
    require(len(sites) == len(roles) and set(sites) == roles.keys(), "incomplete action domain")
    code = original["action"]["id"]
    ordered = [roles[s] for s in sites]
    frozen, proposals = None, []
    if manifest["receipt"]:
        for role in ordered:
            if role.key not in plans:
                all_rows = catalog[role.key]
                source = {i: r for i, r in enumerate(all_rows, 1) if r.value is not None}
                plans[role.key] = source, minimal_keys(list(source.values())), len(all_rows)
            source, keys, total = plans[role.key]
            proposals.append(dict(evaluate_vote(original["game"], role, source, keys, revoked, code), n=total))
        frozen = dict(original, proposals=proposals)
        query = dict(original, catalog=manifest["data"]["catalog"],
                     bindings=[dict(key=r.key, site=r.site, axes=_axes(r)) for r in ordered])
        reads = [manifest["receipt"]["receipt"]["id"], original["before"]]
        if manifest["version"] == 2:
            for binding, r in zip(query["bindings"], ordered, strict=True):
                binding.update(history=r.history, reads=r.reads)
                reads.extend(r.history)
        call = _use(manifest["program"], query, digest(frozen), "order_transfer", n, reads)
    else:
        call = dict(status="missing_premise", value=None, receipt=None)
    claims = [_binding(manifest, original["root"], original["before"], code, n, memory, r,
                       proposals[i] if frozen else None, call) for i, r in enumerate(ordered)]
    return dict(original, sequence=n, frozen=frozen, call=call, claims=claims)


def score_role(score, value, prediction):
    score["questions"] += 1
    if value is None:
        score["unread"] += 1
        return
    score["readable"] += 1
    changed = value != "retained"
    score["changes"] += changed
    if prediction is None:
        score["abstain"] += 1
        score["abstain_changed"] += changed
        return
    score["answered"] += 1
    score["correct"] += value == prediction
    score["conflicts"] += value != prediction
    score["retention_on_answered"] += not changed
    score["changed_answered"] += changed
    score["correct_change"] += changed and value == prediction
    score["missed_change"] += changed and prediction == "retained"
    score["wrong_change_class"] += changed and value != prediction and prediction != "retained"
    score["false_change"] += not changed and prediction != "retained"


def _pay(public, offer, rows, memory, revoked, scores, stats, version=2):
    first = next(iter(rows.values()))
    group = _group(public, first)
    proposals = (offer["frozen"] or {}).get("proposals", ())
    reviews = [] if proposals else None
    reports = []
    local = []
    codes, eligible = defaultdict(list), defaultdict(list)
    for i, claim in enumerate(offer["claims"]):
        sample = rows[tuple(claim["site"])]
        group_seen = group in claim["baseline"]["groups"]
        fresh = bool(group and group == first.event and not group_seen)
        require(sample.root == offer["root"] and sample.event == first.event and sample.role.key == claim["key"],
                "mixed observed action")
        value = sample.value
        if proposals:
            p = proposals[i]
            certified = value if version == 1 or group == sample.event else None
            result = ("unread" if certified is None else "abstain" if p["expected"] is None else
                      "agreement" if certified == p["expected"] else "conflict")
            withdraw = [h["address"] for h in p["hypotheses"] if not h["withdrawn"]
                        and certified is not None and h["value"] != certified]
            reviews.append(dict(event=sample.event, value=certified, result=result, withdraw=withdraw))
            stats["source_" + p["status"]] += 1
            stats["withdraw"] += len(withdraw)
        question = (claim["question"] or {}).get("status") == "read"
        stats["questions"] += question
        stats["question_readable"] += question and value is not None
        stats["local_external_conflict"] += claim["conflict"]
        stats["fresh" if fresh else "unconfirmed" if not group else "repeat"] += 1
        reports.append(dict(value=value, fresh=fresh, question=question))
        if group == first.event and value is not None:
            local.append((_local(sample.role, offer["action"]["id"]), (group, value)))
        answers = dict(retention="retained", local=claim["baseline"]["value"],
                       external=claim["external"], combined=claim["combined"])
        if fresh and value is not None:
            a, b = answers["local"], answers["combined"]
            stats["extra_correct"] += b == value and a != value
            stats["lost_correct"] += b != value and a == value
            stats["extra_conflict"] += b not in (None, value) and a in (None, value)
            stats["removed_conflict"] += a not in (None, value) and b in (None, value)
        for k, answer in answers.items():
            score_role(scores[k], value, answer)
            if fresh:
                score_role(scores["fresh_" + k], value, answer)
            if answer is not None and value is not None:
                codes[k].append(answer == value)
                if fresh:
                    eligible[k].append(answer == value)
    for key in ("retention", "local", "external", "combined"):
        for label, outcomes in ((key, codes[key]), ("fresh_" + key, eligible[key])):
            if label != key and not any(r["fresh"] for r in reports):
                continue
            outcome = "any_conflict" if False in outcomes else "clean" if outcomes else "abstained"
            scores[label]["actions_" + outcome] += 1
    for key, value in local:
        memory[key].append(value)
    for r in reviews or ():
        for address in r["withdraw"]:
            revoked[address].add(r["event"])
    result = dict(root=offer["root"], event=first.event, group=group, reviews=reviews, results=reports)
    if version == 2:
        result.update(confirmation=group == first.event, active_prior=offer["frozen"] is not None)
    return result


def _next(stream, kind, payload, cost):
    record = next_record(stream, kind)
    require(set(record) == {"kind", payload, "price"} and set(record["price"]) == {"elapsed_ns", "allocated"},
            "changed role ledger")
    for k, v in record["price"].items():
        require(type(v) is int and v >= 0, "bad prior work price")
        cost[kind + "_" + k] += v
    return record[payload]


def verify_study(paths, limit, stream):
    start = next_record(stream, "training")
    version = start.get("version", 1)
    fields = {"inputs", "limit", "kind", "elapsed_ns", "allocated"}
    require(type(version) is int and version in (1, 2)
            and set(start) == (fields if version == 1 else fields | {"version"})
            and type(start["inputs"]) is int and start["inputs"] == len(paths) and len(paths) > 1
            and type(start["limit"]) is int and start["limit"] == limit
            and all(type(start[k]) is int and start[k] >= 0 for k in ("elapsed_ns", "allocated")),
            "changed training scope")
    sources, missing, repeated = _dataset(paths, limit, version)
    folds = []
    totals, counts, total_cost = defaultdict(Counter), Counter(), Counter()
    for path in paths:
        game = json.loads((path / "arc-source.json").read_bytes())["game_id"]
        manifest, catalog = _manifest(game, sources, missing, repeated, version)
        cost = Counter()
        require(canonical(_next(stream, "library", "manifest", cost)) == canonical(manifest),
                "changed prior, assumptions or source identity")
        revoked, memory, scores = defaultdict(set), defaultdict(list), defaultdict(Counter)
        stats, plans = Counter(), {}
        offer = None
        for before, rows in _prefix(path, limit, version):
            if before is not None:
                require(offer is None, "unpaid action overwritten")
                frozen = _next(stream, "before", "trial", cost)
                sites = [tuple(c["site"]) for c in frozen["claims"]]
                if not next(iter(rows.values())).axes[5]:
                    memory.clear()
                stats["actions"] += 1
                offer = _offer(before, rows, sites, manifest, catalog, plans, revoked, memory, stats["actions"])
                require(canonical(frozen) == canonical(offer), "foreign command, local history or permission")
            else:
                require(offer is not None, "response without a prior")
                receipt = _next(stream, "after", "settlement", cost)
                result = _pay(path, offer, rows, memory, revoked, scores, stats, version)
                require(canonical(receipt) == canonical(result), "changed prior withdrawal or measurement")
                offer = None
        require(offer is None, "unsettled final forecast")
        folds.append(dict(game=game, scores=scores, counts=stats, cost=cost))
        for k, score in scores.items():
            totals[k].update(score)
        counts.update(stats)
        total_cost.update(cost)
    require(next(stream, None) is None, "extra trial")
    return dict(training=start, folds=folds, scores=totals, counts=counts, cost=total_cost, version=version)


if __name__ == "__main__":
    import sys
    with Path(sys.argv[1]).open() as trace:
        print(json.dumps(verify_study([Path(p) for p in sys.argv[3:]], int(sys.argv[2]), trace), sort_keys=True))
