"""Learn a missing alternative from the actual joint rejection of competitors."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import subprocess

from scripts.v21_capture_identity import file_digest
from scripts.v22_command_regions import signature
from scripts.v22_context_regions import grade, transport
from scripts.v22_context_trials import inspect as review_contexts, source_material
from scripts.v22_operational import digest, require
from scripts.v22_reader_isolation import load
from scripts.v22_sdk_branches import TrialEnvironments, versions
from scripts.v22_whole_evidence import actuals
from scripts.v22_whole_trials import ROOT, charge, compile_plan, native, seal


def ports(question):
    c = question["command"]
    result = set()
    for option in question["options"]:
        start = option["origin"]
        require(c[0] == start[0] == 6 and all(0 <= v < 64 for v in [*start[1:], *c[1:]]) and
                sum(abs(c[k]-start[k]) for k in (1, 2)) == 1, "not a neighboring hypothesis")
        index = 1 if c[1] != start[1] else 2
        result.add((option["id"], c[0], index+1, c[index]-start[index], c[index]))
    return sorted(result)


def repair_region(scope, questions, receipts, *, retired=()):
    options = {tuple(r["command"]): sorted(set(v["id"] for v in r["options"])) for r in questions}
    answers = {tuple(r["command"]): r for r in receipts}
    require(scope and len(options) == len(questions) and all(keys and all(keys) for keys in options.values()),
            "duplicate or missing question")
    require(len(answers) == len(receipts) == len(set(r["event"] for r in receipts)) and
            answers.keys() <= options.keys() and all(r["scope"] == scope and r["event"] and r["answer"]
                                                      for r in receipts), "changed scope or receipt")
    markers = {tuple(r["command"]): ports(r) for r in questions}
    pending = sorted(options.keys()-answers.keys())
    active = set(k for cmd in pending for k in markers[cmd])
    seen = defaultdict(list)
    for cmd, receipt in answers.items():
        if receipt["event"] not in retired:
            for k in markers[cmd]:
                if k in active:
                    seen[k].append(receipt)
    claims = []
    for cmd in pending:
        proofs = []
        for marker in markers[cmd]:
            group = seen.get(marker, [])
            outcomes = {r["answer"] for r in group}
            triggers = sorted(r["event"] for r in group if len(options[tuple(r["command"])]) > 1 and
                              r["answer"] not in options[tuple(r["command"])])
            if len(group) >= 2 and triggers and len(outcomes) == 1:
                proofs.append(dict(port=list(marker), answer=next(iter(outcomes)),
                                   events=sorted(r["event"] for r in group), triggers=triggers))
        outcomes = {r["answer"] for r in proofs}
        if len(outcomes) != 1 or next(iter(outcomes)) in options[cmd]:
            continue
        value = next(iter(outcomes))
        claims.append(dict(id=digest([scope, cmd, options[cmd], value, proofs]), command=list(cmd),
                           prior=options[cmd], answer=value, proofs=proofs))
    return dict(claims=claims, active=len(seen), conflicts=sum(len({r["answer"] for r in g}) > 1 for g in seen.values()),
                asked=len(options), paid=len(answers), retracted=sum(r["event"] in retired for r in receipts))


def discover(training, request):
    require(set(training) == {"panel", "catalog"} and set(request) ==
            {"frame", "following", "before", "after"}, "unannounced fields")
    panel, catalog = training["panel"], training["catalog"]
    scope = digest(request["frame"])
    require(catalog["before"] == scope and request["frame"] == panel["frame"], "incompatible prefix")
    targets = [dict(command=r["command"], options=[r]) for r in catalog["proposals"] if r["kind"] == "neighbor"]
    questions = [dict(command=q["command"], options=[dict(id=z["program"],
                 origin=catalog["commands"][z["witness"][0]-1]) for z in q["options"]])
                 for q in targets+catalog["disputed"]]
    unresolved = set(tuple(q["command"]) for q in questions)
    bank, admissions = {}, []
    for arm in panel["arms"]:
        if tuple(arm["command"]) not in unresolved:
            continue
        end, phases = signature(panel["frame"], arm["frames"])
        ident = digest([scope, end, phases])
        bank[ident] = dict(id=ident, endpoint=end, windows=phases)
        admissions.append(dict(scope=scope, command=arm["command"], event=digest([scope, arm]), answer=ident))
    proof = repair_region(scope, questions, admissions)
    current = [bank[i] for i in sorted({r["answer"] for r in proof["claims"]})]
    advanced = [transport(request["frame"], request["following"], request["before"], request["after"], r)
                for r in current]
    challenges = []
    for event in sorted({e for r in proof["claims"] for p in r["proofs"] for e in p["events"]}):
        withdrawn = repair_region(scope, questions, admissions, retired=[event])
        challenges.append(dict(event=event, retained=[r["id"] for r in withdrawn["claims"]]))
    return dict(proof=proof, current=current, advanced=advanced, admissions=admissions, challenges=challenges)


def assess(frame, original, regenerated, claims, observations):
    proposals = {tuple(r["command"]): r for r in claims}
    old, new = [{e["id"]: e for e in bank} for bank in (original, regenerated)]
    require(list(proposals) == list(observations), "different held commands")
    counts = Counter(paid=0, unknown=0, disputed=0, supported=0, endpoint=0, errors=0, solved=0, lost=0)
    uses = []
    for c, row in proposals.items():
        frames = observations[c]
        if not frames:
            counts.update(unknown=1)
            continue
        answer = grade(frame, new[row["answer"]], frames)
        alternatives = [grade(frame, old[v], frames) for v in row["prior"]]
        success = any(r["window"] for r in alternatives)
        counts.update(paid=1, disputed=len(alternatives) > 1, supported=answer["window"], endpoint=answer["endpoint"],
                      errors=answer["errors"], solved=answer["window"] and not success, lost=success and not answer["window"])
        uses.append(dict(id=row["id"], command=row["command"], answer=answer, alternatives=alternatives,
                         observed=digest(frames)))
    return dict(counts=dict(counts), uses=uses)


def verify_ancestor(contexts, ancestor, header):
    # The prior summary uses "later" for the settlement. Prefix hashes
    # are frozen before either receipt in the original intent and decision.
    intent = load(contexts, "intent")
    bound = load(contexts, "decisions")
    require(all(intent[k] == v for k, v in header.items()) and
            all(ancestor[k] == v for k, v in header.items() if k != "later") and
            bound["contexts"] == [header["prefix"], header["later"]] and
            bound["intent"] == file_digest(contexts/"intent.json") and
            ancestor["decisions"] == file_digest(contexts/"decisions.json") and
            bound["files"] == ancestor["files"] and
            all(ancestor["files"][k] == file_digest(contexts/(k+".json")) for k in ("issued", "request", "training")),
            "different ancestral issuance")


def collect(source, previous, certificate, cases, contexts, out, compiler, sdk):
    fresh = compiler is not None
    require(fresh == (sdk is not None), "incomplete run")
    header, prefix, later, _, _, _, _ = source_material(source, previous, certificate, cases)
    ancestor, earlier = load(contexts, "summary"), load(contexts, "issued")
    verify_ancestor(contexts, ancestor, header)
    received = actuals(contexts/"prior", header["game"], prefix)
    req = load(contexts, "request")
    arms = [dict(command=list(c), frames=frames) for c, frames in received.items() if frames]
    study = dict(panel=dict(frame=req["frame"], arms=arms), catalog=earlier["current"])
    problem = dict(frame=req["frame"], following=req["following"], before=earlier["before"], after=earlier["after"])
    revision = (subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
                if fresh else load(out, "intent")["generator"])
    intent = dict(**header, generator=revision, ordinary_credit=False, authority=False, sdk=versions(),
                  ancestor=file_digest(contexts/"summary.json"))
    stamp = seal(out/"intent.json", intent, fresh)
    plan, files = compile_plan(out, compiler, study, problem, generate=discover)
    claims = plan["proof"]["claims"]
    commands = [r["command"] for r in claims]
    previously = set(received) | set(map(tuple, earlier["current"]["commands"])) | set(map(tuple, req["exclude"]))
    require(commands and previously.isdisjoint(map(tuple, commands)), "no unseen corrected command")
    bound = seal(out/"decisions.json", dict(intent=stamp, files=files, commands=commands), fresh)
    closed = ancestor["later"]["paid"]["end"]
    result = dict(**intent, contexts=[header["prefix"], header["later"]], decisions=bound,
                  files=files, proof=plan["proof"], withdrawals=plan["challenges"])
    for name, opening, frame, prior, proposal in (
            ("prior", prefix, req["frame"], earlier["current"]["classes"], plan["current"]),
            ("later", later, req["following"], earlier["advanced"], plan["advanced"])):
        stage = out/name
        if fresh:
            stage.mkdir()
        require(file_digest(out/"decisions.json") == bound and all(file_digest(out/(k+".json")) == v
                for k, v in files.items()), "changed release")
        paid, active, _ = charge(stage, sdk, header["game"], opening, commands,
                                 dict(decisions=bound, prefix=digest(opening)), closed)
        actual = {tuple(c): None for c in commands}
        actual.update({tuple(r["command"]): r["frames"] for r in active})
        result[name] = dict(paid=paid, **assess(frame, prior, proposal, claims, actual))
        closed = paid["end"]
    require(intent["ancestor"] == file_digest(contexts/"summary.json") and
            file_digest(out/"decisions.json") == bound and all(file_digest(out/(k+".json")) == v
            for k, v in files.items()), "replaced evidence")
    seal(out/"summary.json", result, fresh)
    return result


def run(source, previous, certificate, cases, contexts, out):
    from scripts.v22_acceptance import plan, verify_bundle

    games, bundle = plan()
    verify_bundle(bundle, games)
    require(not subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT), "uncommitted trial inputs")
    out.mkdir(parents=True)
    with native(out, program="v22_region_feedback.jl") as worker, TrialEnvironments(bundle, out) as sdk:
        return collect(source, previous, certificate, cases, contexts, out, worker, sdk)


def inspect(source, previous, certificate, cases, contexts, out):
    review_contexts(source, previous, certificate, cases, contexts)
    return collect(source, previous, certificate, cases, contexts, out, None, None)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--previous", required=True, type=Path)
    parser.add_argument("--certificate", required=True, type=Path)
    parser.add_argument("--cases", required=True, type=Path)
    parser.add_argument("--contexts", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--inspect", action="store_true")
    args = parser.parse_args()
    operation = inspect if args.inspect else run
    report = operation(args.source, args.previous, args.certificate, args.cases, args.contexts, args.output)
    print(json.dumps([report[name]["counts"] for name in ("prior", "later")]))
