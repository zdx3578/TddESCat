"""Replay the pre-enrolled phase requests of 25 historical games and three new trials.

The enrollment and the method are checked only by this observer. There is no
projection vote, SDK call, or method selection in this program.
"""
import argparse
import gzip
import json
from pathlib import Path

import numpy as np

from scripts.v22_generated_reads import Prefix, original
from scripts.v22_operational import digest, require
from scripts.v22_phase_trials import collect, event_key
from tests.bench.v22_generated_reads import SOURCE, check_binding, checksum, classify, receipt_of
from tests.bench import v22_phase_projection as frozen

ENROLLMENT = SOURCE.parents[2]/"2026-12-29-认知能力自主构建/evidence/29-phase-holdout-intent.json"
INTENT = "5fa317bcac1f7bca27037ac494571179e6837ae425d843e267a43d0e79e13a9e"
METHOD = "a46ace4242d429550b17d2dcff81270874b9abe601be4384a6f9f98f60a2ca31"


def enrollment():
    require(checksum(ENROLLMENT) == INTENT and checksum(Path(frozen.__file__)) == METHOD,
            "changed pre-enrolled observations or projection")
    return json.loads(ENROLLMENT.read_bytes())


class Projection:
    """Send only the signed pre-action prefix to the frozen projection."""
    def __init__(self):
        self.samples, self.rows, self.seals = [], [], []
        self.omitted = self.withdrawn = self.reviews = 0
        self.pending = None

    def prepare(self, prior, ref, issue, command):
        require(self.pending is None, "outstanding phase obligation")
        if issue is None:
            require(command[0] == 7, "missing prior request")
            self.samples.clear()
            self.omitted += 1
            return None
        require(issue["before"] == ref and issue["command"] == command and
                issue["seal"] == digest({k: v for k, v in issue.items() if k != "seal"}),
                "changed stimulus or commitment")
        lost = len(self.samples)+1-len(issue["reads"])
        require(lost >= 0 and [s.before for s in self.samples[lost:]]+[ref] == issue["reads"],
                "unverified prefix or history gap")
        del self.samples[:lost]
        frame = np.asarray(prior["frame"][-1], dtype=np.uint8)
        request = Prefix(self.samples, frame, command)
        plan = frozen.prepare(request, issue["phases"])
        self.pending = ref, plan["seal"]
        self.seals.append(plan["seal"])
        return plan

    def settle(self, plan, event, prior, after, *, continuous):
        require(self.pending == (event["before_ref"], plan["seal"]) and event["event_id"] != event["before_ref"],
                "missing or repeated settlement")
        frames = after["frame"]
        paid = frozen.settle(plan, frames, continuous=continuous)
        if continuous and paid["counts"]["announced"]:
            blocked = frozen.restrict(plan, events=[plan["reads"][0]])
            cut = frozen.settle(blocked, frames)
            require(cut["counts"]["withdrawn"] == paid["counts"]["announced"], "ignored source loss")
            retired = frozen.restrict(plan, programs=[row["program"] for row in plan["rows"]])
            require(all(r["candidate"] == r["old"] and r["raw"] is None for r in retired["rows"]),
                    "projection survived retirement")
            recovered = frozen.settle(retired, frames)
            require(not (recovered["cells"]["candidate"]["wrong_right"] or
                         recovered["cells"]["candidate"]["right_wrong"]), "changed fallback")
            self.withdrawn += cut["counts"]["withdrawn"]
            self.reviews += 1
        paid.pop("evidence")
        self.rows.append(paid)
        if continuous:
            frame = np.asarray(prior["frame"][-1], dtype=np.uint8)
            self.samples.append(original(event, plan["command"], frame.ravel(),
                                         [np.asarray(f, dtype=np.uint8).ravel() for f in frames]))
        else:
            self.samples.clear()
        self.pending = None

    def result(self, key):
        require(self.pending is None and len(self.seals) == len(self.rows), "unpaid request")
        return dict(key=key, attempted=len(self.rows)+self.omitted, omitted=self.omitted, withdrawn=self.withdrawn,
                    with_deletion=self.reviews, prefix_hash=digest(self.seals), summary=frozen.summarize(self.rows))


