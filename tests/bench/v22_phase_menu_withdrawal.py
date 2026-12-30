"""Rebuild the three signed histories and revoke projections before revealing each original response."""
import argparse
from collections import Counter
from contextlib import contextmanager
import gzip
import json
from pathlib import Path
import subprocess

import numpy as np

from scripts.v21_capture_identity import ROOT, file_digest
from scripts.v22_generated_reads import Prefix, original
from scripts.v22_operational import digest, require
from scripts.v22_phase_projection import audit_projection, projection, settle_projection
from scripts.v22_phase_regions import audit_region
from scripts.v22_phase_trials import Log, event_key
from tests.bench.v22_phase_menu_review import STUDY, STAMP
from tests.bench.v21_unseen_protocol import RESET

STUDY_RESULT = STUDY.with_name("29-menu-study.json")
RESULT_STAMP = "8db09e986a5d92ef751fdb6e1df261a32ae649b6bc63310be14207ca90d73566"


def suffix(prefix, original_plan, source, plan):
    missing = original_plan["reads"].index(source)
    if missing == len(prefix.samples):
        require(plan is None, "used removed current frame")
        return None
    valid = original_plan["reads"][missing+1:]
    require(plan and plan["reads"] == valid and plan["anchor"] == valid[0] and source not in valid and
            plan["seal"] == digest({k: v for k, v in plan.items() if k != "seal"}) and
            all(plan[k] == original_plan[k] for k in ("image", "extent", "version", "command", "before")),
            "rebound across an invalid source")
    restored = Prefix(prefix.samples[missing+1:], prefix.current.reshape(plan["extent"]), prefix.command)
    restored.verify_rows(plan, Counter())
    audit_region(restored, plan, (), strict=True)
    return audit_projection(restored, plan, (), strict=True)


def prepare(prefix, issue, trial):
    actual = audit_projection(prefix, issue, (), strict=True)
    audience = [] if actual is None else list(zip(actual["phases"], actual["ticket"]["rows"], strict=True))
    changed = [i for i, (old, new) in enumerate(audience, 1)
               if new["value"] is not None and any(v != old["value"] for v in new["value"])]
    if not changed:
        require(trial is None, "spurious projection challenge")
        return None
    require(trial and trial["changed"] == changed and trial["restored"] == issue["seal"],
            "missing changed member or failed reconstruction")
    targets = [audience[i-1] for i in changed]
    ids = sorted({new["program"] for _, new in targets})
    arms = [[p] for p in ids]+([ids] if len(ids) > 1 else [])
    require([r["refs"] for r in trial["programs"]] == arms, "incomplete program withdrawal")
    programs = []
    for row in trial["programs"]:
        replacement = projection(prefix, issue, row["refs"])
        body = {k: v for k, v in issue.items() if k != "seal"}
        body["phase_projection"] = replacement
        require(digest(replacement) == digest(row["phase_projection"]) and digest(body) == row["seal"],
                "fallback changed an earlier obligation")
        ticket = audit_projection(prefix, body, row["refs"], strict=True)
        programs.append((row["refs"], ticket))
    active = sorted({i for _, new in targets for i in new["active"]})
    require([r["source"] for r in trial["sources"]] == [issue["reads"][i] for i in active],
            "missing observed program input")
    sources = []
    for r in trial["sources"]:
        reader = suffix(prefix, issue, r["source"], r["plan"])
        sources.append((r["source"], reader, r["plan"]))
    return dict(actual=actual, programs=programs, sources=sources, targets=targets)


def replacements(targets, reader):
    def key(row):
        return row["phase"], tuple(map(tuple, row["members"]))

    groups = {} if reader is None else {key(r): (r, q) for r, q in
                                       zip(reader["phases"], reader["ticket"]["rows"], strict=True)}
    outcome = {}
    for old, changed in targets:
        if key(old) not in groups:
            sites = set(map(tuple, old["members"]))
            covered = {site for (phase, members) in groups if phase == old["phase"] for site in members
                       if site in sites}
            outcome[changed["program"]] = dict(status="unissued", covered=len(covered))
            continue
        r, q = groups[key(old)]
        value = q["value"] if q["value"] is not None else [r["value"]]*len(r["members"])
        status = ("same" if value == changed["value"] else "prior" if value == [old["value"]]*len(old["members"])
                  else "different")
        outcome[changed["program"]] = dict(status=status, program=q["program"], fallback=q["value"] is None,
                                            value=value, active=[reader["reads"][k] for k in q["active"]],
                                            base_value=r["value"], original=r["sources"])
    return outcome


