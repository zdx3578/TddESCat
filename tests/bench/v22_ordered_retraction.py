"""Native replay of one signed historical source with four one-root removals."""
import argparse
import gzip
import json
from pathlib import Path
import subprocess

from scripts.v21_capture_identity import ROOT, file_digest
from scripts.v22_finite_capabilities import FiniteAudit
from scripts.v22_generated_methods import MethodReview
from scripts.v22_generated_reads import GeneratedReadAudit
from scripts.v22_method_clients import clients
from scripts.v22_operational import digest, require
from scripts.v22_phase_contract import verify_version
from scripts.v22_revision_study import public_fields, verify_tickets
from tests.bench.v14_computation_process import digest as typed_digest
from tests.bench.v21_common_online import classify
from tests.bench.v22_gain_tasks import population
from tests.bench.v22_task_cut import archive
from tddesc_tools.run import julia_command, julia_environment, runtime_paths


def branches(live, actions, replies, plan, paid):
    require(len(actions) == len(replies) == 4, "missing order retraction")
    active, = plan["ordered"]["choices"]
    trial = live.ordered.active[active["request"]]
    blocked = live.ordered.requests[active["request"]]
    original_trial = trial["trial"]
    source = trial["claim"]["generator"]
    selected, = [c for c in paid["ordered"]["results"] if c["id"] == active["id"]]
    examples = [next(w for w in live.ordered.witnesses if w["scope"] == scope)
                for scope in trial["method"]["sources"]]
    evidence = [w["test"] for w in examples]
    roles = [w["purpose"] for w in examples]+[blocked["purpose"]]
    roots = dict(parent=blocked["parent"], source=evidence[1], failure=blocked["event"], test=trial["proof"]["event"])
    require(trial["id"] == selected["id"] and trial["paid"] and trial["proof"]["at"] < 2*plan["sequence"]
            and all(e in x["roots"] for e, x in zip(evidence, examples, strict=True)), "missing order evidence")
    report = []
    for issued, reply, role in zip(actions, replies, ("parent", "source", "failure", "test"), strict=True):
        require(issued["kind"] == reply["kind"] == role and issued["root"] == reply["root"]
                and issued["original"] == selected["id"] and issued["request"] == active["request"]
                and issued["trial"] == original_trial and issued["generator"] == source
                and issued["roles"] == roles and len(set(roles)) == 3 and issued["evidence"] == evidence
                and issued["root"] == roots[role] and reply["original_retired"] is True,
                "wrong order removal")
        prior = issued["ordered"]
        post = reply["ordered"]
        require(not prior["choices"], "withheld order program still used")
        if role == "test":
            probe, = prior["probes"]
            item, = post["results"]
            require(probe["id"] == item["id"] == original_trial and item["probe"]
                    and probe["expected"] == item["expected"] == selected["expected"]
                    and item["actual"] == selected["actual"] and selected["status"] == item["status"],
                    "wrong demoted program or result")
            if item["status"] == "supported":
                grant, = post["authorized"]
                expected = dict(trial=original_trial, before=plan["before"], event=paid["event"],
                                group=paid["group"], at=2*plan["sequence"]+1)
                require(grant == dict(expected, id="order-reader/"+typed_digest(expected))
                        and grant["id"] != selected["id"] and issued["root"] != grant["event"],
                        "invalid replacement grant")
            else:
                require(not post["authorized"], "admitted unsupported projection")
        else:
            require(not prior["probes"] and not post["results"] and not post["authorized"],
                    "ancestor erasure did not remove the affected program")
        report.append(dict(issue=issued, reply=reply))
    return report


