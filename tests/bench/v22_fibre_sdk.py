"""Prospective, non-voting trials of a program learned from two historical repairs.

No game results, including current SDK results, decide enrollment or ranking.
Only a signed input may receive a reply. The two development openings and all
remaining validation openings have identical stop rules and separate reports.
"""
import argparse
from collections import Counter, defaultdict
import gzip
from importlib.metadata import version
import json
from pathlib import Path
import subprocess
from time import perf_counter_ns

from scripts.v21_capture_identity import ROOT, file_digest
from scripts.v21_collect import plan as roster
from scripts.v22_operational import digest, require
from tddesc_tools.suite import learning_source_digest
from tests.bench.v21_quotient_live import PINS, verify_bundle
from tests.bench.v21_unseen_stream import PublicSDK
from tests.bench.v22_branch_audit import IDENTITY, RECORD
from tests.bench.v22_branch_extension import REPORT
from tests.bench.v22_branch_outcomes import rolls
from tests.bench.v22_cold_sdk import Exchange, contexts
from tests.bench.v22_fibre_controls import Controls
from tests.bench.v22_fibre_stream import Production, worker
from tests.bench.v22_ordered_panel import encode
from tests.bench.v22_ordered_query import GAME, bind, origin
from tests.bench.v22_unpaid_questions import ARCHIVE, PILOT

WINDOW, LIMIT, RETURNS = 28, 50, 4
SEED = "3dd38c9a2591d7abb00f6a9efed70df5211a56b7f796a3117a8d4730a4c9e6e7"
PRIOR = {
    "raw08-2/summary.json": ARCHIVE,
    "maps6-pilot04.json": PILOT,
    "branch-start2/report.json": REPORT,
    "cold-start1/report.json": "b85af8623343f979ca315f74a023937ea94ee951f1ccde0cbd805a9178f3d9c5",
    "branch-re86-2/report.json": "33af5f424b9a1841ab42f351219d2c4a1427c33b65df4d78bb880a839b4304ac",
    "ordered-sdk2/report.json": "933d2153da13238814d9cd8a7aaef37fa3bcd7e28c4b82ee34c0ea82d12083b2",
    "ordered-sdk2/physical/query-0.jsonl.gz": "96764ce0459469bb399439f4bbe73b2a4abd18033dd3bf028a7a7ed7060dd51d",
    "ordered-sdk2/physical/query-1.jsonl.gz": "985cda65a6a69d332e0f890fd692dc1c2058e5b9f5e7c36d547284b0a4605ba2",
}


def seed():
    path = RECORD.with_name("49-fibre-teachers.json")
    require(file_digest(path) == SEED, "changed automatic source")
    return json.loads(path.read_bytes())


def enrollment(method):
    require(file_digest(RECORD) == IDENTITY, "changed previous enrollment")
    previous = json.loads(RECORD.read_bytes())
    old = previous["cohort"]
    development = [old[0], old[-2]]
    exclusions = {k: v for k, v in previous["excluded"].items() if v != "previous_cold_trial"}
    validation = (set(old) | set(previous["excluded"])) - set(exclusions) - set(development)
    require(len(exclusions) == 11 and len(validation) == 12, "incomplete menu census")
    return dict(develop=development, validate=sorted(validation, key=lambda g: digest((method, g))),
                excluded=exclusions)


def previous_contexts(folder, split):
    for key, sha in PRIOR.items():
        require(file_digest(folder/key) == sha, "different overlap archive "+key)
    pilot = json.loads((folder/"maps6-pilot04.json").read_bytes())
    source = folder/"raw08-2"
    manifest = json.loads((source/"summary.json").read_bytes())["included"]
    known = {}
    for g in split["develop"] + split["validate"]:
        require(file_digest(source/(g+".json.gz")) == manifest[g]["records"], "changed archived observations")
        known[g] = contexts(source, pilot, g)

    def replay(wire, sha, game):
        require(file_digest(wire) == sha, "changed overlap stream")
        screen = None
        with gzip.open(wire) as f:
            for n, sent, reply, _ in rolls(map(json.loads, f)):
                if n:
                    known[game].add(digest((screen, sent["command"])))
                screen = reply["frame"][-1]

    for label in ("branch-start2", "cold-start1"):
        book = folder/label
        for game, sha in json.loads((book/"report.json").read_bytes())["games"].items():
            if game in known:
                page = book/(game+".json")
                require(file_digest(page) == sha, "changed prior session identity")
                replay(book/(game+".jsonl.gz"), json.loads(page.read_bytes())["wire"], game)
    extra = folder/"branch-re86-2"
    replay(extra/"new.jsonl.gz", json.loads((extra/"report.json").read_bytes())["wire"], split["develop"][1])
    frame = None
    for i in range(2):
        with gzip.open(folder/f"ordered-sdk2/physical/query-{i}.jsonl.gz") as f:
            events = map(json.loads, f)
            for sent in events:
                reply = next(events)
                require(sent["kind"] == "command" and reply["kind"] == "receipt", "different prior schedule")
                if sent["number"]:
                    known[GAME].add(digest((frame, sent["value"]["action"])))
                frame = reply["value"]["frame"][-1]
    return known


