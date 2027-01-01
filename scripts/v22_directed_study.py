"""Replay the sealed panel. Match comparisons only before branching."""
from __future__ import annotations

import argparse
from collections import Counter
from functools import lru_cache
import gzip
import json
import math
import struct
from pathlib import Path

from scripts.v22_directed_receipts import probability
from scripts.v22_revision_uses import Origins
from tests.bench.v21_unseen_protocol import RESET, Issue, canonical, digest, require, validate_reply
from tests.bench.v22_directed_live import Schedule, effects, grid_to_screen, sha, verify_one

def audit_score(offer, paid, observations, weights, updated, version):
    h = offer["issue"]["header"]
    if "target" not in h:
        require(paid["score"] == {"status": "unavailable"}, "score without observation")
        return None
    t = h["target"]
    r, c = divmod(t["site"]-1, 64)
    hits = []
    for _, _, first, frames, cmd in observations:
        old, new = first[r][c], frames[-1][r][c]
        hits.append(((0 if old == new else 256*old+new) == t["token"], list(cmd)))
    support = set(x for row in observations for x in row[:2])
    def terms(cmd, y):
        n = sum(v == y for v, _ in hits)
        matches = hits.count((y, cmd))
        a, x, z = cmd
        key = str((a*65+x+1)*65+z+1)
        label = str(y).lower()
        return math.log((n+1)/(len(hits)+2)), {label: 1., "command/"+key+"/"+label: 1., "support": matches/(1+n)}
    labels = [False, True]
    record = offer["calibration"]
    selected = paid["selected"]
    require(record and record["data"]["labels"] == ["false", "true"] and
            record["data"]["version"] == version and record["data"]["command"] == selected
            and record["data"]["scope"] == t["scope"] and record["data"]["menu"] == h["menu"]
            and record["data"]["prefix"] == h["before"], "wrong score model")
    for source, y in zip(record["sources"], labels, strict=True):
        label, scope, bias, features, sources = source
        expected, features0 = terms(selected, y)
        require(label == str(y).lower() and scope == t["scope"] and set(sources) == support | {scope}
                and math.isclose(struct.unpack(">d", int(bias,2).to_bytes(8,"big"))[0], expected, abs_tol=1e-12)
                and {k: probability(v) for k, v in features} == features0, "non-public calibration feature")
    for row in h["predictions"]:
        scores = []
        for y in labels:
            base, x = terms(row["cmd"], y)
            scores.append(base+sum(v*weights.get(k, 0) for k, v in x.items()))
        forecast = 1/(1+math.exp(scores[0]-scores[1]))
        require(row["version"] == version and math.isclose(probability(row["probability"]), forecast,
                abs_tol=1e-12), "score not obtained from paid updates")
    before, after = map(probability, record["data"]["forecast"])
    current, = [row for row in h["predictions"] if row["cmd"] == selected]
    require(after == probability(current["probability"]) and math.isclose(before + after, 1), "wrong selected score")
    group = paid["group"]
    status = ("repeated_group" if group in updated else "incomparable" if not paid["comparable"] else
              "same_source" if group in support else "disabled" if not h["options"]["numerical"] else "updated")
    actual = paid["score"]
    require(actual["status"] == status, "unauthorized or missing adjustment")
    if status == "updated":
        loss = -math.log(after if paid["measured"] else before)
        step = probability(record["data"]["rate"])
        gradient = Counter()
        for y, p in zip(labels, [before, after]):
            _, x = terms(selected, y)
            for k, v in x.items():
                gradient[k] += (p - (y == paid["measured"]))*v
        require(math.isclose(loss, actual["loss"], abs_tol=1e-12)
                and actual["gradient"].keys() == gradient.keys()
                and all(math.isclose(actual["gradient"][k], v, abs_tol=1e-12) for k, v in gradient.items()),
                "changed reverse derivative")
        for k, v in gradient.items():
            weights[k] = weights.get(k, 0) - step*v
        updated.add(group)
    return after