def settle(arms, actual, reply, sample):
    if arms is None:
        require(reply is None, "unissued removal was settled")
        return None
    if sample is None:
        require(reply == dict(boundary=actual["status"]), "boundary promoted to settled")
        return reply
    require(reply and reply["restored"] == digest(actual) and
            len(reply["programs"]) == len(arms["programs"]) and len(reply["sources"]) == len(arms["sources"]),
            "reconstruction or retraction lost a receipt")
    old = settle_projection(arms["actual"], sample)
    require(digest(old) == digest(actual["phase_projection"]), "wrong original settlement")
    result = dict(revoked=old["id"], programs=[], sources=[], targets=[])
    width = arms["actual"]["width"]
    for request, new in arms["targets"]:
        t = request["phase"]
        observation = ([int(sample.windows[t-1][y*width+x]) for x, y in request["members"]]
                       if t <= len(sample.windows) else None)
        result["targets"].append(dict(program=new["program"], old_id=request["id"], phase=t,
                                      members=request["members"], original=[request["value"]]*len(request["members"]),
                                      projected=new["value"], actual=observation,
                                      active=[arms["actual"]["reads"][k] for k in new["active"]]))
    for row, (refs, ticket) in zip(reply["programs"], arms["programs"], strict=True):
        expected = settle_projection(ticket, sample)
        require(digest(row) == digest(dict(revoked=old["id"], refs=refs, payment=expected)),
                "charged a retired projection")
        current = expected["cells"]["candidate"]
        previous = old["cells"]["candidate"]
        result["programs"].append(dict(refs=refs, rebound=expected["id"],
                                       lost_fixed=previous["wrong_right"]-current["wrong_right"],
                                       lost_errors=previous["right_wrong"]-current["right_wrong"],
                                       unknown=current["unknown"]))
    for row, (source, ticket, plan) in zip(reply["sources"], arms["sources"], strict=True):
        expected = settle_projection(ticket, sample) if ticket is not None else None
        require(digest(row) == digest(dict(revoked=old["id"], source=source, payment=expected)),
                "paid a source beyond the retained suffix")
        result["sources"].append(dict(source=source, status="no_current" if plan is None else "reissued",
                                      retained=len(plan["reads"])-1 if plan is not None else 0,
                                      direct=sorted(r["program"] for r in result["targets"] if source in r["active"]),
                                      choices=replacements(arms["targets"], ticket)))
    return result


@contextmanager
def stream(output, inspect, *, program=None):
    trace = output/"responses.jsonl.gz"
    if inspect:
        with gzip.open(trace, "rb") as records:
            def replay(**message):
                record = json.loads(records.readline())
                require(record["request"] == digest(message), "changed native request order")
                return record["reply"]
            yield replay
            require(not records.read(1), "surplus native receipt")
        return
    from tddesc_tools.run import julia_command, julia_environment, runtime_paths
    rt = runtime_paths(ROOT)
    program = program or Path(__file__).with_suffix(".jl")
    cmd = julia_command(ROOT, rt, "-O0", "--compiled-modules=existing", str(program))
    output.mkdir()
    with (output/"native.log").open("x") as log, trace.open("xb") as recorded, \
            gzip.GzipFile(filename="", fileobj=recorded, mode="wb", compresslevel=3, mtime=0) as records, \
            subprocess.Popen(cmd, cwd=ROOT, env=julia_environment(rt), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=log, text=True) as proc:
        def native(**message):
            proc.stdin.write(json.dumps(message, separators=(",", ":"))+"\n")
            proc.stdin.flush()
            for line in proc.stdout:
                if line.startswith("PHASE "):
                    reply = json.loads(line[6:])
                    records.write(json.dumps(dict(request=digest(message), reply=reply),
                                             sort_keys=True, separators=(",", ":")).encode()+b"\n")
                    records.flush()
                    return reply
                log.write(line)
            raise ValueError("missing native withdrawal answer")
        with proc.stdin:
            yield native
        require(proc.wait() == 0, "failed native withdrawal")