def run_case(directory, game, output):
    frozen = json.loads((directory/"frozen.json").read_bytes())
    verify_version(frozen, True)
    verify_version(frozen, True, field="phase_projection_version")
    verify_version(frozen, True, field="phase_availability_version")
    report = json.loads((directory/"report.json").read_bytes())
    pins = {p: file_digest(p) for p in (directory/"frozen.json", directory/"review.jsonl.gz",
                                       directory/"report.json", directory/"lineages.json")}
    require(report["seal"] == pins[directory/"frozen.json"] and report["trace"] == pins[directory/"review.jsonl.gz"]
            and report["lineages"] == pins[directory/"lineages.json"]
            and frozen["captures"] == population()["captures"], "different registered historical material")
    output.mkdir()
    source = frozen["captures"][game]
    runtime = runtime_paths(ROOT)
    command = julia_command(ROOT, runtime, "-O0", str(Path(__file__).with_suffix(".jl")))
    ledger = MethodReview(7)
    reads, finite = GeneratedReadAudit(strict_regions=True, strict_projection=True), FiniteAudit()
    observations = []
    intervention = None
    prior = previous = None
    with (output/"native.log").open("xb") as log, gzip.open(output/"audit.jsonl.gz", "xt") as trace, \
            gzip.open(directory/"review.jsonl.gz") as records, \
            subprocess.Popen(command, cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=log, env=julia_environment(runtime)) as proc:
        for _ in range(50*sorted(frozen["captures"]).index(game)):
            next(records)
        with proc.stdin as send:
            def submit(request):
                send.write(json.dumps(request, separators=(",", ":")).encode()+b"\n")
                send.flush()
                response = proc.stdout.readline()
                require(response, "missing live order replay")
                return json.loads(response)

            for seq, record in enumerate(archive(game, source)):
                event, cmd = digest((source, seq)), record["action"]
                if not cmd[0]:
                    data = dict(game_id=game, guid=source) | record["response"]
                    reset = submit(dict(op="start", event=event, visible=public_fields(data)))
                    require(reset["ready"] == event, "wrong historical reset")
                    reads.reset()
                else:
                    issue = submit(dict(op="issue", sequence=seq, command=cmd))
                    plan, ticket = issue["plan"], issue["ticket"]
                    image = prior["frame"][-1]
                    require(plan == ledger.forecast(seq, previous, cmd, image,
                            *clients(ticket, previous, cmd, image, bounded=True)), "different pre-action obligation")
                    data = dict(game_id=game, guid=source) | record["response"]
                    closed = submit(dict(op="pay", event=event, visible=public_fields(data)))
                    paid, check = closed["paid"], closed["check"]
                    original = json.loads(next(records))
                    require(event == original["event"] and ticket == original["issue"]["ticket"]
                            and check == original["closed"]["check"], "replacement client or payment")
                    entry = dict(event_id=event, before_ref=previous, sequence=seq, action=ticket["action"])
                    boundary = classify(prior, entry, data)
                    require(boundary == closed["boundary"] == original["closed"]["boundary"],
                            "different historical boundary")
                    verify_tickets(ticket, check, entry, prior, data, boundary, reads, finite)
                    if issue["interventions"]:
                        require(intervention is None, "overlapping order removals")
                        result = branches(ledger, issue["interventions"], closed["interventions"], plan, paid)
                        intervention = dict(sequence=seq, event=event, command=cmd, result=result)
                    ledger.verify(seq, previous, event, event, cmd, image, data["frame"],
                                  boundary == "continuous", plan, paid, ticket, check)
                    observations.append(dict(sequence=seq, event=event, seal=plan["seal"],
                                             ordered=paid["ordered"]))
                    print(json.dumps(dict(issue=issue, closed=closed), separators=(",", ":")), file=trace)
                previous, prior = event, data
        require(not proc.stdout.read() and proc.wait() == 0, "order replay did not finish")
    require(intervention and len(observations) == 50 and all(file_digest(p) == h for p, h in pins.items()),
            "missing controlled comparison or substituted public data")
    result = dict(game=game, source=source, command=command, scope="frozen_historical_intervention",
                  control_authority=False, intervention=intervention, actions=len(observations), events=digest(observations),
                  trace=file_digest(output/"audit.jsonl.gz"), originals={p.name: h for p, h in pins.items()})
    (output/"report.json").write_text(json.dumps(result, sort_keys=True, indent=2)+"\n")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("history", type=Path)
    parser.add_argument("game")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(json.dumps(run_case(args.history, args.game, args.output), sort_keys=True))