def historical(row, directory):
    game = row["game"]
    report = directory/"review-02"/game/"summary.json"
    source, = SOURCE.glob(game+"-*.jsonl.gz")
    trace = directory/("events-"+source.name)
    require(checksum(report) == row["report"] and checksum(source) == row["source"] and
            checksum(trace) == row["trace"], "changed archive, prior review or signed predictions")
    experiment = Projection()
    with gzip.open(source, "rb") as archive, gzip.open(trace, "rb") as tickets:
        for line in archive:
            packet = json.loads(line)
            if packet["kind"] == "reset":
                experiment.samples.clear()
                ref, prior = receipt_of(packet, next(archive))
                continue
            if packet["kind"] != "dispatch":
                continue
            issued = json.loads(next(tickets))
            plan = experiment.prepare(prior, ref, issued["issue"], packet["value"]["action"])
            # The corresponding reply and settlement have not been read above.
            settled = json.loads(next(tickets))
            following, data = check_binding(packet, issued, settled, ref, next(archive))
            if plan:
                continuous = classify(prior, settled["event"], data) == "continuous"
                require((settled["result"]["status"] == "settled") == continuous, "different response scope")
                experiment.settle(plan, settled["event"], prior, data, continuous=continuous)
            else:
                require(not settled["result"], "settlement without an old request")
            ref, prior = following, data
        require(next(tickets, None) is None and len(experiment.rows)+experiment.omitted == row["events"],
                "extra or missing historical issue")
    require(checksum(source) == row["source"] and checksum(trace) == row["trace"], "modified historical stream")
    return experiment


def recent(row, root, first):
    directory = root/row["location"]
    trace = directory/"paid.jsonl.gz"
    require(checksum(directory/"intent.json") == row["source"], "changed trial enrollment")
    experiment = Projection()
    prior = ref = None
    with gzip.open(trace, "rb") as stream:
        for line in stream:
            issued = json.loads(line)
            if issued["kind"] != "issued":
                continue
            n = issued["step"]
            require((n == 0) == (prior is None), "disconnected reset")
            if n:
                issue = issued["value"]["decision"]["generated_reads"]
                plan = experiment.prepare(prior, ref, issue, issued["value"]["command"])
            reply, settled = json.loads(next(stream)), json.loads(next(stream))
            require(reply["kind"] == "reply" and settled["kind"] == "settled" and
                    reply["step"] == settled["step"] == n, "mistimed trial response")
            data = reply["value"]
            following = event_key(reply["previous"], n, data)
            if n:
                event = dict(event_id=following, before_ref=ref, sequence=n)
                experiment.settle(plan, event, prior, data, continuous=settled["value"]["boundary"] == "continuous")
            prior, ref = data, following
    # Verify the original SDK trial independently, outside the frozen learner.
    options = {}
    if row["questions"]:
        if first["game"] == row["game"]:
            options["prefix_ticket"] = root/first["location"]/"intent.json"
        else:
            options["from_reset"] = True
    study = collect(row["game"], row["through"], directory, questions=row["questions"], **options)
    require(study["trace"] == checksum(trace) and study["totals"]["attempted"] == len(experiment.rows),
            "changed trial payments")
    return experiment


def run(root):
    registered = enrollment()
    archive = root/"archive-r05"
    require(checksum(archive/"counts.json") == registered["old_schedule"], "changed historical schedule")
    cases = registered["cases"]
    fixed, = [row for row in cases if row["case"] == "new" and not row["questions"]]
    parts, results = {"other24": [], "g50t": []}, {}
    for row in cases:
        if row["case"] == "new":
            key = row["location"].split("/")[0]
            trial = recent(row, root, fixed)
        else:
            key = row["game"]
            trial = historical(row, archive)
            parts["g50t" if row["development_game"] else "other24"].extend(trial.rows)
        results[key] = trial.result(key)
        print(key, results[key]["attempted"], trial.omitted, dict(results[key]["summary"]["cells"]["candidate"]),
              flush=True)
    require(len(results) == len(cases), "merged or lost evaluation groups")
    return dict(intent=INTENT, rule=frozen.RULE, script=METHOD, cases=results,
                groups={g: frozen.summarize(rows) for g, rows in parts.items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = run(args.root)
    with args.output.open("x") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
