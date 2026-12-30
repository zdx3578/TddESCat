"""Issue a new terminal read after a genuine refusal, before any public reply.

The SDK trial consumes only a single fresh menu sequence. The historical
trial has a separate process and uses a committed contiguous reset suffix.
"""

import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
import subprocess

import numpy as np

from scripts.v21_capture_identity import ROOT, action_category_identity, file_digest
from scripts.v22_domain_reads import audit_domain, settle_domain
from scripts.v22_generated_reads import GeneratedReadAudit, Prefix
from scripts.v22_operational import action, digest, require
from scripts.v22_phase_trials import Log, event_key, native
from scripts.v22_sdk_branches import versions
from scripts.v22_whole_trials import seal
from tests.bench.v21_common_online import classify
from tests.bench.v21_unseen_protocol import Issue, RESET, canonical, validate_reply
from tests.bench.v21_unseen_stream import PublicSDK
from tests.bench.v22_generated_reads import SOURCE, check_binding, receipt_of

ENROLLMENT = ROOT/"docs/changelog/2026-12-29-认知能力自主构建/evidence/29-domain-intent.json"
ENROLLED = "7398a4bf1194c31e566aabc04284899f85b3c22cbf54275050669bc892172975"


def select(issued, menu):
    legal = {(a, -1, -1) for a in menu if 1 <= a <= 5}
    if not legal:
        return None
    if sum(issued.values()) == 1:
        repeated = next((c for c in legal if issued[c]), None)
        if repeated is not None:
            return list(repeated)
    return list(min(legal, key=lambda cmd: (issued[cmd], cmd)))


def intervention(prefix, plan, claim, outcome):
    if claim is None:
        return None
    programs, sources, veto = set(), set(), []
    for r in claim["rows"]:
        if r["status"] != "known":
            continue
        programs.add(r["program"])
        sources.update(plan["reads"][k] for k in r["support"])
        a, b = [prefix.samples[k-1] for k in r["veto"]]
        # Return to the conflicting domain. Both veto events again match
        # the same requested input and have different terminal colours.
        require(a.command == b.command and all(a.prior[k-1] == b.prior[k-1] and
                a.windows[-1][k-1] != b.windows[-1][k-1] for k in r["sites"]), "lost original veto")
        veto.append(r["veto"])
    return dict(programs=sorted(programs), sources=sorted(sources), veto=veto,
                paid=bool(outcome["uses"]) and all(u["status"] != "unknown" for u in outcome["uses"]))


class Counts:
    """One signed caller is one group. A member use is one site at one action."""

    def __init__(self):
        self.steps, self.groups, self.cells, self.erased = Counter(), Counter(), Counter(), Counter()
        self.declared, self.paid = set(), set()

    def add(self, claim, outcome):
        self.steps["attempted"] += 1
        if claim is None:
            require(outcome is None, "unexpected answer")
            self.steps["no_opportunity"] += 1
            return
        require(claim["rows"] and outcome["id"] == claim["id"], "empty domain issue")
        self.steps["with_question"] += 1
        used = iter(outcome["uses"])
        seen = set()
        for r in claim["rows"]:
            sites = r["sites"]
            require(sites and len(set(sites)) == len(sites) and seen.isdisjoint(sites), "overlapping members")
            self.declared.update(sites)
            seen.update(sites)
            n = len(sites)
            self.groups["declared"] += 1
            self.cells["declared"] += n
            if r["status"] != "known":
                self.groups[r["status"]] += 1
                self.cells["unavailable"] += n
                continue
            u = next(used, None)
            require(u and u["caller"] == r["caller"] and u["program"] == r["program"], "missing issued use")
            self.groups["issued"] += 1
            self.groups[u["status"]] += 1
            self.cells["issued"] += n
            for key, other in zip(("command", "prior"), r["proof"]["rebound"], strict=True):
                self.erased[key+("_lost" if other is None else "_retained")] += n
            if u["actual"] is None:
                require(u["status"] == "unknown", "unearned boundary")
                self.cells["unknown"] += n
                continue
            require(len(u["actual"]) == n and u["status"] == (
                "supported" if u["actual"] == [r["value"]]*n else "refuted"), "partial answer")
            self.paid.update(sites)
            for actual in u["actual"]:
                prior = "right" if actual == r["prior"] else "wrong"
                current = "right" if actual == r["value"] else "wrong"
                self.cells[prior+"_"+current] += 1
                self.cells[current] += 1
                self.cells["changed" if r["value"] != r["prior"] else "hold"] += 1
        require(next(used, None) is None, "unasked extra use")
        self.steps["with_answer" if outcome["uses"] else "unavailable"] += 1

    def report(self):
        c = self.cells
        require(c["declared"] == c["issued"]+c["unavailable"] and
                c["issued"] == c["unknown"]+c["right"]+c["wrong"], "unbalanced domain counts")
        return dict(steps=self.steps, groups=self.groups, cells=self.cells, erased=self.erased,
                    unique_declared_sites=len(self.declared), unique_paid_sites=len(self.paid))