def agenda(term, game, step, previous, frame, available, history):
    require(len(set(available)) == len(available) and all(type(i) is int and i in range(1, 8)
                                                        for i in available), "invalid action menu")
    proposals = []
    options = []
    for i in sorted(available):
        if i == 6 or i == 7 or i == previous[0]:
            proposals.append(dict(action=i, skipped={6: "click", 7: "isolated"}.get(i, "repeat")))
            continue
        cmd = [i, -1, -1]
        context = digest((frame, cmd))
        order = digest((term, game, step, cmd))
        seen = context in history
        proposals.append(dict(action=i, command=cmd, context=context, order=order, known=seen))
        options.append((seen, order, cmd))
    return dict(proposals=proposals, selected=min(options)[-1] if options else None)


def followup(vote, children):
    # A same-step child cannot pay for its own discovery.
    node = vote["source"]
    through = vote["sequence"]
    used = set()
    necessary = False
    while node in children:
        require(node not in used, "cyclic revision")
        used.add(node)
        child = children[node]
        if child["sequence"] >= through:
            return False
        necessary |= bool(child["proofs"])
        through, node = child["sequence"], child["parent"]
    return necessary


def stop(number, retained, returns):
    if number < WINDOW:
        return None
    if not retained:
        return "no_signed_calls"
    if len(returns) >= RETURNS:
        return "four_independent_returns"
    return "budget" if number >= LIMIT else None


def strict(vote):
    return all(vote["categories"][k] for k in ("necessary", "new_input", "new_request"))


def census(reports):
    def subtotal(games):
        counts, groups = Counter(), Counter()
        compare = defaultdict(Counter)
        for g in games:
            body = reports[g]
            c = body["counts"]
            counts.update(c)
            counts.update(no_call=int(not c.get("retained")), no_payment=int(not c.get("independent")))
            groups.update(body["independent"])
            for k, values in body["comparisons"].items():
                compare[k].update(values)
        return dict(games=games, counts=counts, comparisons=compare, independent=groups)
    ordered = list(reports)
    largest = max(sorted(reports), key=lambda g: reports[g]["counts"].get("supported", 0))
    return dict(all=subtotal(ordered), largest=largest,
                without_largest=subtotal([g for g in ordered if g != largest]))


class Ledger:
    def __init__(self):
        self.counts = Counter()
        self.groups = defaultdict(set)
        self.first = {}
        self.past = set()
        self.returns = set()

    def record(self, calls, votes, children):
        current = {(r["id"], r["member"]) for r in calls}
        for vote in votes:
            fresh = (vote["id"], vote["member"]) not in self.past
            event = vote["event"]
            paid = followup(vote, children)
            if paid:
                self.returns.add(event)
            new = strict(vote) and fresh
            for field, include in (
                    ("after_binary", paid),
                    ("first_pair", new),
                    ("first_diagram", new and vote["categories"]["new_shape"]),
                    ("first_unanswered", new and vote["categories"]["no_column"]),
                    ("first_changes_default", new and vote["controls"]["cached"] != vote["expected"])):
                if include:
                    key = field+"_"+vote["status"]
                    self.groups[key].add(event)
                    self.counts[key] += 1
                    self.first.setdefault(key, vote)
        self.past.update(current)


