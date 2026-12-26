"""Read-only differential of a real, frozen transfer route on a selected clean Julia/GAP build."""
from pathlib import Path
import json
from hashlib import sha256
import subprocess
import sys
from time import time_ns

if __name__ == "__main__":
    root = Path.cwd().resolve()
    sys.path[:0] = [str(root/"python/src"), str(root/"scripts"), str(root)]

from scripts.v14_public_prefix import ordered_event_paths, public_blob, read_public_file
from scripts.v21_capture_identity import file_digest
from scripts.v21_collect import save
from tddesc_tools.resource_watch import watch_resources
from tddesc_tools.run import julia_command, julia_environment, runtime_paths
from tests.bench.v22_transfer_audit import digest, require
from tests.bench.v22_transfer_receipts import audit_target, signed


def composition(ticket, trace):
    forecast = ticket["forecast"]
    extra = set(map(tuple, ticket["transport"]["extra"]))
    writes = {tuple(e[1:]) for e in forecast["edits"] if e[0] == 0}
    require(extra <= writes, "uncommitted additions")
    programs = trace["programs"]
    registration = ticket.get("registration")
    visible = registration if (registration or {}).get("mode") == "visible" else None
    return dict(base=sorted(writes-extra), empty=forecast["expects_empty"], removed=trace["removed"],
                bindings=[dict(status=b["status"], held=b.get("held", [])) for b in programs["bindings"]],
                held=(forecast.get("quotient") or {}).get("held", []), exterior=programs["exterior"] is not None,
                visible={k: visible[k] for k in ("source", "visibility", "shift")} if visible else None,
                axes=[s["axis"] for s in programs["sweeps"]] if visible else [],
                heading={k: programs["heading"][k] for k in ("origin", "step", "output")} if visible else None)


def frozen(decision):
    ticket = decision["adjacent_effect"]
    route = ticket["route"]
    trace = ticket["generation"]
    other = (trace.get("operational") or {}).get("without")
    question = {k: route[k] for k in ("commands", "scores", "target", "changed")}
    question.update(base_owner=decision["task_arbitration"]["choice"]["source"] == "base",
                    coverage=True if ticket["coverage"] is not None else None,
                    primary=composition(ticket, trace), alternate=composition(other, trace) if other else None)
    expected = dict(issued=ticket["transport"], alternate=other["transport"] if other else None)
    return question, expected


def materialize(public, audit, stream):
    expected = []
    files = ordered_event_paths(public)
    for path, row in zip(files, audit["rows"], strict=True):
        event = signed(public, Path("events")/path.name)[0]
        require(event["event_id"] == row["event"], "public prefix changed")
        command = row["command"]
        question = dict(command=command)
        if command[0]:
            decision, code = signed(public, Path("decisions")/(event["command_ref"]+".json"))
            require(row["decision"] == code and event["response_blob"] == row["response"], "changed receipt")
            if decision.get("adjacent_effect"):
                inputs, reference = frozen(decision)
                question.update(inputs)
                expected.append(reference)
        stream.write(json.dumps(question, separators=(",", ":"))+"\n")
        data = json.loads(public_blob(public, event["response_blob"]))
        receipt = dict(event=row["event"], level=data["levels_completed"], frame=data["frame"][-1],
                       continuous=row["valid"])
        stream.write(json.dumps(receipt, separators=(",", ":"))+"\n")
    return expected


def ledger(public, rows):
    # A new observation may arrive while the offline worker is compiling.
    # The original signed segment must remain immutable, byte for byte.
    paths = ["agent.toml", "learning/session.json"]
    paid = signed(public, "learning/session.json")[0].get("paid_check_version") == 1
    for row in rows:
        path = "events/"+row["event"]+".json"
        event = signed(public, path)[0]
        paths.extend((path, "blobs/"+event["response_blob"]))
        name = event["command_ref"]+".json"
        paths.append("commands/"+name)
        if row["command"][0]:
            paths.extend(("decisions/"+name, "checks/"+name))
            if paid:
                paths.append("learning/paid-checks/"+name)
    return [(path, read_public_file(public, path, digest=True)[0]) for path in paths]


def verify_decisions(expected, native):
    require(len(native) == len(expected), "missing comparison")
    for i, (actual, original) in enumerate(zip(native, expected)):
        require(digest(actual) == digest(original), "changed native decision at signed ticket " + str(i+1))


def revision(checkout):
    def git(*args):
        return subprocess.check_output(["git", "-C", checkout, *args], text=True).strip()

    require(not git("status", "--porcelain"), "the comparison build must be clean")
    return git("rev-parse", "HEAD")


def check(public, packet, output, checkout):
    begin = time_ns()
    head = revision(checkout)
    game, arm = packet.stem.rsplit("-", 1)
    checksum = file_digest(packet)
    seal = read_public_file(packet.parent, "seal.json")[0]
    require(json.loads(seal)["packets"][game][arm] == checksum, "packet absent from seal")
    audit = audit_target(public, game, packet, checksum)
    require(arm == audit["arm"], "wrong arm in prior filename")
    require(not output.is_relative_to(public) and not output.is_relative_to(checkout)
            and not output.is_relative_to(packet.parent), "use a separate comparison directory")
    output.mkdir(parents=True, exist_ok=False)
    receipts = ledger(public, audit["rows"])
    save(output/"audit.json", audit)
    save(output/"ledger.json", receipts)
    questions, result = output/"questions.jsonl", output/"recomputed.json"
    with questions.open("x") as stream:
        expected = materialize(public, audit, stream)
    require(expected, "no transfer decisions to compare")
    save(output/"signed.json", expected)
    runtime = runtime_paths(checkout)
    program = Path(__file__).with_suffix(".jl").resolve(strict=True)
    args = julia_command(checkout, runtime, "-O0", "--compiled-modules=existing", str(program), str(packet),
                         checksum, game, str(questions), str(result))
    frozen_input = file_digest(questions)
    registration = dict(checkout=str(checkout), commit=head, target=str(public), arm=arm, source=checksum,
                        start_ns=begin, command=args, program=file_digest(program), checker=file_digest(Path(__file__)),
                        questions=frozen_input, references=digest(expected), audit=digest(audit),
                        ledger=digest(receipts), sealed=sha256(seal).hexdigest())
    save(output/"registration.json", registration)
    with (output/"native.log").open("xb") as log:
        with subprocess.Popen(args, cwd=checkout, env=julia_environment(runtime), stdout=log,
                              stderr=subprocess.STDOUT) as proc:
            with watch_resources(output, proc.pid, "transfer-recheck"):
                require(proc.wait() == 0, "native comparison failed")
    native = json.loads(result.read_bytes())
    verify_decisions(expected, native)
    require(head == revision(checkout) and file_digest(questions) == frozen_input
            and checksum == file_digest(packet) and file_digest(program) == registration["program"]
            and read_public_file(packet.parent, "seal.json")[0] == seal
            and receipts == ledger(public, audit["rows"]) and file_digest(Path(__file__)) == registration["checker"]
            and digest(json.loads((output/"signed.json").read_bytes())) == registration["references"],
            "comparison changed while running")
    report = dict(commit=head, game=game, arm=arm, counts=audit["counts"], providers=audit["providers"],
                  decisions=len(expected), alternatives=sum(t["alternate"] is not None for t in expected),
                  checksum=digest(native), end_ns=time_ns(), start_ns=begin, comparison_only=True)
    save(output/"comparison.json", report)
    return report


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", type=Path)
    parser.add_argument("packet", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(json.dumps(check(args.public.resolve(strict=True), args.packet.resolve(strict=True),
                           args.output.resolve(), root)))
