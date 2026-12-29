"""Issue the pinned v7 study from independently sealed commands and actual groups."""
from collections import Counter
from contextlib import contextmanager
import gzip
import json
from pathlib import Path
import subprocess

from scripts.v21_capture_identity import ROOT, file_digest
from scripts.v22_finite_capabilities import FiniteAudit
from scripts.v22_generated_reads import GeneratedReadAudit
from scripts.v22_operational import digest, require
from scripts.v22_revision_study import public_fields, verify_tickets
from tests.bench.v21_common_online import classify
from tests.bench.v22_ordered_archive import MANIFEST, SOURCE, STATUS
from tests.bench.v22_ordered_blind import Blind
from tests.bench.v22_visible_map_effects import old_contexts
from tddesc_tools.run import julia_command, julia_environment, runtime_paths


def encode(row):
    return json.dumps(row, separators=(",", ":"), sort_keys=True, allow_nan=False)


@contextmanager
def native(output):
    runtime = runtime_paths(ROOT)
    command = julia_command(ROOT, runtime, "-O0", str(Path(__file__).with_name("v22_ordered_blind.jl")))
    (output/"launcher.json").write_text(encode(command)+"\n")
    with (output/"native.log").open("xb") as log, subprocess.Popen(
            command, cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=log, env=julia_environment(runtime)) as proc:
        with proc.stdin as send:
            def submit(request):
                send.write(encode(request).encode()+b"\n")
                send.flush()
                line = proc.stdout.readline()
                require(line, "missing native method transaction")
                return json.loads(line)
            yield submit
        require(not proc.stdout.read() and proc.wait() == 0, "unfinished native trial")


class Trial:
    def __init__(self, submit, known):
        self.submit = submit
        self.state = Blind(known)
        self.reads, self.finite = GeneratedReadAudit(strict_regions=True), FiniteAudit()
        self.previous = self.prior = None
        self.sequence = None
        self.groups = Counter()
        self.issued = None

    def start(self, seq, event, response):
        result = self.submit(dict(op="start", sequence=seq, event=event, visible=public_fields(response),
                                  fresh=self.sequence is None))
        require(result["ready"] == event, "unbound opening")
        self.sequence, self.previous, self.prior = seq, event, response
        self.reads.reset()
        self.state.events[event] = seq

    def issue(self, seq, cmd):
        require(not self.issued and seq == self.sequence+1 and cmd[0] in self.prior["available_actions"],
                "unavailable or replaced command")
        issue = self.submit(dict(op="issue", sequence=seq, command=cmd))
        plan, ticket = issue["plan"], issue["ticket"]
        frame = self.prior["frame"][-1]
        recovered, _, _, _ = self.state.predict(seq, self.previous, cmd, frame, ticket)
        require(plan == recovered, "native order issue differs from independent pre-action reconstruction")
        self.issued = issue
        return issue

    def pay(self, event, group, response):
        issue = self.issued
        ticket, plan = issue["ticket"], issue["plan"]
        seq, cmd = plan["sequence"], plan["command"]
        closed = self.submit(dict(op="pay", event=event, group=group, visible=public_fields(response)))
        entry = dict(event_id=event, before_ref=self.previous, sequence=seq, action=ticket["action"])
        boundary = classify(self.prior, entry, response)
        require(boundary == closed["boundary"], "different independent history boundary")
        verify_tickets(ticket, closed["check"], entry, self.prior, response, boundary, self.reads, self.finite)
        args = (seq, self.previous, event, group, cmd, self.prior["frame"][-1], response["frame"],
                boundary == "continuous", ticket, closed["check"])
        self.state.observe(args, (plan, closed["paid"]))
        self.groups["no_group" if not group else "origin" if group == event else "repeat"] += 1
        self.sequence, self.previous, self.prior = seq, event, response
        self.issued = None
        return closed

    def close(self):
        require(not self.issued and self.submit(dict(op="close"))["closed"] == self.previous,
                "incomplete source history")
        return dict(self.state.report(), groups=self.groups)


def data(game, key, response):
    # Retain continuity for independent verification. The native worker
    # sees only the seven public fields and never a source identifier.
    return dict(game_id=game, guid=key, **response)


def replay(submit, source, game, record, output, known):
    path = source/(game+".json.gz")
    require(file_digest(path) == record["records"] and game == record["game"], "substituted source")
    with gzip.open(path, "rb") as stream:
        rows = json.load(stream)
    machine = Trial(submit, known)
    prefix = digest([game])
    opened = 0
    dest = output/(game+".jsonl.gz")
    with gzip.open(dest, "xt", compresslevel=2) as stream:
        for row in rows:
            seq, cmd = row["sequence"], row["command"]
            if not cmd[0]:
                opened += 1
                machine.start(seq, row["event"], data(game, record["records"], row["response"]))
            else:
                issue = machine.issue(seq, cmd)
                stream.write(encode(dict(sequence=seq, issue=issue))+"\n")
                stream.flush()
                # The answer and its actual eligibility become visible here.
                closed = machine.pay(row["event"], row["group"], data(game, record["records"], row["response"]))
                stream.write(encode(dict(sequence=seq, closed=closed))+"\n")
            prefix = digest([prefix, cmd, row["response"]])
    report = machine.close()
    require(prefix == record["prefix"] and opened == record["resets"] and
            report["work"]["checked"] == record["steps"] and report["groups"]["origin"] == record["independent_groups"]
            and file_digest(path) == record["records"], "incomplete source panel")
    return dict(report, trace=file_digest(dest), prefix=prefix, source=record)


def aggregate(games):
    def totals(selected):
        return {k: sum((Counter(games[g][k]) for g in selected), Counter())
                for k in ("work", "all", "residual", "strict", "groups", "scan_work", "cached_work")}
    def gain(game):
        row = games[game]["residual"]
        return row.get("v7_supported", 0)-row.get("v6_supported", 0)
    best = max(sorted(games), key=gain) if games else None
    return dict(games=games, totals=totals(games), omitted=best, without_best=totals(games.keys()-{best}))


def run(source, overlap, output):
    require(file_digest(overlap) == "f87bce173b205e36d1297ada7258e563929f4443a93290eb4549398d42146fca",
            "different registered pilot")
    material = json.loads(overlap.read_bytes())
    path = source/"summary.json"
    seal = file_digest(path)
    original = json.loads(path.read_bytes())
    population = set(original["included"]) | set(original["unverified"])
    require((original["source"], original["manifest"], original["status"]) == (SOURCE, MANIFEST, STATUS)
            and not original["authority"] and len(population) == 25 and sorted(population) == original["games"]
            and not set(original["included"]).intersection(original["unverified"]), "omitted game or different cohort")
    output.mkdir()
    games = {}
    with native(output) as submit:
        for game, record in sorted(original["included"].items()):
            familiar = old_contexts(game) | set(material["games"].get(game, {}).get("contexts", ()))
            games[game] = replay(submit, source, game, record, output, familiar)
            (output/(game+".json")).write_text(encode(games[game])+"\n")
            print(game, games[game]["work"], games[game]["strict"], flush=True)
    require(file_digest(path) == seal, "substituted source inventory")
    report = dict(archive=seal, status=STATUS, source=SOURCE, manifest=MANIFEST, overlap=file_digest(overlap),
                  authority=False, scope="reissued_old_protocol56_v7", unverified=original["unverified"],
                  **aggregate(games))
    (output/"report.json").write_text(encode(report)+"\n")


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("overlap", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    run(args.source, args.overlap, args.output)