def audit_goals(offer):
    header = offer["issue"]["header"]
    if "target" not in header:
        return
    rows = offer["conditions"]["records"]
    cases = offer["cases"]
    universe = set()
    for r in rows:
        universe.add(r["needs"])
        require(r["expects"] is (r["condition"] == 0 and bool(r["paths"]["sufficient"])) and
                r["excludes"] is (r["condition"] == 1 and bool(r["paths"]["necessary"])), "changed rule support")
    if not header["options"]["goal"]:
        require(cases is None, "goal intervention bypass")
        return
    require([k["cmd"] for k in cases] == [c for c in header["menu"] if any(r["command"] == c for r in rows)],
            "dropped branch")
    for k in cases:
        pred, = [r for r in header["predictions"] if r["cmd"] == k["cmd"]]
        relevant = [r for r in rows if r["command"] == k["cmd"]]
        win, fail, unknown = (set(k[key]) for key in ("witnesses", "ruled_out", "open"))
        require(win <= {r["needs"] for r in relevant if r["expects"]} and
                fail <= {r["needs"] for r in relevant if r["excludes"]} and
                (win | fail | unknown) <= universe and not ((win | fail) & unknown or win & fail)
                and len(unknown) == pred["open"] and k["status"] == pred["goal"]
                and (k["status"] != "guaranteed_in_family" or win == universe)
                and (k["status"] != "impossible_in_family" or fail == universe)
                and (k["status"] != "possible_only" or win), "goal outside supported preimage")


def literal(alias, history, i, now, cmd):
    lag, key, value = alias
    require(lag >= 0 and (lag or key >= 0) and key <= 4096, "future port")
    j = i-lag
    if j < 0:
        return None
    if j == len(history):
        image, command, frames = now, cmd, []
    else:
        _, _, image, frames, command = history[j]
    if not key:
        a, x, y = command
        current = (a*65+x+1)*65+y+1
    else:
        if key < 0:
            phase, site = divmod(-key-1, 4096)
            if phase >= len(frames):
                return None
            image = frames[phase]
        else:
            site = key-1
        row, col = divmod(site, 64)
        current = image[row][col]
    return current == value


def evaluate(rule, history, i, now=None, cmd=None):
    truth = True
    for term in rule["terms"]:
        family = {literal(a, history, i, now, cmd) for a in term["aliases"]}
        require(len(family) == 1, "distinct variants merged")
        value = family.pop()
        if value is None and truth:
            truth = None
        elif value is not None and value is not term["required"]:
            truth = False
    if truth is not None and rule["necessary"]:
        return not truth
    return truth


