"""Export a paid public prefix without touching the producer. Never read a live unpaid tail."""
import argparse
from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path
import sys

from scripts.v22_failure_algebra import require
from scripts.v22_meta_kernel import Kernel
from scripts.v22_meta_native import native
from scripts.v22_meta_session import unpack
from scripts.v22_meta_sources import SourceLearning
from scripts.v22_prospective import binding, continuous, decision, event_data


def capture(public, count, sink):
    root = public / "method-observer"
    digest = sha256()
    previous, prior, pending, last = None, None, None, None
    clock, paid = -1, 0
    with (root/"bindings.jsonl").open("rb") as links, (root/"ledger.jsonl").open("rb") as proofs:
        for line in links:
            row = json.loads(line)
            phase, code = row["kind"], row["command"]
            require(row["time_ns"] >= clock, "clock regression")
            clock = row["time_ns"]
            while digest.hexdigest() != row["transcript"]:
                raw = proofs.readline()
                require(raw, "missing signed observer record")
                digest.update(raw)
                entry = json.loads(raw)
                if entry["kind"] != "review":
                    last = entry
            if phase == "issue":
                require(pending is None and row["predecessor"] == previous and
                        last["kind"] == phase and row["step"] == last["step"] == paid+1,
                        "out-of-order issue")
                cmd, eligible, request = decision(public, code, prior, previous, prepared=False)
                sealed = last["record"]
                require(sealed["before"] == sha256(unpack(prior["frame"][-1])[1]).hexdigest() and
                        tuple(sealed["command"]) == cmd and row["request"] == request,
                        "wrong prepared request")
                pending = dict(kind="issue", step=row["step"], command=cmd, prior=previous,
                               transcript=row["transcript"], original=sealed.get("recommendation"))
                continue
            event, data = event_data(public, row["event"])
            require(event["before_ref"] == previous and event["command_ref"] == code, "event gap")
            if phase == "receipt":
                require(pending and row["step"] == pending["step"] == last["step"] and
                        last["kind"] == phase and event["request_sha256"] == request and
                        binding(event["action"]) == cmd, "unbound payment")
                result = last["record"]
                aligned = continuous(prior, event, data, eligible)
                require((result["status"] != "boundary") == aligned, "boundary changed")
                if aligned:
                    require(result["outcome"] == sha256(unpack(data["frame"][-1])[1]).hexdigest(),
                            "wrong outcome")
                sink.write((json.dumps(pending) + "\n").encode())
                pending = None
                paid += 1
            else:
                require(phase == "reset" and not pending and event["action"]["id"] == 0,
                        "unexpected reset")
                aligned = False
            previous, prior = row["event"], data
            record = dict(kind=phase, step=row["step"], event=previous, aligned=aligned,
                          menu=data["available_actions"], frames=data["frame"], transcript=row["transcript"])
            sink.write((json.dumps(record, separators=(",", ":")) + "\n").encode())
            if paid == count:
                return
    raise ValueError("not enough paid receipts")


def study(stream, gate):
    seen = Counter()
    chain = sha256()
    examples = {}
    kernel, ticket, preceding, readers = None, None, None, ()
    for raw in stream:
        row = json.loads(raw)
        chain.update(raw)
        if row["kind"] == "issue":
            require(kernel is not None and ticket is None and row["step"] == seen["issued"]+1 and
                    row["prior"] == preceding,
                    "wrong source prefix")
            ticket = kernel.ask(tuple(row["command"]))
            if ticket.command[0] != 7:
                proposals = [reader.issue(ticket) for reader in readers]
                require(json.dumps(proposals[0].seal(), sort_keys=True) ==
                        json.dumps(row["original"], sort_keys=True), "different original method")
                seen["original_seals"] += 1
            seen["issued"] += 1
            continue
        frames = tuple(unpack(frame)[1] for frame in row["frames"])
        aligned = row["aligned"]
        if row["kind"] == "receipt":
            require(ticket is not None and row["step"] == seen["issued"], "missing issue")
            actual = frames[-1] if aligned else None
            result = kernel.pay(ticket, actual, windows=frames if aligned else ())
            seen["paid"] += 1
            if ticket.command[0] != 7:
                for version, reader, forecast in zip(("fixed", "extended"), readers, proposals, strict=True):
                    frozen = reader.revisions.pending
                    authorities = []
                    if frozen.refined != frozen.withdrawn:
                        for t in frozen.tests:
                            if not t.permission or t.candidate != frozen.refined:
                                continue
                            claim = reader.revisions.by_command[ticket.command][t.key].claim
                            for guard in claim.conditions:
                                if ((guard.fields, guard.validation) == t.permission and guard.holds(frozen.facts)
                                        and not guard.insufficient):
                                    require(guard.trained < guard.validation < ticket.event,
                                            "unverified or premature refinement")
                                    authorities.append(dict(rule=t.key, roots=t.roots, refuted=claim.refuted,
                                                            trained=guard.trained, fields=guard.fields,
                                                            deletion=guard.deletion, verified=guard.validation))
                    verdict = reader.settle(forecast, actual, result.get("novel", False),
                                            windows=frames if aligned else (),
                                            problem=kernel.problem if version == "extended" else None)
                    if not aligned:
                        continue
                    comparison = verdict["revision"]
                    for name in ("unchanged", "withdrawn", "refined"):
                        seen[version + "/" + name] += int(comparison[name])
                    if forecast.use and forecast.answer != actual == ticket.answer:
                        examples.setdefault(version + "/first_loss", dict(
                            step=row["step"], command=ticket.command, event=ticket.event,
                            source=forecast.seal(), actual=result["outcome"], after_payment=comparison))
                    if frozen.refined != frozen.withdrawn:
                        seen[version + "/different"] += 1
                        require(authorities, "unauthorized conditional prediction")
                        examples.setdefault(version + "/revalidated", dict(
                            step=row["step"], command=ticket.command, event=ticket.event,
                            support=authorities, after_payment=comparison))
            seen["aligned"] += int(aligned)
            ticket = None
        else:
            require(row["kind"] == "reset" and not aligned and ticket is None, "unpaid reset")
        if not aligned:
            shape, image = unpack(row["frames"][-1])
            kernel = Kernel(shape, image, gate.factor, paired=True)
            readers = [SourceLearning(kernel.grid, gate.factor, refine=True, compile_reads=enabled)
                       for enabled in (False, True)]
        preceding = row["event"]
    require(ticket is None and seen["paid"] == seen["issued"] > 0, "missing public payment")
    return dict(counts=seen, examples=examples, sha256=chain.hexdigest())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="operation", required=True)
    archive = modes.add_parser("capture")
    archive.add_argument("public", type=Path)
    archive.add_argument("count", type=int)
    check = modes.add_parser("study")
    check.add_argument("input", type=Path)
    check.add_argument("gap", type=Path)
    args = parser.parse_args()
    if args.operation == "capture":
        with gzip.GzipFile(fileobj=sys.stdout.buffer, mode="wb", mtime=0) as stream:
            capture(args.public, args.count, stream)
    else:
        with native(args.gap) as gate, gzip.open(args.input) as signed:
            print(json.dumps(dict(**study(signed, gate), native=gate.report()), sort_keys=True))


if __name__ == "__main__":
    main()