def run_case(root, case, worker):
    trace = root/(case["game"].split("-")[0]+"-r01")/"paid.jsonl.gz"
    require(file_digest(trace) == case["trace"], "different experiment")
    records, samples, observed = [], [], {}
    n = case["menu"]["attempted"]
    with gzip.open(trace, "rb") as raw:
        log = Log(raw, case["intent"], False)
        require(log.issue(0, RESET) is None, "unexpected reset prediction")
        before = log.link
        prior = log.record(0, "reply")
        ref = event_key(before, 0, prior)
        require(worker(op="open", event=ref, visible=prior)["anchor"] == log.record(0, "settled")["anchor"] == ref,
                "wrong initial observation")
        for i in range(1, n+1):
            cmd = log.record(i, "menu")["proposal"]["command"]
            issue = log.issue(i, cmd)["generated_reads"]
            issued = worker(op="issue", step=i, command=cmd)
            require(issued["step"] == i and issued["seal"] == issue["seal"] and issue["before"] == ref,
                    "failed to reissue the original pre-action plan")
            frame = np.asarray(prior["frame"][-1], dtype=np.uint8)
            prefix = Prefix(samples, frame, cmd)
            challenge = prepare(prefix, issue, issued["challenge"])
            # No observation is read or sent before all reissues are validated.
            current = log.link
            visible = log.record(i, "reply")
            event = event_key(current, i, visible)
            receipt = worker(op="reply", step=i, event=event, visible=visible)
            recorded = log.record(i, "settled")["check"]["generated_reads"]
            require(receipt["step"] == i and recorded["event"] == event and receipt["paid"] == digest(recorded),
                    "different native receipt")
            sample = None
            if recorded["status"] == "settled":
                sample = original(dict(event_id=event, before_ref=ref), cmd, frame.ravel(),
                                  [np.asarray(f, dtype=np.uint8).ravel() for f in visible["frame"]])
                samples.append(sample)
            else:
                samples.clear()
            outcome = settle(challenge, recorded, receipt["challenge"], sample)
            if outcome is not None:
                for removal in outcome.get("sources", ()):
                    removal["source_step"] = observed[removal["source"]]
                    for alternative in removal["choices"].values():
                        if alternative["status"] != "unissued":
                            supporting = alternative["original" if alternative["fallback"] else "active"]
                            steps = [observed[e] for e in supporting]
                            require(steps and all(removal["source_step"]+1 < k < i for k in steps),
                                    "rebound across a withdrawn predecessor")
                            alternative["supporting_steps"] = steps
                records.append(dict(step=i, before=ref, event=event, seal=issue["seal"], **outcome))
            observed[event] = i
            ref, prior = event, visible
        require(worker(op="finish", steps=n) == dict(steps=n, last=ref) and log.finish() == case["chain"],
                "incomplete paid history")
    require(file_digest(trace) == case["trace"] and
            [r["step"] for r in records] == [r["step"] for r in case["observations"]["by_step"]],
            "underreported changed requests")
    return dict(game=case["game"], trace=case["trace"], reviewed=n, records=records)


def run(root, output, *, inspect=False):
    require(file_digest(STUDY_RESULT) == RESULT_STAMP and file_digest(STUDY) == STAMP, "changed original study")
    enrollment = json.loads(STUDY_RESULT.read_bytes())
    require(enrollment["protocol"] == STAMP and enrollment["ordinary_credit"] is False, "wrong study scope")
    with stream(output, inspect) as worker:
        cases = [run_case(root, row, worker) for row in enrollment["cases"]]
        require(worker(op="done") == dict(games=len(cases)), "incomplete native response")
    report = dict(study=RESULT_STAMP, trace=file_digest(output/"responses.jsonl.gz"), cases=cases)
    file = output/"result.json"
    if not inspect:
        with file.open("x") as target:
            json.dump(report, target, ensure_ascii=False, indent=2, sort_keys=True)
            target.write("\n")
    require(digest(report) == digest(json.loads(file.read_bytes())), "changed native result")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--inspect", action="store_true")
    args = parser.parse_args()
    result = run(args.root, args.output, inspect=args.inspect)
    for row in result["cases"]:
        print(row["game"], row["reviewed"], [record["step"] for record in row["records"]])