def certificates(offer, observations, now):
    h = offer["issue"]["header"]
    if "target" not in h:
        return
    target = h["target"]
    effect = target["token"]
    row, col = divmod(target["site"]-1, 64)
    outcomes = []
    for _, _, prior, frames, _ in observations:
        old, new = prior[row][col], frames[-1][row][col]
        outcomes.append((0 if old == new else old*256+new) == effect)
    ids = [item[0] for item in observations]
    groups = [item[1] for item in observations]
    require(h["sources"] == groups and h["anchor"] and
            offer["conditions"]["history"] == sha([h["anchor"], groups]), "cross-prefix support")
    codes = [r for r in offer["definitions"] if r["mode"] != "revision"]
    require([r["seal"] for r in offer["domains"]] == h["certificate"], "changed domain")
    for r, proof in zip(codes, offer["domains"], strict=True):
        image = proof["image"]
        projection = proof["projection"]
        require(all(type(n) is int and 1 <= n <= len(image) for n in projection)
                and all(type(n) is int and 1 <= n <= 9 for n in image), "bad pointer")
        pairs = [image[n-1] for n in projection]
        require(sorted(set(pairs)) == image and proof["seal"] == sha([r["id"], ids, pairs]) and
                [(n-1) % 3 for n in pairs] == outcomes, "occurrence pairing changed")
        require(r["formula"]["necessary"] is (r["mode"] == "necessary"), "direction swapped")
        expected = [evaluate(r["formula"], observations, i) for i in range(len(ids))]
        require([(n-1)//3 for n in pairs] == [2 if x is None else int(x) for x in expected],
                "training predicate differs from public trace")
        side = "needs" if r["mode"] == "necessary" else "ensures"
        frozen = [z for z in offer["conditions"]["records"] if z[side] == r["id"]]
        require([z["command"] for z in frozen] == [c for c in h["menu"] if c[0] != 7], "incomplete offer")
        for z in frozen:
            v = evaluate(r["formula"], observations, len(ids), now, z["command"])
            require(z["condition"] == (2 if v is None else int(not v))
                    and z["binding"] == target["binding"], "changed live predicate")
        cells = [[i for i, v in enumerate(image, 1) if v == j] for j in range(1, 10)]
        def inclusion(i):
            return dict(included=not cells[i], rows=cells[i] or cells[4])
        arrows = dict(cells=cells, necessary=inclusion(1), sufficient=inclusion(3))
        require(cells[4] and proof["arrows"] == arrows and arrows[r["mode"]]["included"],
                "native projection or direction does not commute")
    frozen = {g["key"]: g["seal"] for g in offer["graphs"]}
    require(len(frozen) == len(offer["graphs"]), "duplicate dependency graph")
    return frozen

@lru_cache(maxsize=32)
def separate_tests(build):
    if len(build) != 40:
        return False
    from scripts.v22_capabilities import snapshot
    path = "julia/TddESCat/src/DirectionalConditions.jl"
    return b"independent_test=" in snapshot(build, [path]).get(path, b"")


def directional_tests(offer, paid, used, *, require_flag=False):
    """Compare each frozen direction on the issued command.

    The official panel has direct, explicit event and input roots. A general
    implication graph needs the ledger's recursive check instead. Old panels
    lack the optional field and retain their original forecast accounting.
    """
    records = offer.get("conditions", {}).get("records", [])
    rows = [r for r in records if r["command"] == paid["selected"]]
    facts = paid["facts"]
    outside = offer.get("conditions", {}).get("skipped", 0)
    require(len(facts) == 2*len(rows) and paid["unissued"] == len(records)-len(rows)
            and type(outside) is int and outside >= 0, "lost direction opportunity")
    counts = Counter()
    seen = set()
    group, event = paid["group"], paid["event"]
    verified = set()
    charged = set()
    for idx, row in enumerate(rows):
        value = row["condition"]
        require(type(value) is int and value in (0, 1, 2), "wrong frozen truth")
        for side, key, vote, fact in (
            ("necessary", "needs", "excludes", facts[2*idx]),
            ("sufficient", "ensures", "expects", facts[2*idx+1]),
        ):
            scope, paths = row[key], row["paths"][side]
            require((scope, row["binding"]) not in seen and fact["scope"] == scope
                    and fact["side"] == side and fact["paths"] == paths and fact["voted"] is row[vote]
                    and fact["binding"] == row["binding"] and fact["effect"] == row["effect"]
                    and fact["condition"] == ("proven", "disproven", "unknown_truth")[value],
                    "detached issued implication")
            seen.add((scope, row["binding"]))
            require(all(path and all(type(t) is str and not t.startswith("implication/") for t in path)
                        for path in paths), "nonterminal panel proof")
            eligible = fact["eligible"]
            fresh = eligible and (scope, group) not in used and (scope, group) not in charged
            if eligible:
                charged.add((scope, group))
            independent = fresh and any(not {group, event}.intersection(path) for path in paths)
            require(fact["independent"] is (independent and fact["voted"]), "wrong forecast independence")
            if require_flag or "independent_test" in fact:
                require(fact.get("independent_test") is independent, "wrong test independence")
            prefix = side+"/"
            outcome = fact["outcome"]
            counts[prefix+"issued"] += 1
            counts[prefix+outcome] += 1
            if not eligible:
                continue
            counts[prefix+"triggered"] += 1
            if not fresh:
                counts[prefix+"duplicate"] += 1
            elif not paths:
                counts[prefix+"no_active_proof"] += 1
            elif not independent:
                counts[prefix+"source_overlap"] += 1
            else:
                counts[prefix+"independent_"+outcome] += 1
                counts[prefix+("voted_" if fact["voted"] else "unvoted_")+outcome] += 1
                if paid["fresh"]:
                    verified.add(side)
    for side in ("necessary", "sufficient"):
        counts[side+"/outside"] += outside
        counts[side+"/unissued"] += paid["unissued"]
        counts[side+"/fresh_occurrences"] += int(side in verified)
    used.update(charged)
    return dict(counts)


def trace(path, identity, arm, slot):
    schedule = Schedule(identity["settings"]["study"], slot)
    opts = dict(identity["settings"]["direction"], numerical=bool(arm&1),
                goal=bool(arm&2), structural=bool(arm&4))
    number = when = 0
    prior = visible = before = None
    seen = set()
    with gzip.open(path, "rb") as stream:
        def read(kind):
            nonlocal when
            line = stream.readline()
            require(bool(line), f"missing {kind} at {number}")
            r = json.loads(line)
            require(r["kind"] == kind and r["number"] == number and r["time_ns"] >= when
                    and line == canonical(r)+b"\n", "wrong sequence")
            when = r["time_ns"]
            return r["value"]

        while number < identity["steps"] and not (prior and prior.current[0] == "WIN"):
            if not prior or prior.current[0] == "GAME_OVER":
                require(read("reset") == {}, "lost reset")
                visible = read("anchor")
                prior = validate_reply(visible, Issue(number, RESET, {}), prior)
                before = sha([before, RESET, visible["frame"], prior.menu])
                new = True
            if new:
                anchor, history, trials, calibration = before, [], {}, []
                tests = set()
                revisions = Origins()
                weights, updated = {}, set()
                new = False
            commands, base = schedule.offer(prior)
            number += 1
            dispatch = read("dispatch")
            offer = dispatch["offer"]
            cmd = grid_to_screen(offer["command"], prior)
            header = offer["issue"]["header"]
            order = offer["issue"]["order"]
            require(dispatch["commands"] == list(map(list, commands)) and
                    dispatch["base"] == order["without"] == list(base) and cmd in commands and
                    header["menu"] == sorted(dispatch["commands"]) and
                    header["anchor"] == anchor and header["build"] == identity["commit"] and
                    header["protection"]["remaining"] == identity["steps"]+1-number and
                    header["inputs"] == [anchor]+[z[0] for z in history], "crossed or postdated dispatch")
            initial = visible["frame"][-1]
            graphs = certificates(offer, history, initial)
            reply = read("receipt")
            answer = validate_reply(reply, Issue(number, cmd, {}), prior)
            event_id = sha([before, cmd, reply["frame"], answer.menu])
            boundary = effects(prior, answer, cmd)
            result = read("settlement")
            event = dict(event_id=event_id, before_ref=before, action=dict(id=cmd[0], **reply["action_input"]["data"]))
            payment = result["payment"]
            paid = payment["result"]
            require(result["event"] == event and result["boundary"] == boundary
                    and paid["fresh"] is (paid["group"] not in seen), "wrong payment")
            verify_one(opts, visible, reply, offer, paid, event)
            seen.add(paid["group"])
            for z in paid["traces"]:
                require(graphs.get(z["scope"]) == z["graph"], "unfrozen graph")
                if z["trial"]:
                    trials[z["trial"]] = (event_id, paid["group"])
            for z in paid["retry"]:
                require(z["trial"] in trials and trials[z["trial"]][0] != event_id
                        and (not z["independent"] or paid["fresh"]), "unbacked retry")
            audit_goals(offer)
            forecast = audit_score(offer, paid, history, weights, updated, len(calibration))
            row = describe(number, event, visible, reply, header, paid, prior.menu, calibration, trials)
            require(0 <= offer["native_ns"] <= dispatch["prepare_ns"] and
                    0 <= payment["native_ns"] <= result["pay_ns"], "invalid native latency")
            row["revision_receipt"] = revisions.inspect(offer, paid, history, initial)
            row["directions"] = directional_tests(offer, paid, tests, require_flag=separate_tests(identity["commit"]))
            row.update(native_issue_ns=offer["native_ns"], native_pay_ns=payment["native_ns"],
                       forecast=forecast, prepare_ns=dispatch["prepare_ns"], pay_ns=result["pay_ns"],
                       level=answer.current[1], boundary=boundary, remaining=payment["remaining"])
            if paid["score"]["status"] == "updated":
                calibration.append(event_id)
            require(payment["version"] == len(calibration), "wrong training prefix")
            yield row
            if paid["comparable"]:
                history.append((event_id, paid["group"], initial, reply["frame"], cmd))
            else:
                new = True
            before, visible, prior = event_id, reply, answer
        require(not stream.read(1), "unexpected event beyond budget")


def describe(number, event, prior, after, h, p, menu, calibration, trials):
    t = h.get("target")
    proposed = h["status"] == "proposed"
    decision = ("changed" if p["served"] and p["changed"] else "selected" if p["served"] else
                "not_selected" if p["ranked"] else "refused" if proposed else h["status"])
    outcome = ("uncovered" if not t else "incomparable" if p["measured"] is None else
               "abstained" if p["prediction"] is None else
               "correct" if p["prediction"] == p["measured"] else "wrong")
    row = dict(step=number, command=p["selected"], menu=menu, event=event["event_id"], before=event["before_ref"],
               start=sha([event["before_ref"], prior]), received=sha([p["selected"], after]), group=p["group"],
               target=t, outcome=outcome, prediction=p["prediction"], measured=p["measured"], fresh=p["fresh"],
               proposed=proposed, decision=decision, served=p["served"], changed=p["changed"], without=p["without"],
               status=h["status"], score=p["score"]["status"], updated=p["score"]["status"] == "updated",
               denied=len(p["denied"]), revisions=len(p["traces"]), retried=len(p["retry"]),
               calibrated=bool(calibration and t), update_source=calibration[-1] if calibration and t else None,
               goal_calls=t is not None and h["options"]["goal"], invoked=len(h.get("certificate", [])),
               triggers=len(p["facts"]), voted=sum(z["voted"] for z in p["facts"]),
               paid_support=sum(z["outcome"] == "supported" and z["independent"] for z in p["facts"]),
               inactive_necessary=sum(z["outcome"] == "refuted" and z["side"] == "necessary"
                                      and not z["voted"] for z in p["facts"]),
               ambiguous=sum(z["disputed"] for z in h.get("predictions", [])),
               trials=[z["trial"] for z in p["traces"] if z["trial"]],
               losses=[z["reason"] for z in p["traces"]],
               use=[dict(**z, cause=trials[z["trial"]][0]) for z in p["retry"] if z["independent"]],
               refusal=h.get("unresolved"), incomplete=not h.get("complete", True),
               budget=h.get("checked", 0), signatures=h.get("signatures", 0), variants=h.get("variants", 0))
    if t:
        chosen, = [r for r in h["predictions"] if r["cmd"] == p["selected"]]
        row.update(goal=chosen["goal"], recommendation=h["recommendation"],
                   numerical_switched=proposed and h["order"][0] != h["raw"][0],
                   goal_switched=proposed and h["order"][0] != h["no_goal"][0],
                   numerical_order=proposed and h["order"] != h["raw"],
                   goal_order=proposed and h["order"] != h["no_goal"])
    return row


def measures(rows):
    n = Counter()
    for r in rows:
        for k in ("served", "proposed", "changed", "updated", "revisions", "retried", "denied", "voted",
                  "goal_calls", "goal_order", "goal_switched", "numerical_order", "numerical_switched",
                  "calibrated", "invoked", "paid_support", "inactive_necessary", "triggers", "incomplete",
                  "signatures", "variants", "native_issue_ns", "native_pay_ns", "prepare_ns", "pay_ns", "fresh"):
            n[k] += r.get(k, 0)
        n.update(r.get("directions", {}))
        if proof := r.get("revision_receipt"):
            n["projection_graphs"] += proof["graphs"]
            n["projection_available"] += proof["available"]
            n["projection_votes"] += len(proof["voters"])
            if proof["voters"]:
                n["projection_voted_events"] += 1
                a, b = proof["pair"]
                n[f"projection/{a}_to_{b}"] += 1
                if r["fresh"]:
                    n[f"new_projection/{a}_to_{b}"] += 1
        n["trial"] += len(r["trials"])
        n["independent_retry"] += len(r["use"])
        n["retry_matched"] += sum(x["hit"] is True for x in r["use"])
        n["steps"] += 1
        n[r["outcome"]] += 1
        n["fresh_"+r["outcome"]] += r["fresh"]
        n["offer_"+r["decision"]] += 1
        n["measurable"] += r["measured"] is not None
        if r["measured"] is not None:
            n["positive"] += r["measured"]
            n["positive_correct"] += r["measured"] and r["prediction"] is True
            effect = "present" if r["measured"] else "absent"
            vote = {True: "yes", False: "no", None: "abstained"}[r["prediction"]]
            n[f"outcomes/{effect}_{vote}"] += 1
            if r["use"]:
                # All uses on this receipt share the same realized outcome.
                n["outcomes/retried_events"] += 1
                hits = {z["hit"] for z in r["use"]}
                result = "hit" if hits == {True} else "miss" if hits == {False} else "mixed"
                n[f"outcomes/retried_{result}"] += 1
        if r["target"]:
            n["goal_"+r["goal"]] += 1
    return n


def per_command(rows):
    result = {}
    for code in range(1, 8):
        available = sum(code in r["menu"] for r in rows)
        paid = [r for r in rows if r["command"][0] == code]
        n = measures(paid)
        result[code] = dict(unavailable=len(rows)-available, offered_not_sent=available-len(paid),
            sent=len(paid), measurable=n["measurable"], forecast=sum(r["prediction"] is not None for r in paid),
            matched=n["correct"], wrong=n["wrong"], abstained=n["abstained"],
            uncovered=n["uncovered"], incomparable=n["incomparable"],
            outcomes={k:v for k,v in n.items() if k.startswith("outcomes/")},
            directions={k:v for k,v in n.items() if k.startswith(("necessary/", "sufficient/"))})
    return result


def contrast(on, off):
    counts, first = Counter(), {}
    def mark(k, i):
        counts[k] += 1
        first.setdefault(k, i)
    for i, (a, b) in enumerate(zip(on, off), 1):
        if a["start"] != b["start"]:
            mark("different_input", i)
            break
        counts["same_start"] += 1
        same = a["target"] and a["target"] == b["target"]
        if same and a["recommendation"] != b["recommendation"]:
            mark("new_recommendation", i)
        if a["command"] != b["command"]:
            mark("new_dispatch", i)
            break
        if a["received"] != b["received"]:
            mark("different_receipt", i)
            break
        counts["same_reply"] += 1
        if not same or a["measured"] is None or b["measured"] is None:
            continue
        require(a["measured"] == b["measured"] and a["group"] == b["group"], "different endpoints")
        if not a["fresh"] or not b["fresh"]:
            counts["duplicate"] += 1
            continue
        y = int(a["measured"])
        gap = (b["forecast"]-y)**2 - (a["forecast"]-y)**2
        counts["brier_gain"] += gap
        if abs(gap) > 1e-12:
            mark("improved_probability" if gap > 0 else "worse_probability", i)
        counts["pairs"] += 1
        mark(b["outcome"]+"_to_"+a["outcome"], i)
        counts["net_correct"] += int(a["outcome"]=="correct")-int(b["outcome"]=="correct")
        counts["net_wrong"] += int(a["outcome"]=="wrong")-int(b["outcome"]=="wrong")
        counts["net_answers"] += int(b["outcome"]=="abstained")-int(a["outcome"]=="abstained")
    counts["rest_on"] = len(on) - counts["same_reply"]
    counts["rest_off"] = len(off) - counts["same_reply"]
    return dict(counts=counts, first=first)


def group_contrast(sessions, on, off):
    games = {g: contrast(val, sessions[g,off]) for (g,k), val in sessions.items()
             if k == on and (g,off) in sessions}
    counts = Counter()
    for z in games.values():
        counts.update(z["counts"])
    import random
    rng = random.Random(131)
    def sensitivity(key):
        values = [z["counts"][key] for z in games.values()]
        if not values:
            return None
        draws = sorted(sum(rng.choices(values, k=len(values))) for _ in range(2000))
        return dict(total=sum(values), except_best=sum(values)-max(values),
                    best_game=list(games)[values.index(max(values))],
                    grouped_interval=[draws[49],draws[1949]], contributing=sum(v != 0 for v in values))
    return dict(on=on, off=off, counts=counts, games=games, paired_games=len(games),
                sensitivity={k:sensitivity(k) for k in ("net_correct", "net_wrong", "net_answers", "brier_gain")})


def examples(sessions, arm):
    result = {}
    for (game, k), rows in sessions.items():
        if k != arm:
            continue
        for r in rows:
            def put(key):
                result.setdefault(key, dict(game=game, arm=k, step=r["step"], event=r["event"]))
            if r["fresh"] and r["measured"] is not None:
                if r["calibrated"] and r["numerical_switched"] and r["changed"]:
                    put("calibrated_selection")
                if r["goal_switched"] and r["changed"]:
                    put("goal_selection")
            if r["changed"] and r["measured"] is not None:
                put("changed_and_paid")
            if r["denied"]:
                put("refuted")
            if r["inactive_necessary"]:
                put("unvoted_refutation")
            if r["use"]:
                put("repaired_and_reused")
            if r["outcome"] == "wrong":
                put("first_error")
            if r["incomplete"]:
                put("budget_incomplete")
            if r["refusal"] or (r["retried"] and not r["use"]):
                put("unresolved")
    return result


def flags(arm):
    return dict(numerical=bool(arm&1), goal=bool(arm&2), structural=bool(arm&4))


def identity_for(path):
    import subprocess
    import tomllib
    from hashlib import sha256
    from tests.bench.v22_directed_live import ROOT, git
    registration = json.loads((path/"registration.json").read_bytes())
    spec, seal = registration["declaration"], registration["seal"]
    revision = spec["commit"]
    require(seal == sha(spec) and len(revision) == 40 and all(c in "0123456789abcdef" for c in revision)
            and git("rev-parse", revision+"^{tree}") == spec["tree"], "wrong registration or build")
    def blob(name):
        return subprocess.check_output(["git", "show", revision+":"+name], cwd=ROOT)
    def table(name):
        return tomllib.loads(blob(name).decode())
    for field, name in (("config", "config/v22_reverse.toml"), ("driver","tests/bench/v22_reverse_public.jl"),
                        ("runner","tests/bench/v22_directed_live.py")):
        require(sha256(blob(name)).hexdigest() == spec[field], "wrong code pin")
    config = table("config/v22_reverse.toml")
    public = table("config/"+config["study"]["public"])
    require(config == spec["settings"] and public["versions"] == spec["versions"]
            and table("config/"+public["suite"])["game_ids"] == spec["slots"]
            and public["stages"][spec["stage"]] == spec["steps"] and spec["interval"] == 5
            and not spec["control"], "changed registration parameters")
    return spec, seal


def review(path, output, partial=False):
    spec, seal = identity_for(path)
    arms, games = spec["settings"]["study"]["arms"], spec["slots"]
    logs = [json.loads(line) for line in (path/"progress.jsonl").read_bytes().splitlines()]
    order = [(k, g) for k in arms for g in games]
    require(order[:len(logs)] == [(entry["arm"], entry["game"]) for entry in logs], "unregistered sequence")
    complete = (path/"completed.json").exists()
    if complete:
        manifest = json.loads((path/"completed.json").read_bytes())
        require(len(order) == len(logs) and manifest == dict(seal=seal, count=len(logs),
                steps=sum(x["counts"]["steps"] for x in logs), receipts=sha(logs), complete=True)
                and {x.name for x in (path/"public").iterdir()} == {f"{g}-{a}.jsonl.gz" for a,g in order},
                "missing or uncommitted public sessions")
    else:
        require(partial, "batch is not sealed")
    output.mkdir(parents=True, exist_ok=False)
    sessions = {}
    with gzip.open(output/"stages.jsonl.gz", "xb") as details:
        for row in logs:
            k, game = row["arm"], row["game"]
            raw = path/"public"/f"{game}-{k}.jsonl.gz"
            require(digest(raw) == row["raw"], "changed delivery")
            sampled = list(trace(raw, spec, k, games.index(game)))
            sessions[game,k] = sampled
            counts = measures(sampled)
            summary = {key:counts[key] for key in ("steps", "measurable", "changed", "denied",
                                                     "updated", "revisions", "retried")}
            require(dict(summary, issued=counts["served"]) == row["counts"]
                    and sampled[-1]["level"] == row["progress"], "detached episode totals")
            for step in range(0,len(sampled),spec["interval"]):
                rows = sampled[step:step+spec["interval"]]
                details.write(canonical(dict(game=game, arm=k, through=rows[-1]["step"], rows=rows,
                                             actions=per_command(rows), counts=measures(rows)))+b"\n")
    metrics = {}
    for arm in arms:
        records = [x for (_,k), session in sessions.items() if k == arm for x in session]
        metrics[arm] = dict(options=flags(arm), actions=per_command(records), counts=measures(records),
                            examples=examples(sessions, arm), games=sum(k==arm for g,k in sessions))
    compares = {f"{a}-{b}":group_contrast(sessions,a,b) for a,b in order_pairs(arms)}
    results = dict(seal=seal, build=spec["commit"], complete=complete, sessions=len(logs),
                   prefixes=digest(output/"stages.jsonl.gz"), stages=metrics, comparisons=compares,
                   endpoint="one frozen occurrence of a site and edit", control=False, whole_frame=False)
    (output/"report.json").write_bytes(canonical(results))
    return results


def order_pairs(arms):
    return [(7,0)]+[(k,k-mask) for k in arms for mask in (1,2,4) if k&mask]


def main():
    cmd = argparse.ArgumentParser()
    cmd.add_argument("path", type=Path)
    cmd.add_argument("output", type=Path)
    cmd.add_argument("--partial", action="store_true")
    args = cmd.parse_args()
    results = review(args.path, args.output, args.partial)
    print(results["seal"], "complete", results["complete"], "sessions", results["sessions"])
    for n, study in results["stages"].items():
        print(n, dict(study["counts"]))


if __name__ == "__main__":
    main()