def costs(ticket, payment):
    result = Counter()
    for k, packet in (("issue", ticket), ("settle", payment)):
        for part in ("baseline", "extra", "cost"):
            if k == "issue" and part == "cost":
                continue
            timing = packet[part]
            require(set(timing) == {"ns", "bytes", "calls"} and all(type(n) is int and n >= 0
                    for n in timing.values()), "invalid resource receipt")
            result.update({f"{k}_{part}_{kind}": count for kind, count in timing.items()})
        for part in ("generated_reads", "domain"):
            result[f"{k}_{part}_bytes"] = 0 if packet[part] is None else len(canonical(packet[part]))
    claim = ticket["domain"]
    if claim:
        n = len(ticket["generated_reads"]["reads"])-1
        result["source_inspections"] = result["command_comparisons"] = len(claim["rows"])*n
        result["prior_comparisons"] = result["member_outcomes"] = sum(len(r["sites"])*n for r in claim["rows"])
        result["proof_bytes"] = sum(len(canonical(r["proof"])) for r in claim["rows"] if r["proof"])
        if payment["proof"]["paid"]:
            result["support_withdrawals"] = len(payment["proof"]["sources"])
            result["program_withdrawals"] = len(payment["proof"]["programs"])
            result["event_withdrawals"] = 1
    return result


def visible(reply):
    return {k: v for k, v in reply.items() if k not in ("game_id", "guid")}


