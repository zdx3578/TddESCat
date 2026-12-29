"""Supplementary SDK probes at a frozen public prefix, with no solver authority.

Replay the selected command and the actual early-removal winner even when
the generated offer itself was not chosen. Distinguish such indirect changes
from an exercise of the generated program.
"""
from collections import Counter
from contextlib import nullcontext

from scripts.v21_collect import plan, save
from scripts.v22_forks import capture_arm, file_digest, official, read, read_arm
from scripts.v22_generated_forks import requests
from scripts.v22_operational import digest, require
from tests.bench.v21_quotient_live import verify_bundle
from tests.bench.v22_reversible_arms import archived


def branch_key(game, prefix, command):
    return digest([game, prefix, list(command)])


def partition(offers, wires):
    """Make every sampling decision using the original offers only."""
    arms, prefixes = [], set()
    for offer in offers:
        g, p = offer["game"], offer["prefix"]
        selected, without = offer["selected"], offer["without"]
        require((g, p) not in prefixes and offer["changed"] is (selected != without)
                and (not offer["direct"] or offer["proposed"] == selected and offer["changed"]),
                "repeated claim or changed permission")
        prefixes.add((g, p))
        if not offer["changed"]:
            continue
        for cmd in (selected, without):
            key = branch_key(g, p, cmd)
            old = wires.get(key)
            prior = dict(seal=old[1], sha256=old[2]["sha256"]) if old else None
            arms.append(dict(key=key, game=g, prefix=p, action=cmd, prior=prior))
    return arms


def receipts(seen, proof, index):
    if proof["status"] == "divergent":
        require(0 <= proof["first"] == proof["verified"] < index, "missing divergence")
    else:
        require(proof["status"] in ("aligned", "boundary") and proof["verified"] == index,
                "not a complete branch")
    tags = {(k, proof[k]) for k in ("guid", "card")}
    require(all(v for _, v in tags) and not tags & seen, "repeated physical payment")
    seen.update(tags)


def old_probes(folder):
    """Only expose each archive's own first arms. Imported arms retain the original seal."""
    committed, summary = read(folder/"commit.json"), read(folder/"summary.json")
    seal = file_digest(folder/"commit.json")
    require(summary["seal"] == seal, "different prior comparison")
    if committed.get("authority") == "diagnostic_only":
        for row in summary["records"]:
            key = row["pair"]
            pair = committed["pairs"][key]
            for i, (task, result) in enumerate(zip(pair["actions"], row["trials"], strict=True)):
                cmd = result["command"]
                require(task["command"] == cmd, "different prior command")
                if not task["old_first"]:
                    yield pair["game"], pair["prefix"], cmd, (folder/f"{key}-{i}.jsonl.gz", seal, result["first"])
    elif committed.get("authority") == "dispatch_probe":
        for arm, proof in zip(committed["arms"], summary["proofs"], strict=True):
            if arm["prior"] is None:
                yield arm["game"], arm["prefix"], arm["action"], (folder/(arm["key"]+".jsonl.gz"), seal, proof)
    elif "schedule" in committed and "limit" in committed:
        checked = read(folder/"progress.json")
        for job, paid in zip(committed["schedule"], checked, strict=True):
            game = job["game"]
            base = folder/game/"generated"
            stamp = file_digest(base/"scheduled.json")
            require(read(base/"summary.json") == paid and paid["game"] == game and paid["seal"] == stamp,
                    "misbound archived prefix")
            for i, (claim, r) in enumerate(zip(job["plans"], paid["receipts"], strict=True)):
                require(i == r["index"] and r["reuse"] is None, "not an original pair")
                for label in ("selected", "alternative"):
                    yield game, claim["prefix"], claim[label], (base/label/f"{i}.jsonl.gz", stamp, r["arms"][label])
    else:
        wires, _ = archived(folder)
        for key, wire in wires.items():
            if len(key) == 3:
                yield *key, wire


def prior_probes(folders):
    old, pins = {}, []
    for folder in folders:
        for game, prefix, cmd, wire in old_probes(folder):
            key = branch_key(game, prefix, cmd)
            require(key not in old, "ambiguous reference probe")
            old[key] = wire
        pins.append(dict(commit=file_digest(folder/"commit.json"), summary=file_digest(folder/"summary.json")))
    return old, pins


