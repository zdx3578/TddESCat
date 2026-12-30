"""Review an explicit, non-voting candidate on every original dispatch.

The Julia pipe receives a menu and the paid prefix, never the next result.
The checker verifies each signed proposal and each signed payment before
the independent, unrestricted-menu rerank. No branch is appended to history.
"""
import argparse
from collections import Counter
from contextlib import contextmanager
import json
from pathlib import Path
import subprocess

from scripts.v21_collect import save
from scripts.v22_forks import file_digest, read
from scripts.v22_operational import action, digest, require
from tests.bench.v21_domain_choices import CompareMenus
from tests.bench.v22_dispatch_audit import Deliveries
from tests.bench.v22_dispatch_rounds import rounds
from tests.bench.v22_dispatch_sources import screen
from tests.bench.v22_generated_prefix import compact
from tests.bench.v22_purpose_audit import denials, review
from tests.bench.v22_purpose_review import OneRound


ROOT = Path(__file__).resolve().parents[2]


@contextmanager
def transcript(folder, julia):
    writing = bool(julia)
    path = folder/"observations.jsonl"
    if not writing:
        with path.open() as src:
            def review(request, reply=True):
                record = json.loads(next(src))
                require(record["request"] == digest(request) and reply == ("issued" in record),
                        "crossed a menu or payment")
                return record.get("issued")

            yield review
            require(not src.readline(), "unmatched proposal or payment")
        return
    args = [str(julia), "--startup-file=no", "--project="+str(ROOT/"julia/TddESCat"), "-O0",
            "--compiled-modules=existing", str(Path(__file__).with_suffix(".jl"))]
    with path.open("x") as dest, (folder/"native.log").open("xb") as log, subprocess.Popen(
            args, cwd=ROOT, text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log) as proc:
        def ask(request, reply=True):
            proc.stdin.write(json.dumps(request)+"\n")
            proc.stdin.flush()
            record = dict(request=digest(request))
            if reply:
                answer = proc.stdout.readline()
                require(answer, "missing native result")
                record["issued"] = json.loads(answer)
            dest.write(json.dumps(record, separators=(",", ":"))+"\n")
            dest.flush()
            return record.get("issued")

        try:
            yield ask
        finally:
            proc.stdin.close()
            require(proc.wait() == 0, "native recovery failed")


def baseline(decision, claim):
    old = decision["generated_route"]
    actual = [p for p in decision["task_arbitration"]["candidates"] if "generated_probe" in p]
    require(old["version"] in (1, 2, 3) and claim["anchor"] == decision["generated_reads"]["anchor"]
            and all(claim[k] == old[k] for k in ("before", "offer", "rebind", "reads", "joins", "plans", "experiments"))
            and actual == ([claim["row"]] if claim["row"] else [])
            and bool(claim["alternate"]) == ((old["offer"] or {}).get("kind") == "prepare"),
            "changed native baseline or omitted purpose opportunity")


class Comparison(Deliveries):
    def __init__(self, source, public, exchange, *, conditional=False):
        super().__init__(source["regions"], source["projection"])
        self.clock = CompareMenus(public)
        self.exchange = exchange
        self.conditional = conditional
        self.open = False
        self.rows = []

    def reset(self):
        if self.open:
            self.exchange({"end": True}, reply=False)
            self.open = False
        super().reset()

    def consume(self, row, event, decision, check, prior, data):
        issue = decision.get("generated_route")
        alt = proof = vote = None
        changes = []
        if issue:
            if not self.open:
                self.exchange(dict(initial=compact(prior), event=row["before"]), reply=False)
                self.open = True
            commands = [list(action(t["action"])) for t in decision["candidates"]]
            request = dict(commands=commands, remaining=decision["task_arbitration"]["remaining_actions"],
                           version=issue["version"], protected=[])
            if self.conditional:
                request["conditional"] = True
            claim = self.exchange(request)
            baseline(decision, claim)
            alt = claim["alternate"]
            if alt:
                samples = self.routes.align(self.reads.samples, decision, row["before"])
                proof = review(decision, prior, self.routes, samples, self.events, alt, conditional=self.conditional)
                if proof["binding"]:
                    for case in denials(proof["binding"], self.events):
                        lost = case["exclude"]
                        admitted = {k: (v if k not in lost else dict(v, group=None)) for k, v in self.events.items()}
                        next_offer = self.exchange(dict(exclude=lost))
                        revised = review(decision, prior, self.routes, samples, admitted, next_offer,
                                         conditional=self.conditional)
                        require(lost or (next_offer == alt and revised == proof), "failed to restore the proposal")
                        changes.append(dict(case, alternate=next_offer, audit=revised))
                vote = OneRound(alt, changes)
        self.clock.service.consume(event, decision, check, self.clock.evidence,
                                   self.clock.continuations[event["event_id"]], motion_priority=vote)
        if issue:
            after = self.exchange(dict(response=compact(data), event=row["event"], confirmation=row["confirmation"],
                                       served=issue["served"], question=issue["question"]))
            require(after == check["generated_route"], "different original settlement")
        elif self.open:
            self.reset()
        super().consume(row, event, decision, check, prior, data)
        if vote:
            require(vote.verdict is not None, "unverified selection")
        self.rows.append(dict(step=row["step"], segment=row["segment"], before=row["before"], event=row["event"],
                              prefix=row["prefix"], decision=row["decision"], selected=row["action"],
                              level=row["level"], boundary=row["boundary"], confirmation=row["confirmation"],
                              original=digest(issue), alternate=alt, vote=vote and vote.verdict, audit=proof,
                              changes=changes))


def summary(rows):
    counts = Counter(actions=len(rows), considered=0)
    for row in rows:
        if alt := row["alternate"]:
            a, v = alt["purpose"], row["vote"]
            counts.update([a["selection"], a["reason"], v["status"]])
            counts.update(considered=1, changed=int(v["choice"] is not None and v["choice"] != v["original"]),
                          ranked=int(v["ranked"]), different_questions=int(v["changed_question"] is True))
    return dict(counts)


def inspect(root, build, folder, *, julia=None, conditional=False):
    source, _, _ = screen(root, build, preview=True)
    if julia:
        folder.mkdir()
    games = {}
    with transcript(folder, julia) as exchange:
        for game in source["games"]:
            public = root/"captures"/game/game/"public"
            observer = Comparison(source, public, exchange, conditional=conditional)
            result = rounds(public, build, observer=observer)
            observer.reset()
            require(len(result["rows"]) == len(observer.rows) == source["budget"], "partial compared game")
            counts = summary(observer.rows)
            games[game] = dict(counts=counts, rows=observer.rows, seal=result["commitment"], prefix=result["prefix"],
                               resets=result["resets"], authority=result["authority"])
            print(game, counts, flush=True)
    program = ROOT/"julia/TddESCat/src"/"GeneratedPurposes.jl"
    report = dict(schema=1, source=source, authority=False, public_credit=False, games=games,
                  verified=True, proposal=file_digest(program), transcript=file_digest(folder/"observations.jsonl"))
    if conditional:
        report["conditional"] = file_digest(program.parent/"GeneratedConditional.jl")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--build", required=True)
    parser.add_argument("--julia", type=Path)
    parser.add_argument("--conditional", action="store_true")
    args = parser.parse_args()
    result = inspect(args.source, args.build, args.folder, julia=args.julia, conditional=args.conditional)
    seal = args.folder/"summary.json"
    if args.julia:
        save(seal, result)
    require(read(seal) == result, "different phase or command")
    print(file_digest(seal))
