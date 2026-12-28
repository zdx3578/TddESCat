"""Recheck signed role transfers, paired predictions and fixed-command supplier removals.

The ordinary transport library and the freshly sealed two-arm experiment have
different eligibility rules. Nothing here is sent back to either learner.
"""
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import zip_longest
import json
from pathlib import Path

import numpy as np

from scripts.v14_public_prefix import continuous_history, public_blob, read_public_file
from scripts.v21_rebound_actions import bind, candidates, learned_roles, ports
from scripts.v21_transport_audit import (
    LIBRARY, agreement, check_settlement, contract, expand, original_domain, projection,
)
from scripts.v22_commitment import comparison_ticket
from scripts.v22_health import History, edits, identity, rate, require
from scripts.v22_operational import action
from tests.bench.v22_transfer_audit import Evidence, attribution, family
from tests.bench.v22_transfer_evidence import load


TASK_RATES = {
    "34": {
        "transfer_rebinding": ("rebound", "questions"),
        "transfer_adoption": ("used", "rebound"),
        "transfer_members_and_holds": ("exact", "compared"),
        "transfer_recheck": ("withdrawn", "vetoes"),
    },
    "62": {
        "transfer_pair_coverage": ("comparable", "aligned"),
        "transfer_sealed_only": ("sealed_only", "comparable"),
        "transfer_cold_only": ("cold_only", "comparable"),
        "transfer_adopted_gain": ("beneficial", "used_comparable"),
    },
    "63": {
        "transfer_attribution": ("evaluated", "issued"),
        "transfer_knowledge_only": ("knowledge_unique", "evaluated"),
        "transfer_method_only": ("method_unique", "evaluated"),
        "transfer_joint": ("joint", "evaluated"),
        "transfer_shared": ("redundant", "evaluated"),
        "transfer_method_reuse": ("reuse_gain", "reuses"),
    },
}


def rates(task, counts):
    result = {}
    for name, (a, b) in TASK_RATES[task].items():
        n, d = counts.get(a, 0), counts.get(b, 0)
        require(type(n) is type(d) is int and 0 <= n <= d, "transfer denominator " + name)
        result[name] = rate(n, d)
    return result


def stamp(step):
    return dict(step=step["step"], event=step["event"])


def first_miss(changes, holds, after):
    for kind, sites in (("member", changes), ("hold", holds)):
        for x, y, *_, want in sorted(sites):
            actual = int(after[y, x])
            if actual != want:
                return dict(kind=kind, site=[x, y], expected=want, actual=actual)
    return None


def obligations(ticket, frame):
    """Each protected endpoint is charged once even if multiple suppliers share it."""
    from scripts.v22_receipts import held_targets
    holds = {tuple(r) for r in held_targets(ticket, frame)}
    for claim in (ticket.get("operational") or {}).get("claims", ()):
        holds.update((x, y, a) for x, y, a, b in claim["targets"] if a == b)
    require(all(0 <= x < frame.shape[1] and 0 <= y < frame.shape[0] and frame[y, x] == value
                for x, y, value in holds), "34 foreign hold")
    return sorted(holds)


def role_row(step, slot, role, key, version, witness, status, reason, changes, holds, after, blockers=()):
    x, y = role[2][0]
    relative = [[a-x, b-y] for a, b in role[2]]
    problem = identity([step["action"], role[0], role[1], relative, key])
    used = reason == "bound"
    require(not used or status == "rebound" and changes, "34 unpaid or unbound transfer")
    error = first_miss(changes, holds, after) if used and after is not None else None
    return dict(**stamp(step), slot=slot, problem=problem, version=version, witness=witness,
                mapping=list(key), members=len(relative), origin=[x, y], status=status, reason=reason,
                blockers=list(blockers), writes=len(changes) if used else 0,
                holds=len(holds) if used else 0, error=error,
                hit=error is None if used and after is not None else None)