class Trial:
    """One action is sent only after its issue and the independent verification."""

    def __init__(self, log, worker, reference):
        self.log, self.worker, self.reference = log, worker, reference
        self.audit = GeneratedReadAudit(strict_regions=True, strict_projection=True)
        self.last = self.prior = self.due = None
        self.measures, self.counts, self.ledger = {}, {}, []

    def exchange(self, **message):
        return self.worker(**message) if self.log.fresh else None

    def open(self, step, reply, ref):
        self.step = step
        response = self.exchange(op="open", step=step, event=ref, visible=reply)
        received = self.log.record(step, "settled", response)
        require(received == dict(anchor=ref, sequence=step, native=self.reference), "unbound native session")
        self.last, self.prior = ref, dict(game_id="anonymous", guid="episode", **reply)

    def issue(self, command, *, enrolled=None):
        require(not self.due and self.prior["state"] == "NOT_FINISHED" and
                command[0] in self.prior["available_actions"], "late or unavailable command")
        self.step += 1
        request = self.exchange(op="ask", step=self.step, command=command)
        ticket = self.log.issue(self.step, command, request)
        require(set(ticket) == {"action", "before_ref", "generated_read_version", "generated_reads",
                "domain", "baseline", "extra"} and ticket["before_ref"] == self.last and
                list(action(ticket["action"])) == command, "unbound action")
        plan = ticket["generated_reads"]
        require(plan["before"] == self.last, "detached question")
        if enrolled is not None:
            require(all(plan[k] == enrolled[k] for k in (
                "version", "anchor", "before", "extent", "image", "command", "reads", "rows")),
                "not the enrolled terminal questions")
        prefix = Prefix(self.audit.samples, np.asarray(self.prior["frame"][-1], dtype=np.uint8), command)
        claim = audit_domain(prefix, plan, ticket["domain"])
        self.due = prefix, ticket, claim

    def close(self, ref, reply, segment):
        prefix, ticket, claim = self.due
        event = dict(event_id=ref, before_ref=self.last, sequence=self.step, action=ticket["action"])
        observation = dict(game_id="anonymous", guid="episode", **reply)
        boundary = classify(self.prior, event, observation)
        raw = self.exchange(op="close", step=self.step, event=ref, visible=reply)
        payment = self.log.record(self.step, "settled", raw)
        require(payment["boundary"] == boundary, "different response boundary")
        self.audit.verify(event, ticket, payment, self.prior, observation, boundary)
        frame = np.asarray(reply["frame"][-1], dtype=np.uint8).ravel() if boundary == "continuous" else None
        receipt = settle_domain(claim, frame, ref)
        require(digest(receipt) == digest(payment["domain"]), "misbound terminal settlement")
        proof = intervention(prefix, ticket["generated_reads"], claim, receipt)
        require(digest(proof) == digest(payment["proof"]), "incorrect source retirement")
        self.counts.setdefault(segment, Counts()).add(claim, receipt)
        charges = costs(ticket, payment)
        self.measures.setdefault(segment, Counter()).update(charges)
        self.ledger.append(dict(step=self.step, segment=segment, event=ref, before=self.last,
                                command=prefix.command, boundary=boundary, cost=charges,
                                domain=claim, receipt=receipt, withdrawals=proof))
        self.last, self.prior, self.due = ref, observation, None

    def finish(self, stop):
        require(self.due is None, "unpaid terminal prediction")
        closed = self.log.record(self.step, "closed", self.exchange(op="done", step=self.step))
        require(closed == dict(sequence=self.step, last=self.last), "unstated terminal step")
        return dict(stop=stop, head=self.log.finish(), steps=self.ledger, costs=self.measures,
                    by_segment={k: v.report() for k, v in self.counts.items()})


def run_sdk(trial, sdk, setting):
    """Only the menu, public state and past command counts enter selection."""
    issued = Counter()
    state = None
    log = trial.log
    for step in range(setting["budget"]+1):
        if step:
            if state.current[0] != "NOT_FINISHED":
                return trial.finish("terminal")
            command = select(issued, state.menu)
            if command is None:
                return trial.finish("no_eligible_action")
            issued[tuple(command)] += 1
            trial.issue(command)
        else:
            command = list(RESET)
            require(log.issue(0, command) is None, "reset prediction")
        question = Issue(step, tuple(command), {})
        link = log.link
        # Log.issue flushed the complete binding before this sole SDK call.
        reply = log.record(step, "reply", sdk.call(setting["game"], question) if log.fresh else None)
        state = validate_reply(reply, question, state)
        ref = event_key(link, step, reply)
        if not step:
            trial.open(step, reply, ref)
        else:
            trial.close(ref, reply, "new_sdk")
    return trial.finish("budget")