def play(submit, proof, game, stage, index, known, folder, seal, bundle, cost):
    path = folder/(game+".jsonl.gz")
    require(not bundle or not path.exists(), "already opened or incomplete game")
    sdk = PublicSDK(bundle, folder/(game+".sdk")) if bundle else None
    native = Production(submit, proof["teachers"])
    controls = Controls(known)
    audit = Ledger()
    previous = [0, -1, -1]
    menu = Counter()
    group = None
    method = proof["source"]["id"]
    end = None
    with Exchange(path, sdk, game) as channel:
        opening = dict(identity=seal, stage=stage, slot=index, generator=method, through=proof["through"])
        raw = channel.step(0, previous, opening)
        event = "opening/"+digest((opening, raw))
        started = perf_counter_ns()
        ready = native.start(game, seal, proof["through"], event, raw)
        cost["open_ns"] += perf_counter_ns()-started
        require(ready["source"] == proof["source"], "wrong program in clean store")
        channel.close_step(0, ready)
        for step in range(1, LIMIT+1):
            if raw["state"] != "NOT_FINISHED":
                end = raw["state"]
                break
            decision = agenda(method, game, step, previous, raw["frame"][-1], raw["available_actions"],
                              controls.known | controls.history)
            cmd = decision["selected"]
            menu.update(row.get("skipped", "seen" if row.get("known") else "fresh")
                        for row in decision["proposals"])
            if not cmd:
                end = "insufficient_menu"
                break
            started = perf_counter_ns()
            issue = native.offer(cmd)
            cost["issue_ns"] += perf_counter_ns()-started
            started = perf_counter_ns()
            rivals = controls.offer(native, issue)
            cost["direct_ns"] += perf_counter_ns()-started
            require(rivals["context"] == digest((raw["frame"][-1], cmd)), "wrong comparator context")
            packet = dict(menu=decision, issue=issue, controls=rivals)
            raw = channel.step(step, cmd, packet)
            event = "measurement/"+digest([event, step, digest(packet), raw])
            group = origin(native.prior, raw, cmd, previous, group, event)
            started = perf_counter_ns()
            closed = native.pay(event, group, raw)
            cost["settle_ns"] += perf_counter_ns()-started
            started = perf_counter_ns()
            votes = controls.settle(native, closed)
            audit.record(issue["plan"]["fibre"]["calls"], votes, controls.children)
            cost["direct_settle_ns"] += perf_counter_ns()-started
            channel.close_step(step, closed)
            previous = cmd
            end = closed["boundary"] if closed["boundary"] != "continuous" else (
                raw["state"] if raw["state"] != "NOT_FINISHED"
                else stop(step, controls.counts["retained"], audit.returns))
            if end:
                break
        require(end and channel.index == controls.counts["commands"]+1, "unclosed action or budget")
        started = perf_counter_ns()
        withdrawal = native.close()
        cost["rebuild_cut_ns"] += perf_counter_ns()-started
        result = controls.report()
        result["counts"].update(audit.counts)
        result["first"].update(audit.first)
        result["independent"] = {key: len(events) for key, events in audit.groups.items()}
        result["independent"]["after_binary"] = len(audit.returns)
    return dict(result, termination=end, menu=menu, state=raw["state"], level=raw["levels_completed"],
                wire=file_digest(path), withdrawal=withdrawal)


def build():
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()
    require(not git("status", "--porcelain"), "need a clean sealed checkout")
    return dict(commit=git("rev-parse", "HEAD"), source=learning_source_digest(ROOT),
                script=file_digest(Path(__file__)), pins=file_digest(PINS),
                versions={p: version(p) for p in ("arc-agi", "arcengine")})


def authority(mode, bundle, seal):
    require(mode in ("inspect", "develop", "validate", "review_develop", "review_validate")
            and bool(bundle) == (mode in ("develop", "validate"))
            and bool(seal) == (mode != "inspect"), "unauthorized SDK or missing precommitment")


def run(mode, prior, output, bundle=None, seal=None):
    authority(mode, bundle, seal)
    preparing = mode == "inspect"
    signed = build()
    if bundle:
        verify_bundle(bundle, roster()[0])
    proof = seed()
    split = enrollment(proof["source"]["id"])
    known = previous_contexts(prior, split)
    identity = dict(build=signed, enrollment=split, inputs=PRIOR, teacher_record=SEED,
                    method=proof["source"], opening=proof["through"], earlier=IDENTITY,
                    window=WINDOW, limit=LIMIT, independent_further_uses=RETURNS,
                    questions="ordinary-distinct-prioritize-fresh-screen-command-by-digest",
                    protocol=8, phase_region_version=1, phase_projection_version=1,
                    fibre_invention_version=1, authority=False,
                    known={g: dict(digest=digest(sorted(v)), size=len(v)) for g, v in known.items()})
    if preparing:
        output.mkdir()
    token = bind(output/"identity.json", identity, preparing)
    print("identity", token, split, flush=True)
    if preparing:
        return
    require(seal == token and build() == signed, "wrong sealed executable")
    stage = mode.removeprefix("review_")
    if stage == "validate":
        previous = json.loads((output/"review_develop"/"verified.json").read_bytes())
        require(previous == dict(identity=token, report=file_digest(output/"develop.json")),
                "unverified development trajectory")
    games = split[stage]
    results = {}
    logs = output/mode
    logs.mkdir()
    cost = Counter()
    with worker(logs) as submit:
        for index, game in enumerate(games):
            body = play(submit, proof, game, stage, index, known[game], output, token, bundle, cost)
            bind(output/(game+".json"), body, bool(bundle))
            results[game] = body
            print(game, body["termination"], {k: body["counts"][k] for k in
                  ("commands", "unseen_inputs", "retained", "independent", "supported", "refuted",
                   "structural", "binary_revisions", "first_pair_supported", "first_pair_refuted")}, flush=True)
    require(build() == signed and file_digest(output/"identity.json") == token and seed() == proof
            and known == previous_contexts(prior, split), "changed history or code")
    (logs/"processing-time.json").write_text(encode(cost)+"\n")
    report = dict(identity=token, stage=stage, authority=False,
                  games={g: file_digest(output/(g+".json")) for g in games}, **census(results))
    sha = bind(output/(stage+".json"), report, bool(bundle))
    if not bundle:
        bind(logs/"verified.json", dict(identity=token, report=sha), True)
    print("report", sha, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode")
    parser.add_argument("prior", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--seal")
    run(**vars(parser.parse_args()))