class CatalogRoles:
    """The built-in V1 catalog is a real excluded-family prior. Rebuild only eligible role pairs."""
    def __init__(self, game, library):
        self.game = game
        self.library, self.policy = projection(game)
        require(library == contract() and sha256(LIBRARY.read_bytes()).hexdigest() == self.library,
                "34 stale transport library")
        self.table = {tuple(o["ports"]): o for o in self.policy["operators"]}
        excluded = family(game)
        require(excluded not in self.policy["guard"]["suppliers"] and
                all(excluded not in o["suppliers"] for o in self.table.values()), "34 same-family supplier")
        self.experienced = set()
        self.previous = None

    def observe(self, step, before, after):
        self.previous = None
        if after is not None:
            cmd = tuple(step["action"])
            self.experienced.add(cmd)
            roles = learned_roles(before.tobytes(), after.tobytes(), before.shape[1], step["event"], cmd)
            self.previous = step, roles

    def review(self, step, ticket, before, menu, after):
        from scripts.v22_receipts import endpoint
        cmd, menu = tuple(step["action"]), ports(menu)
        proof = ticket["transport"]
        if self.previous is None or cmd in self.experienced or ticket["forecast"]["expects_empty"] or cmd[0] not in menu:
            require(proof is None, "34 transfer without an eligible local prefix")
            return []
        source, roles = self.previous
        require(source["event"] == step["before"], "34 disconnected role witness")
        old = source["action"][0]
        if not roles or old not in menu:
            require(proof is None, "34 missing target witness")
            return []
        width, screen = before.shape[1], before.tobytes()
        original = original_domain(ticket, endpoint(ticket["forecast"]))
        base = {y*width+x: v for x, y, _, v in original}
        key = (menu.index(old), menu.index(cmd[0]))
        operator = self.table.get(key)
        accepted = candidates(roles, menu, cmd, screen, width, base,
                              {key: operator["power"]} if operator else {})
        proposals = sorted(((p, expand(p, width, screen)) for p in accepted), key=lambda v: v[1]["members"][0])
        items = [item for _, item in proposals]
        extra = sorted({tuple(e) for item in items for e in item["changes"]}-original)
        unseen = False
        if extra and ticket.get("registration"):
            from scripts.v21_viewport_audit import checked_domain
            mask = checked_domain(before, ticket)["unknown"]
            unseen = any(mask[y, x] for x, y, _, _ in extra)
        if extra and not unseen:
            expected = dict(version=1, library=self.library, policy=self.policy["digest"],
                            guard=self.policy["guard"]["proof"], source=source["event"], start=source["before"],
                            previous=source["action"], program=operator["proof"], ports=key, power=operator["power"],
                            items=items, extra=extra)
            require(identity(proof) == identity(expected) and {source["before"], source["event"]} <= set(ticket["reads"]),
                    "34 changed or omitted catalog payment at "+step["event"])
            agreement(ticket, items)
        else:
            require(proof is None, "34 unlicensed catalog payment")
        selected = {p.role: (i, r) for i, (p, r) in enumerate(proposals, 1)}
        holds = obligations(ticket, before) if selected else []
        rows = []
        for i, r in enumerate(roles, 1):
            status, reason, changes = "no_correspondence", "unbound", []
            if r in selected:
                _, item = selected[r]
                status, reason = "rebound", "unseen" if unseen else "bound"
                changes = item["changes"]
            elif operator:
                attempt = bind(r, menu, cmd, screen, width, operator["power"])
                if attempt is None:
                    status = "target_rejected"
                else:
                    status = "rebound"
                    reason = ("conflicting" if any(base.get(k, v) != v for k, v in attempt.edits) else
                              "already_supplied" if all(k in base for k, _ in attempt.edits) else "overlap")
            role = r.value, r.substrate, sorted((k % width, k//width) for k in r.members)
            row = role_row(step, i, role, key, operator["proof"] if operator else self.library,
                           source["event"], status, reason, changes, holds, after)
            if reason == "bound":
                row["payment_slot"] = selected[r][0]
            rows.append(row)
        return rows


CODES = {1: "rebound", 2: "no_correspondence", 3: "source_conflict", 4: "source_rejected",
         5: "ambiguous", 7: "direction_mismatch", 8: "no_landing", 9: "local_veto"}


def sealed_roles(history, packet, step, ticket, audit, before, after):
    """Recompute target questions before consulting the selected slots. Level-only continuations stay local."""
    proof = ticket["transport"]
    cmd = tuple(step["action"])
    require(proof["arm"] == "sealed" and tuple(proof["command"]) == cmd and
            proof["before"] == step["before"] and len(proof["trials"]) == audit["counts"]["trials"]
            and proof["reasons"] == audit["reasons"], "34 wrong target query")
    trials = {s: t for s, t in enumerate(proof["trials"], 1) if not t.get("kind")}
    items = {r["slot"]: r for r in proof["items"]}
    paid = {r["slot"]: r for r in audit["groups"]}
    require(len(items) == len(proof["items"]) and len(paid) == len(audit["groups"])
            and set(paid) == (set(items) if after is not None else set())
            and all("game" not in row["providers"] or i in trials for i, row in items.items()),
            "34 duplicate or foreign payment")
    holds = obligations(ticket, before) if items else []
    rows = []
    for (i, trial), q in zip(trials.items(), history.questions(before, cmd), strict=True):
        r = q.role
        game = attribution(q, history.atoms, packet["table"])
        require(identity(game) == identity(trial["game"]) and trial["witness"] == q.peer.event
                and trial["origin"] == q.peer.before and trial["start"] == r.before
                and trial["u"] == r.u and trial["v"] == r.v
                and identity(trial["members"]) == identity(r.members), "34 foreign or stale target binding")
        selected = items.get(i)
        admitted = game["status"] == 1
        used = selected is not None and "game" in selected["providers"]
        reason = proof["reasons"][i-1]
        require(used == (admitted and reason == "bound") and
                (not used or identity(selected["changes"]) == identity(game["changes"])), "34 wrong supplier")
        if not admitted:
            reason = "unbound"
        if after is not None and used:
            require("game" in paid[i]["providers"] and paid[i]["group_hit"] is
                    (first_miss(game["changes"], (), after) is None), "34 member settlement mismatch")
        row = role_row(step, i, (r.u, r.v, r.members), q.key, proof["library"], q.peer.event,
                       CODES[game["status"]], reason, game["changes"], holds, after, game["blockers"])
        rows.append(row)
    counts = audit["counts"]
    require(sum(r["reason"] == "bound" for r in rows) == sum("game" in item["providers"] for item in items.values())
            and sum("game" in item["providers"] for item in paid.values()) == counts.get("game_used", 0)
            and sum(r["status"] in ("rebound", "local_veto", "source_conflict", "source_rejected", "ambiguous")
                    for r in rows) == counts.get("game_queries", 0), "34 unmatched group population")
    return rows


def classify_removal(full, no_prior, no_method, neither):
    """For one fixed endpoint compare all four outputs, including redundant support."""
    if full == no_prior == no_method == neither:
        return "unchanged"
    if full == no_prior == no_method:
        return "redundant"
    if full == no_method and no_prior == neither:
        return "knowledge_unique"
    if full == no_prior and no_method == neither:
        return "method_unique"
    if full != no_prior and full != no_method and full != neither:
        return "joint"
    return "unresolved"


def canonical(program):
    """Known equivalent axis sets share a definition. Keep training provenance independently."""
    axes = program["alternatives"] if program.get("axis_agreement") == 1 else [program["axes"]]
    reader = program.get("reader") or {}
    codes = [p["code"] for p in reader.get("policies", ())]
    return identity([program["pattern"], sorted(axes), sorted(codes, key=identity)])


class Definitions:
    def __init__(self):
        self.seen = {}
        self.births = {}
        self.phase_births = {}

    def phase_readers(self, step, decision, check):
        """Bind paid phase programs without promoting their different output space to endpoint credit."""
        if not step["valid"]:
            self.phase_births.clear()
            return
        trial = check.get("effect_invention") or {}
        generation = trial.get("generation") or {}
        rows, adopted = [], []
        for use in (decision.get("scoped_uses") or {}).get("applications", ()):
            if use["reader"] != "phase":
                continue
            slot, definition = use["slot"], use["definition"]
            require(0 < slot <= len(generation["decisions"]), "63 lost phase application")
            verdict = generation["decisions"][slot-1]
            require(verdict["definition"] == definition == trial["parts"][slot-1]["definition"],
                    "63 changed phase definition")
            rows.append([use["id"], definition, slot, verdict["status"]])
            if verdict["status"] == "used":
                adopted.append(dict(definition=definition, generated=self.phase_births.get(definition)))
        if rows:
            require(len(rows) == len({a[0] for a in rows}) == len({a[2] for a in rows}), "63 duplicate phase use")
            step["phase"] = dict(uses=len(rows), signature=identity(sorted(rows)), adopted=adopted)
        for image in generation.get("accepted", ()):
            self.phase_births.setdefault(image["definition"], step["step"])

    def payment(self, step, decision, ticket, check, before, after):
        from scripts.v22_receipts import endpoint
        self.phase_readers(step, decision, check)
        report = decision.get("operational_domain") or {}
        programs = report.get("programs", ())
        roots_available = set(report.get("events", ()))
        require(roots_available <= self.seen.keys(), "63 future or foreign source")
        for p in programs:
            version = p["version"]
            if version not in self.births:
                roots = {ev for ev, _ in p["atoms"]}
                require(roots and roots <= roots_available, "63 undisclosed training source")
                self.births[version] = dict(definition=canonical(p), version=version,
                                            available=max(self.seen[e] for e in roots), generated=step["step"],
                                            sources=identity(sorted(roots)))
        if step["valid"]:
            self.seen[step["event"]] = step["step"]
        if not ticket:
            return None
        claims = [c for c in (ticket.get("operational") or {}).get("claims", ()) if c["kind"] == "operational"]
        proof = ticket["transport"] or {}
        suppliers = sorted({provider for t in proof.get("items", ()) for provider in t.get("providers", ["game"])})
        if not (claims or suppliers):
            return None
        payments = (check.get("adjacent_effect") or {}).get("operational", ())
        receipts = {c["supplier"]: c for c in payments}
        require(len(receipts) == len(payments) == len(claims)
                and receipts.keys() == {c["supplier"] for c in claims}, "63 missing reader")
        uses = []
        for c in claims:
            offer = report["offers"][c["slot"]-1]
            program = programs[offer["program"]-1]
            paid = receipts[c["supplier"]]
            actual = [int(after[y, x]) for x, y, _, _ in c["targets"]] if after is not None else None
            require(offer["admitted"] is True and c["subject"][0] == program["version"]
                    and offer["supplier"] == c["supplier"] and offer["question"] == c["question"]
                    and paid["observed"] == actual and offer["command"] == c["command"]
                    and c["target"] == paid["target"] == identity(c["targets"])
                    and paid["event"] == step["event"] and paid["command"] == c["command"] == step["action"],
                    "63 changed adoption or binding")
            uses.append(dict(**self.births[program["version"]], supplier=c["supplier"], target=c["target"],
                             question=c["question"]))
        alternative = comparison_ticket(ticket)
        actual = endpoint(ticket["forecast"])
        base = original_domain(ticket, actual)
        # Both compositions were frozen at the same issuance. Transport is strictly
        # additive after registration. Undo only its *extra* sites, never shared writes.
        ref = alternative or ticket
        prior_only = endpoint(ref["forecast"])
        neither = original_domain(ref, prior_only)
        require(ref["forecast"]["command"] == ticket["forecast"]["command"] == step["action"]
                and (not alternative or uses) and all((not part.get("transport")
                or not part["transport"].get("prior") or part["transport"]["prior"] == identity(sorted(domain)))
                for part, domain in ((ticket, base), (ref, neither))), "63 changed fixed input")
        groups = [actual, base, prior_only, neither]
        truth = edits(before, after) if after is not None else None
        # An unrelated endpoint error common to all four versions is not a
        # counterexample to the removed supplier. Identify only changed sites.
        error = None
        if truth is not None:
            wrong = (actual-neither)-truth
            omitted = (neither-actual) & truth
            if wrong or omitted:
                x, y, _, v = min(wrong or omitted)
                error = dict(kind="wrong_addition" if wrong else "lost_correct",
                             site=[x, y], expected=v if wrong else int(before[y, x]), actual=int(after[y, x]))
        return dict(**stamp(step), prior=proof.get("program") if suppliers else None,
                    alternate_prior=(ref.get("transport") or {}).get("program") if alternative else None,
                    providers=suppliers, methods=uses, reference=alternative is not None,
                    outputs=[identity(sorted(g)) for g in groups],
                    matches=[g == truth for g in groups] if truth is not None else None,
                    error=error, delta=len(actual ^ neither))


def paired_event(step, cold, sealed, truth, used, roles, explicit):
    """No transfer effect can be earned merely by a coincident outcome in the two runs."""
    row = dict(**stamp(step), cold=cold["event"], cold_decision=cold["decision"],
               prefix=sealed["prefix"], used=used, roles=roles)
    if not sealed["valid"] or "predicted" not in cold or "predicted" not in sealed:
        return dict(row, reason="boundary" if not sealed["valid"] else "missing_prediction")
    require(truth is not None, "62 missing shared outcome")
    versions = {}
    for arm, record in (("cold", cold), ("sealed", sealed)):
        predicted = set(map(tuple, record["predicted"]))
        require(len(predicted) == len(record["predicted"]) == len({p[:2] for p in predicted})
                and record["changed"] == len(truth) and set(map(tuple, record["correct"])) == predicted & truth,
                "62 changed endpoint or shared response")
        versions[arm] = dict(hit=predicted == truth, forecast=identity(sorted(predicted)),
                             missing=list(min(truth-predicted)) if truth-predicted else None,
                             extra=list(min(predicted-truth)) if predicted-truth else None)
    if not truth and any(not record["predicted"] and not explicit[arm]
                         for arm, record in (("cold", cold), ("sealed", sealed))):
        return dict(row, reason="silent_empty")
    return dict(row, reason="compared", predictions=versions)


def accumulate(task, row, step):
    """Return per-observation increments and the comparable failure signal for that task."""
    counts = Counter()
    if task == "34":
        status, reason, hit = row["status"], row["reason"], row["hit"]
        used = reason == "bound"
        require(status in CODES.values() or status == "target_rejected", "34 unexpected binding")
        require(type(row["slot"]) is int and row["slot"] >= 1 and row["members"] > 0
                and bool(row["writes"]) == used and (not used or status == "rebound")
                and bool(row["blockers"]) == (status == "local_veto")
                and (type(hit) is bool) == (used and step["valid"])
                and (row["error"] is not None) == (hit is False), "34 inconsistent receipt")
        counts.update(questions=1, rebound=int(status == "rebound"), used=int(used),
                      compared=int(hit is not None), exact=int(hit is True), failed=int(hit is False),
                      unknown=int(used and hit is None), vetoes=int(bool(row["blockers"])),
                      withdrawn=int(status == "local_veto" and not used))
        if status != "rebound":
            counts[status] += 1
        elif not used:
            counts["not_used_"+reason] += 1
        return counts, hit
    if task == "62":
        counts.update(aligned=1, used=int(row["used"]))
        require(type(row["used"]) is bool and (not row["roles"] or row["used"]), "62 unissued transfer")
        if row["reason"] != "compared":
            require(row["reason"] in ("boundary", "missing_prediction", "silent_empty")
                    and "predictions" not in row, "62 unexplained exclusion")
            counts[row["reason"]] += 1
            return counts, None
        a, b = (row["predictions"][arm] for arm in ("cold", "sealed"))
        for item in (a, b):
            require(item["hit"] is (item["missing"] is None and item["extra"] is None), "62 wrong endpoint")
        kind = (("both_wrong", "sealed_only"), ("cold_only", "both_right"))[a["hit"]][b["hit"]]
        direct = row["used"] and row["without_prior"] == a["forecast"] != b["forecast"]
        counts.update(comparable=1, used_comparable=int(row["used"]), beneficial=int(direct and kind == "sealed_only"),
                      harmful=int(direct and kind == "cold_only"), unconsumed_difference=int(
                          not row["used"] and a["forecast"] != b["forecast"]))
        counts["used_without_unique_difference"] += int(row["used"] and not direct)
        counts[kind] += 1
        return counts, kind != "cold_only"
    require(task == "63" and (row["prior"] or row["methods"]) and len(row["outputs"]) == 4
            and bool(row["prior"]) == bool(row["providers"]) and len({m["supplier"] for m in row["methods"]})
            == len(row["methods"]) and all(0 < m["available"] < m["generated"] <= step["step"]
                                            for m in row["methods"]), "63 unbound method or prior")
    counts.update(issued=1, prior_use=int(bool(row["prior"])), method_use=int(bool(row["methods"])),
                  mixed=int(bool(row["prior"] and row["methods"])))
    kind = classify_removal(*row["outputs"])
    require((kind != "method_unique" or row["methods"]) and (kind != "knowledge_unique" or row["prior"])
            and (row["reference"] or row["outputs"][:2] == row["outputs"][2:]), "63 unsupported unique credit")
    if row["matches"] is None:
        counts["boundary"] += 1
        return counts, None
    require(step["valid"] and len(row["matches"]) == 4 and all(type(b) is bool for b in row["matches"])
            and len({o for o, b in zip(row["outputs"], row["matches"]) if b}) <= 1
            and len(set(zip(row["outputs"], row["matches"]))) == len(set(row["outputs"])), "63 incompatible truth")
    counts["evaluated"] += 1
    counts[kind] += 1
    full, no_prior, no_method, neither = row["matches"]
    if kind in ("knowledge_unique", "method_unique", "joint", "redundant"):
        counts[kind+"_gain"] += int(full and not neither)
        counts[kind+"_loss"] += int(not full and neither)
    return counts, row["error"] is None if kind not in ("unchanged", "unresolved") else None


def totals(task, counts):
    result = dict(counts=dict(counts), rates=rates(task, counts))
    if task == "62":
        n = counts.get("comparable", 0)
        require(n == sum(counts.get(k, 0) for k in ("both_wrong", "both_right", "sealed_only", "cold_only")),
                "62 incomplete prediction classes")
        result["net"] = (counts.get("sealed_only", 0)-counts.get("cold_only", 0))/n if n else None
        used = counts.get("used_comparable", 0)
        result["used_net"] = (counts.get("beneficial", 0)-counts.get("harmful", 0))/used if used else None
    return result


def summarize(task, events, steps, width, scope):
    counts, samples, histories = Counter(), defaultdict(list), {}
    first, pending, revisions, chronology = None, {}, [], {}
    previous_uses, reuses = {}, []
    if task == "63":
        for step in steps:
            phase = step.get("phase")
            if phase:
                counts.update(phase_readers=phase["uses"], phase_unpaired=len(phase["adopted"]))
                for row in phase["adopted"]:
                    chronology.setdefault(row["definition"], dict(available=row["generated"],
                        generated=row["generated"], adopted=step["step"], first_unique=None,
                        reason="missing_same_prefix_prior_and_phase_removal"))
    seen, cold = set(), set()
    last = 0
    for row in events:
        i = row["step"]
        require(type(i) is int and 1 <= i <= len(steps) and i >= last, "transfer event order")
        step = steps[i-1]
        key = (i, row.get("slot") if task == "34" else None)
        require(row["event"] == step["event"] and key not in seen, "duplicate or foreign transfer use")
        seen.add(key)
        last = i
        changes, result = accumulate(task, row, step)
        counts.update(changes)
        if task == "62":
            require(i == len(seen) and row["cold"] not in cold and row["cold"] != row["event"]
                    and row["prefix"] == step["prefix"], "62 rematched or foreign cold prefix")
            cold.add(row["cold"])
        if task == "63":
            kind = classify_removal(*row["outputs"])
            for m in row["methods"]:
                definition = m["definition"]
                timeline = chronology.setdefault(definition, dict(available=m["available"], generated=m["generated"],
                    adopted=i, first_unique=None, versions=[], independent_reuse=None))
                if m["version"] not in timeline["versions"]:
                    timeline["versions"].append(m["version"])
                timeline["available"] = min(timeline["available"], m["available"])
                timeline["generated"] = min(timeline["generated"], m["generated"])
                # Each subsequent use needs a distinct confirmed question, a
                # disjoint receipt group and an input outside the training cut.
                if len(row["methods"]) == 1 and step["group"] == step["event"] and row["matches"] is not None:
                    old = previous_uses.setdefault((step["segment"], m["version"]), (step, m))
                    paid, parent = old
                    if (paid["step"] < i and paid["event"] != step["before"] and paid["before"] != step["before"]
                            and parent["question"] != m["question"] and parent["sources"] == m["sources"]
                            and m["available"] < paid["step"]):
                        full, _, removed, _ = row["matches"]
                        gain = full and not removed and kind == "method_unique"
                        counts.update(reuses=1, reuse_gain=int(gain))
                        reuses.append(dict(**stamp(step), version=m["version"], previous=paid["event"],
                                           question=m["question"], unique_gain=gain))
                        if timeline["independent_reuse"] is None:
                            timeline["independent_reuse"] = i
                # Removing several methods is a group contrast. No member can
                # inherit sole credit from that removal.
                if kind == "method_unique" and len(row["methods"]) == 1 and result is not None:
                    if timeline["first_unique"] is None:
                        timeline["first_unique"] = i
            if row["prior"]:
                timeline = chronology.setdefault(row["prior"], dict(available=0, generated=None, adopted=i,
                                                                     first_unique=None, independent_reuse=None))
                if kind == "knowledge_unique" and result is not None and timeline["first_unique"] is None:
                    timeline["first_unique"] = i
        if task == "34":
            for ref in row["blockers"]:
                failure = pending.get((step["segment"], row["problem"], ref))
                if failure and not failure.get("veto"):
                    failure["veto"] = row["event"]
                    revisions.append(dict(problem=row["problem"], failure=ref, at=row["event"],
                                          parent=row["version"], state="local_veto", child=None, reuse=None))
        if result is None:
            continue
        domain = identity([step["segment"], step["action"][0], row.get("problem"),
                           row.get("version"), row.get("prior"), [m["definition"] for m in row.get("methods", [])]])
        samples[domain, i].append(result)
        if not result:
            problem = row.get("problem", domain)
            pending[step["segment"], problem, step["event"]] = dict(**stamp(step), problem=problem,
                age=len(steps)-i, reason="needs_new_mapping" if task != "63" else "needs_independent_revision")
            if first is None:
                first = dict(**stamp(step), problem=problem, slot=row.get("slot"),
                             error=row.get("error") or row.get("predictions") or row.get("matches"))
                if task == "62":
                    first.update(roles=row["roles"], cold=row["cold"], used=row["used"])
    complete = {}
    for (domain, i), results in samples.items():
        history = histories.setdefault(domain, History(width))
        history.update(i, all(results))
        if history.trials % width == 0:
            complete[domain] = history.read()
    state = "checked" if events else "no_opportunity"
    if scope == "ordinary" and task == "62":
        state = "requires_sealed_pair"
    if task == "34" and steps and all(s.get("eligibility") == "no_catalog" for s in steps):
        state = "unobserved"
    if task == "34" and events and not counts["used"]:
        state = "not_used"
    if task == "63" and not events and counts["phase_unpaired"]:
        state = "awaiting_joint_comparison"
    if events and task in ("62", "63") and not (counts["comparable"] or counts["evaluated"]):
        state = "unobserved"
    return dict(**totals(task, counts), status=state, events=events, evidence=identity(events),
                first_error=first, pending=list(pending.values()), revisions=revisions,
                history={k: dict(**complete.get(k, h.read()), tail=h.trials % width, last_observed=h.last)
                         for k, h in histories.items()},
                chronology=chronology, last_checked=len(steps), independent_reuses=reuses, control_gain=None)


def report(game, scope, width, steps, events, prefix, **fields):
    require(type(width) is int and width > 0 and len({s["event"] for s in steps}) == len(steps)
            and len({s["command"] for s in steps}) == len(steps) and all(
                r["step"] == i and r["action"][0] in range(1, 8) for i, r in enumerate(steps, 1)),
            "invalid transfer action sequence")
    tasks = {task: summarize(task, events[task], steps, width, scope) for task in TASK_RATES}
    return dict(version=1, game=game, scope=scope, width=width, actions=len(steps), last_prefix=prefix,
                steps=steps, tasks=tasks, evidence=identity([game, scope, width, prefix, steps, events, fields]), **fields)


class Effects:
    """One ordinary attempt. A RESET clears local roles, not the catalog's first-encounter guard."""
    def __init__(self, public, width):
        self.width = width
        session = json.loads(read_public_file(public, "learning/session.json")[0])
        self.library = session.get("transport_library")
        self.game = self.roles = self.prefix = None
        self.definitions = defaultdict(Definitions)
        self.steps, self.events = [], {k: [] for k in TASK_RATES}
        self.resets = 0

    def check(self, event, decision, check, prior, data, ledger):
        game = data["game_id"]
        if self.game is None:
            self.game = game
            if (self.library or {}).get("version") == 1:
                self.roles = CatalogRoles(game, self.library)
        require(self.game == game, "foreign transfer target")
        self.prefix = ledger.prefix
        if not event["action"]["id"]:
            self.resets += 1
            if self.roles:
                self.roles.previous = None
            return
        paid = ledger.rows[-1]
        step = {k: paid[k] for k in ("step", "event", "command", "segment", "before", "decision", "prefix")}
        step.update(action=list(action(event["action"])), valid=continuous_history(event, prior, data),
                    group=(check.get("source_independence") or {}).get("group"))
        require(step["event"] == event["event_id"] and step["before"] == event["before_ref"]
                and step["step"] == len(self.steps)+1 and step["decision"] == event["dispatch"]["decision_sha256"]
                and step["command"] == decision["command_id"] == event["command_ref"]
                and tuple(step["action"]) == tuple(paid["action"]) == action(decision["action"]),
                "34 unsigned transfer decision")
        self.steps.append(step)
        ticket = decision.get("adjacent_effect")
        before = np.asarray(prior["frame"][-1], dtype=np.uint8)
        after = np.asarray(data["frame"][-1], dtype=np.uint8) if step["valid"] else None
        if self.roles:
            step["eligibility"] = ("isolated" if not ticket else
                                   "no_witness" if not self.roles.previous or not self.roles.previous[1] else
                                   "experienced" if tuple(step["action"]) in self.roles.experienced else
                                   "expected_hold" if ticket["forecast"]["expects_empty"] else "no_free_port")
            if ticket:
                rows = self.roles.review(step, ticket, before, prior["available_actions"], after)
                self.events["34"].extend(rows)
                if rows:
                    step["eligibility"] = "question"
                check_settlement(ticket, check["adjacent_effect"], step["valid"], before.shape[1],
                                 after.tobytes() if after is not None else None)
            self.roles.observe(step, before, after)
        else:
            step["eligibility"] = "no_catalog"
            require(not (ticket or {}).get("transport"), "34 unpinned ordinary prior")
        book = self.definitions[prior["levels_completed"], before.shape]
        use = book.payment(step, decision, ticket, check, before, after)
        if use:
            self.events["63"].append(use)

    def finish(self, summary):
        if self.roles:
            require(sha256(LIBRARY.read_bytes()).hexdigest() == self.roles.library, "34 withdrawn library")
        require(self.game == summary["game"] and len(self.steps) == summary["actions"]
                and self.prefix == summary["last_prefix"] and self.resets == summary["resets"], "transfer receipt scope")
        return report(self.game, "ordinary", self.width, self.steps, self.events, self.prefix, library=self.library)


def check_chain(game, rows):
    prefix, previous, seen, n = identity([game]), None, set(), 0
    require(rows and not rows[0]["command"][0], "62 no initial reset")
    for row in rows:
        require(row["event"] not in seen and row["prefix"] == prefix, "62 foreign or broken prefix")
        seen.add(row["event"])
        if row["command"][0]:
            n += 1
            require(row["predecessor"] == previous and row["decision"] and row["response"], "62 unbound receipt")
        require(row["step"] == n, "62 skipped action")
        prefix, previous = row["after"], row["event"]
    return n


def paired_cut(cold, sealed):
    """An absorbing cut. A later identical frame can never rejoin these streams."""
    for index, (a, b) in enumerate(zip_longest(cold, sealed)):
        if a is None or b is None:
            return index, dict(index=index, kind="end")
        require(a["prefix"] == b["prefix"], "62 different predecessor")
        if tuple(a["command"]) != tuple(b["command"]):
            return index, dict(index=index, kind="command", prefix=a["prefix"], step=a["step"],
                               cold=list(a["command"]), sealed=list(b["command"]), needs_intervention="78")
        if a["after"] != b["after"]:
            return index, dict(index=index, kind="response", prefix=a["prefix"], step=a["step"],
                               cold=a["after"], sealed=b["after"])
        require(a["valid"] == b["valid"] and a["step"] == b["step"], "62 different receipt boundaries")
    return len(sealed), None


def target(root, game, arm, rows, checksum):
    directory = root/arm/"checks"/game
    status = load(directory, "target.json")
    selected = status["original"]["selected"]
    require(selected in ("initial", "transport-retry") and status["game"] == game and status["arm"] == arm
            and status["receipts"]["actions"] == check_chain(game, rows), "62 different target attempt")
    folder = root/arm/"captures"/game/game
    public = (folder/"transport-retry" if selected == "transport-retry" else folder)/"public"
    session = load(public, "learning/session.json")
    require(session["transport_library"] == dict(version=2, target=family(game), arm=arm, library=checksum)
            and not session["frozen"], "62 stale or missing target source")
    return public


def decision_at(public, row, arm, library):
    from scripts.v22_receipts import endpoint
    event = load(public, Path("events")/(row["event"]+".json"))
    require(event["event_id"] == row["event"] and tuple(row["command"]) == action(event["action"])
            and event["completion"] == "confirmed" and event["before_ref"] == row["predecessor"]
            and event["response_blob"] == row["response"] and event["dispatch"]["decision_sha256"] == row["decision"],
            "62 changed raw action")
    decision = load(public, Path("decisions")/(event["command_ref"]+".json"), row["decision"])
    require(decision["command_id"] == event["command_ref"] and decision["before_ref"] == row["predecessor"]
            and action(decision["action"]) == tuple(row["command"]), "62 changed actual command")
    ticket = decision.get("adjacent_effect")
    if ticket:
        proof = ticket["transport"]
        require(proof["library"] == library and proof["arm"] == arm and proof["before"] == row["predecessor"]
                and tuple(ticket["forecast"]["command"]) == tuple(row["command"]) == tuple(proof["command"])
                and (not row["valid"] or sorted(endpoint(ticket["forecast"])) == sorted(map(tuple, row["predicted"])))
                and (arm != "cold" or not (proof["extra"] or proof["items"] or proof["levels"] or proof["probe"])),
                "62 foreign library or forecast")
    else:
        require("predicted" not in row and not row["groups"], "62 isolated forecast")
    return event, decision


def verify_transfer(root, game, audits, width=5):
    """Join the already reconstructed audit_target rows at review_pair and independent check()."""
    root = Path(root)
    require(set(audits) == {"cold", "sealed"} and Path(game).name == game, "62 invalid pair")
    libraries = load(root/"sources", "seal.json")["packets"][game]
    paths = {arm: target(root, game, arm, rows, libraries[arm]) for arm, rows in audits.items()}
    packets = {arm: load(root/"sources", game+"-"+arm+".json", libraries[arm]) for arm in paths}
    packet = packets["sealed"]
    suppliers = [s["family"] for s in packet["sources"]]
    require(all(p["arm"] == arm and p["target"] == family(game) for arm, p in packets.items())
            and not packets["cold"]["sources"] and not packets["cold"]["table"]
            and suppliers and len(set(suppliers)) == len(suppliers) and family(game) not in suppliers,
            "34 missing, repeated or same-family prior")
    cold, sealed = audits["cold"], audits["sealed"]
    limit, split = paired_cut(cold, sealed)
    steps, events = [], {k: [] for k in TASK_RATES}
    public = paths["sealed"]
    history, definitions = Evidence(), defaultdict(Definitions)
    prior, segment = None, 0
    for index, row in enumerate(sealed):
        cmd = tuple(row["command"])
        if not cmd[0]:
            event = load(public, "events/"+row["event"]+".json")
            require(event["event_id"] == row["event"] and action(event["action"]) == cmd, "62 wrong reset")
        else:
            event, decision = decision_at(public, row, "sealed", libraries["sealed"])
        data = json.loads(public_blob(public, event["response_blob"]))
        visible = [data[k] for k in ("state", "levels_completed", "win_levels", "full_reset", "available_actions", "frame")]
        require(data["game_id"] == game and identity([row["prefix"], cmd, visible]) == row["after"]
                and continuous_history(event, prior, data) is row["valid"], "62 inconsistent visible prefix")
        if not cmd[0]:
            history = Evidence()
            segment += 1
            prior = data
            continue
        before = np.asarray(prior["frame"][-1], dtype=np.uint8)
        after = np.asarray(data["frame"][-1], dtype=np.uint8) if row["valid"] else None
        step = dict(**stamp(row), command=event["command_ref"], before=row["predecessor"], segment=segment,
                    action=list(cmd), decision=row["decision"], prefix=row["prefix"], valid=row["valid"])
        steps.append(step)
        ticket = decision.get("adjacent_effect")
        check = load(public, "checks/"+step["command"]+".json")
        step["group"] = (check.get("source_independence") or {}).get("group")
        roles = []
        if ticket:
            roles = sealed_roles(history, packet, step, ticket, row, before, after)
            events["34"].extend(roles)
            check_settlement(ticket, check["adjacent_effect"], row["valid"], before.shape[1],
                             after.tobytes() if after is not None else None)
        step["eligibility"] = "question" if roles else "no_witness" if ticket else "isolated"
        if index < limit:
            book = definitions[prior["levels_completed"], before.shape]
            use = book.payment(step, decision, ticket, check, before, after)
            peer = cold[index]
            _, reference = decision_at(paths["cold"], peer, "cold", libraries["cold"])
            explicit = {k: bool(t and t["forecast"]["expects_empty"])
                        for k, t in (("cold", reference.get("adjacent_effect")), ("sealed", ticket))}
            truth = edits(before, after) if after is not None else None
            selected = [r["problem"] for r in roles if r["reason"] == "bound"]
            paired = paired_event(step, peer, row, truth, bool(use and use["prior"]), selected, explicit)
            paired["without_prior"] = use["outputs"][1] if paired["used"] else None
            events["62"].append(paired)
            if use:
                events["63"].append(use)
        if after is not None:
            history.observe(before, after, step["before"], step["event"], cmd)
        else:
            history = Evidence()
            segment += 1
        prior = data
    return report(game, "sealed_pair", width, steps, events, sealed[-1]["after"], library=libraries,
                  first_difference=split, cold_prefix=cold[-1]["after"],
                  unmatched={arm: sum(bool(r["command"][0]) for r in rows[limit:]) for arm, rows in audits.items()})


def aggregate(reports, scope):
    seen, games = set(), set()
    counters = {task: Counter() for task in TASK_RATES}
    for value in reports:
        game = value["game"]
        require(game not in games and value["version"] == 1 and value["scope"] == scope
                and value["tasks"].keys() == TASK_RATES.keys(), "repeated target or foreign transfer protocol")
        games.add(game)
        steps = value["steps"]
        observed = {s["event"] for s in steps}
        require(not seen & observed and len(steps) == value["actions"], "reused transfer receipt")
        seen.update(observed)
        events = {k: t["events"] for k, t in value["tasks"].items()}
        extra = {"library": value["library"]}
        if scope == "ordinary":
            require(not events["62"] and (value["library"] == contract() or not events["34"]),
                    "62 unpaired ordinary gain or wrong library")
        else:
            extra.update({k: value[k] for k in ("first_difference", "cold_prefix", "unmatched")})
            length = len(steps)-value["unmatched"]["sealed"]
            require(len(events["62"]) == length and all(r["step"] <= length for r in events["63"]),
                    "62 missing pair or credit after cut")
            by_step = defaultdict(list)
            for role in events["34"]:
                if role["reason"] == "bound":
                    by_step[role["step"]].append(role["problem"])
            used = {r["step"]: r["outputs"][1] for r in events["63"] if r["prior"]}
            require(all(r["roles"] == by_step[r["step"]] and r["used"] == (r["step"] in used)
                        and r["without_prior"] == used.get(r["step"])
                        for r in events["62"]), "62 shifted target mapping")
        rebuilt = report(game, scope, value["width"], steps, events, value["last_prefix"], **extra)
        require(identity(rebuilt) == identity(value), "changed transfer denominator or first error")
        for task, c in counters.items():
            c.update(rebuilt["tasks"][task]["counts"])
    return dict(version=1, games=len(games), tasks={k: totals(k, c) for k, c in counters.items()})


def transfer_batch(effects):
    return aggregate(effects, "sealed_pair")


def batch(rows):
    reports = []
    for row in rows:
        part, summary = row["health"]["transfer_effects"], row["receipts"]
        require(part["game"] == row["game"] == summary["game"] and part["actions"] == summary["actions"]
                and part["last_prefix"] == summary["last_prefix"], "crossed ordinary payment")
        if "evidence" in row["health"]:
            actions = [e for e in row["health"]["evidence"]["events"] if e["action"][0]]
            for step, paid in zip(part["steps"], actions, strict=True):
                require(all(step[k] == paid[k] for k in ("event", "step", "before", "command", "segment",
                                                         "action", "decision", "group")), "foreign transfer decision")
        phase = row["health"].get("phase_consumption")
        if phase:
            audited = {e["event"]: identity(sorted([u["use"], u["definition"], u["slot"], u["decision"]]
                                                   for u in e["readers"])) for e in phase["events"] if e["readers"]}
            require(audited == {s["event"]: s["phase"]["signature"] for s in part["steps"] if "phase" in s},
                    "63 phase reader mismatch")
        reports.append(part)
    return aggregate(reports, "ordinary")