def run_archive(trial, source, trace, setting):
    """Only after the last real reset. The enrolled old issuer is checked too."""
    first, last = setting["sequential_holdout"]
    require(setting["diagnostic_end"] == first-1 and file_digest(source) == setting["source_sha256"] and
            file_digest(trace) == setting["signed_sha256"], "changed chronological slice")
    log, prior = trial.log, None
    previous, step = None, 0
    old_audit = GeneratedReadAudit(strict_regions=False, strict_projection=False, strict_availability=False)
    with gzip.open(source, "rb") as inputs, gzip.open(trace, "rb") as old:
        for raw in inputs:
            packet = json.loads(raw)
            if packet["kind"] == "reset":
                previous, prior = receipt_of(packet, next(inputs))
                require(packet["number"] == step and step <= setting["episode_start"], "unregistered reset")
                if step == setting["episode_start"]:
                    require(log.issue(step, list(RESET)) is None, "archive reset prediction")
                    opening = visible(prior)
                    require(log.record(step, "reply", opening) == opening, "changed archive opening")
                    trial.open(step, opening, previous)
                continue
            if packet["kind"] != "dispatch":
                continue
            step += 1
            issued = json.loads(next(old))
            require(step == packet["number"] and step <= last, "disconnected archive payment")
            eligible = step > setting["episode_start"]
            if eligible:
                require(issued["issue"] is not None, "missing old question")
                trial.issue(packet["value"]["action"], enrolled=issued["issue"])
            payment = json.loads(next(old))
            ref, data = check_binding(packet, issued, payment, previous, next(inputs))
            if eligible:
                event = payment["event"]
                old_audit.verify(event, dict(generated_read_version=1, generated_reads=issued["issue"]),
                                 dict(generated_reads=payment["result"]), prior, data, classify(prior, event, data))
                reply = visible(data)
                require(log.record(step, "reply", reply) == reply, "changed historical answer")
                trial.close(ref, reply, "archive_diagnostic" if step < first else "archive_sequential")
            previous, prior = ref, data
        require(step == last and next(old, None) is None, "truncated archive")
    return trial.finish("archive_end")


def collect(out, trace_dir=None, *, worker=None, sdk=None):
    fresh = worker is not None
    require(file_digest(ENROLLMENT) == ENROLLED, "changed experiment registration")
    spec = json.loads(ENROLLMENT.read_bytes())
    archived = trace_dir is not None
    mode = "archive" if archived else "sdk"
    setting = spec[mode]
    if archived:
        setting = dict(setting, episode_start=260)
    manifest = out/"intent.json"
    producer = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip() if fresh else (
        json.loads(manifest.read_bytes())["producer"])
    reference = action_category_identity()
    intent = dict(version=1, registration=ENROLLED, setting=setting, mode=mode, producer=producer, native=reference,
                  ordinary_credit=False, control=False, sdk=versions() if not archived else None)
    stamp = seal(manifest, intent, fresh)
    paid = out/"paid.jsonl.gz"
    with gzip.open(paid, "xb" if fresh else "rb", compresslevel=3) as stream:
        trial = Trial(Log(stream, stamp, fresh), worker, reference)
        if archived:
            source, = SOURCE.glob(setting["game"]+"-*.jsonl.gz")
            result = run_archive(trial, source, trace_dir/("events-"+source.name), setting)
        else:
            result = run_sdk(trial, sdk, setting)
    require(stamp == file_digest(manifest), "replaced native intent")
    summary = dict(mode=mode, producer=producer, authority=False, ordinary_credit=False, intent=stamp,
                   trace=file_digest(paid), **result)
    seal(out/"summary.json", summary, fresh)
    return summary


def run(out, trace_dir=None):
    from scripts.v22_acceptance import plan, verify_bundle
    require(not subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT), "dirty experimental build")
    sdk = None
    out.mkdir(parents=True)
    if trace_dir is None:
        games, bundle = plan()
        verify_bundle(bundle, games)
        require(json.loads(ENROLLMENT.read_bytes())["sdk"]["game"] in games, "unknown SDK experiment")
        sdk = PublicSDK(bundle, out/"sdk")
    with native(out, program="v22_domain_trials.jl") as worker:
        return collect(out, trace_dir, worker=worker, sdk=sdk)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--archive", type=Path, help="original archive-r05 signed replay directory, no SDK")
    parser.add_argument("--inspect", action="store_true", help="independent reconstruction from records only")
    args = parser.parse_args()
    operation = collect if args.inspect else run
    result = operation(args.output, args.archive)
    print(json.dumps(result["by_segment"], sort_keys=True))