def offers_at(result, history, plans):
    """The input has already passed the original checks and the early-removal audit."""
    game = result["game"]
    tasks = requests(history, plans, [])
    cases = {task["plan"]["id"]: task for task in tasks}
    offers, by_prefix = [], {}
    for row in result["rows"]:
        if not (question := row.get("request")):
            continue
        pair = question["pair_id"]
        if pair is None:
            require(not question["changed"] or question["without"][0] == 7,
                    "changed vote without a comparison")
            continue
        task = cases.pop(pair)
        plan = task["plan"]
        require(row["command"] == plan["command"] and row["decision"] == plan["decision_sha256"]
                and row["prefix"] == plan["prefix"] and plan["selected"] == row["action"] == question["selected"]
                and plan["without"] == question["without"] == row["suppliers"]["generated_route"]["without"],
                "stale vote or prefix")
        by_prefix[game, row["prefix"]] = task["index"]
        offers.append(dict(game=game, step=row["step"], command=row["command"], decision=row["decision"],
                           prefix=row["prefix"], plan=pair, contract=question["contract"], proposed=question["proposed"],
                           selected=question["selected"], without=question["without"], direct=question["direct"],
                           changed=question["changed"]))
    require(not cases and len(offers) == len(by_prefix), "missing or repeated contrast")
    return offers, by_prefix


def run(source, jobs, folder, prior, *, collect):
    """Strict precommitment, then read original bytes and reject extraneous or missing arms."""
    old, stamps = prior_probes(prior)
    offers, states, observed = [], {}, {}
    for game, (result, history, plans) in jobs.items():
        cases, indices = offers_at(result, history, plans)
        offers.extend(cases)
        states.update(indices)
        observed[game] = dict(actions=len(result["rows"]), resets=len(result["resets"]), prefix=result["prefix"],
                              commitment=result["commitment"], scheduled=len(cases),
                              requests=sum("request" in row for row in result["rows"]))
    arms = partition(offers, old)
    contract = dict(schema=1, authority="dispatch_probe", rule="all_changed_selected_against_early_removal",
                    original_credit=False, source=source, earlier=stamps, observed=observed, offers=offers, arms=arms)
    fixed = folder/"commit.json"
    if collect:
        games, bundle = plan()
        verify_bundle(bundle, games)
        require(set(jobs) <= set(games), "not from the registered games")
        folder.mkdir()
        save(fixed, contract)
    require(read(fixed) == contract, "different frozen prefix, scope or reference arm")
    seal = file_digest(fixed)
    names = {arm["key"]+".jsonl.gz" for arm in arms if not arm["prior"]}
    server = official(bundle, folder) if collect and names else nullcontext(None)
    outputs, ids, proofs, counts = {}, set(), [], Counter()
    with server as base:
        for arm in arms:
            require(file_digest(fixed) == seal, "changed precommitment")
            game, p, cmd, key = (arm[k] for k in ("game", "prefix", "action", "key"))
            n = states[game, p]
            prefix = jobs[game][1][:n]
            wire, stamp, earlier = old.get(key, (folder/(key+".jsonl.gz"), seal, None))
            if base and not earlier:
                capture_arm(base, game, prefix, cmd, wire, stamp)
            proof, reply = read_arm(game, prefix, cmd, wire, stamp)
            require(not earlier or proof == earlier, "prior receipt no longer matches")
            receipts(ids, proof, n)
            outputs[key] = proof, reply
            proofs.append(proof)
            counts.update([proof["status"], "reused" if earlier else "collected"])
            if collect:
                save(folder/"progress.json", proofs)
    require(file_digest(fixed) == seal and names == {x.name for x in folder.glob("*.jsonl.gz")}
            and (not arms or read(folder/"progress.json") == proofs), "missing or extra probe")
    summary = dict(seal=seal, counts=dict(counts), proofs=proofs)
    if collect:
        save(folder/"summary.json", summary)
    require(summary == read(folder/"summary.json"), "changed branch evidence")
    return outputs, dict(seal=seal, summary=file_digest(folder/"summary.json"), counts=dict(counts))
