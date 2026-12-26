"""Open only verified historical same-prefix physical replies, after both candidate orders were sealed."""

import argparse
from collections import Counter, defaultdict
from pathlib import Path

from tests.bench import v21_control_authority_check as check
from tests.bench import v21_control_authority_issue as issue
from tests.bench import v21_control_extensions_grade as historical
from tests.bench import v21_control_residual_grade as prior
from tests.bench import v21_target_control_grade as grade
from tests.bench.v21_control_cap_inputs import read, records, stamp, writer
from tests.bench.v21_control_protocol import Forecast, digest, require, save
from tests.bench.v21_control_register import open_game, verify
from tests.bench.v21_control_review import verified_game

PREVIOUS = "ebceb54315020699b95a33d5938398ea9d4da7760cceab93827d38fe1a2560d1"
AUDIT = "57d2091cdc93919d587e0759bab063f59322bd1dccaa58ba4050c74b6dee92eb"
METRICS = ("strict", "joint", "exact", "reached")
ARMS = ("retained", "level.current", "level.origins", "segment.current", "segment.origins",
        "segment.original", "segment.combined")


def gate(path, verified, pin):
    require(digest(verified) == pin, "wrong pre-registration seal")
    record = read(verified)
    require(record["registration"] == digest(path/"signed.json")
            and record["checker"] == digest(Path(check.__file__))
            and record["diagrams"] == digest(Path(check.verification.__file__)), "changed verification method")
    seal = read(path/"signed.json")
    require(seal["journal"] == digest(path/"requests.jsonl.gz") and seal["sources"] == issue.sources()
            and seal["views"] == issue.VIEWS, "different production reader or requests")
    return record


def forecast(material):
    values = frozenset(map(tuple, material["edits"]))
    held = frozenset(map(tuple, material["held"]))
    status = "hold" if material["hold"] else "write" if values else "unknown"
    return Forecast(status, values, held)


def nominees(request):
    result = dict.fromkeys(ARMS)
    for name, entry in request["views"].items():
        plan = entry["plan"]
        for key in ("current", "origins"):
            if plan[key]:
                result[name+"."+key] = plan[key]["reading"]
        if name == "segment":
            if entry["incumbent"]:
                result[name+".original"] = entry["incumbent"]["reading"]
            result[name+".combined"] = result[name+".original"] or result[name+".origins"]
    return result


def merge_replies(item, legacy, captured, older, added, registered):
    reconciled, drift, _ = grade.assemble(item, legacy, captured, older)
    require(not drift, "old and replayed prefixes disagree")
    replies = {}
    owner = {}
    for role, group in (("original", captured), ("prior", older), ("extension", added)):
        for key, record in group.items():
            answer = record["receipt"] if record["status"] == "ok" else None
            require(key not in replies or replies[key] == answer, "disagreement on the same physical command")
            replies.setdefault(key, answer)
            owner.setdefault(key, role)
    require(all(replies[c] == value for c, value in reconciled.items()), "changed old intervention result")
    for command, code in registered["responses"]:
        known = replies[tuple(command)]
        require(known is not None and known.fingerprint().hex() == code, "changed old physical contact")
    return replies, owner


def score(item, prediction, replies, owner, comparator, post):
    key = tuple(prediction["command"])
    if key not in replies or replies[key] is None:
        return dict(status="unmeasured" if key not in replies else "missing", command=key)
    result = grade.pair(item, replies, key, forecast(prediction), comparator, post)
    return dict(result, source=owner[key], issued=stamp(prediction), receipt=replies[key].fingerprint().hex())


class Report:
    def __init__(self):
        self.post = grade.RealPreimages()
        self.counts = Counter()
        self.totals = defaultdict(Counter)
        self.comparison = defaultdict(Counter)
        self.support = defaultdict(Counter)
        self.first = {}
        self.families = defaultdict(Counter)

    def record(self, item, signed, captured, older, added, legacy, previous, chain):
        initial, residual, known, request = chain
        require(item.step == request["step"] and known["fixed"] == item.comparable
                and request["baseline"] == (list(item.baseline) if item.baseline else None)
                and stamp(item.target) == request["target"]
                and all(row["prefix"] == request["prefix"] for row in (initial, residual, known, legacy, previous))
                and stamp(legacy) == initial["plan"] and stamp(previous) == known["plan"],
                "different fixed purpose or physical prefix")
        replies, owners = merge_replies(item, legacy, captured, older, added, known)
        prior_result = historical.retained(item, previous, initial, residual, replies)
        require(stamp(prior_result) == known["previous"], "different incumbent response or comparison")
        self.counts.update(openings=1, fixed=item.comparable, boundary=bool(item.target) and not item.comparable,
                           absent=not item.target, have_requests=bool(request["views"]), physical=len(replies),
                           granted=sum(int(r["granted"]) for r in request["views"].values()))
        row = dict(step=item.step, prefix=request["prefix"], game=item.capture, signed=stamp(request),
                   retained=known["previous"], fixed=item.comparable, comparisons={}, arms={}, proposals={})
        if not item.target:
            require(not request["views"], "no fixed target")
            return row
        cache = row["comparisons"]
        opponent = signed.forecasts[item.baseline]

        def evaluate(reading):
            key = stamp(reading)
            if key not in cache:
                cache[key] = score(item, reading, replies, owners, opponent, self.post)
            return key, cache[key]

        for name, reading in nominees(request).items():
            if reading is None:
                selected = None
                trial = prior_result
            else:
                selected, trial = evaluate(reading)
                self.counts["attempts"] += 1
            row["arms"][name] = selected
            if not item.comparable:
                continue
            stats = self.totals[name]
            stats.update(fixed=1, selected=reading is not None)
            if not trial.get("answer", {}).get("comparable", False):
                stats["unknown"] += 1
                continue
            pooled = grade.pooled(trial)
            stats.update(pooled)
            if reading:
                action_changed = tuple(reading["command"]) != tuple(prior_result["command"])
                delta = historical.compare(prior_result, trial)
                self.comparison[name].update(delta)
                self.comparison[name].update(command_changes=action_changed)
                self.families[item.capture+"."+name].update(pooled)
                for key in delta:
                    if key.endswith(("_lost", "_gained")):
                        self.first.setdefault(name+"."+key, [item.capture, item.step, trial["command"]])
        for version, proof in request["views"].items():
            entries = []
            for candidate in proof["plan"]["rows"]:
                for proposal in candidate["offers"]:
                    key, measured = evaluate(proposal["reading"])
                    entries.append(key)
                    status = measured["status"]
                    self.support[version].update(eligible=1)
                    self.support[version][status] += 1
                    if status == "comparable":
                        self.support[version].update({k: measured["answer"][k] for k in METRICS})
            row["proposals"][version] = entries
        return row

def review(args):
    verified = gate(args.direct, args.verified, args.pin)
    source = args.previous
    historical.dispatch.gate(source/"frozen", source/"verified.json", PREVIOUS)
    prior.gate(args.stored/"frozen", args.stored/"queries", args.stored/"verified.json", prior.VERIFIED)
    prior.anchor(args.stored)
    supplements = args.reference/"audit"
    prior_review = source/"audit"
    require(digest(supplements/"audit.json") == historical.SUPPLEMENT and
            read(supplements/"audit.json")["details"] == digest(supplements/"outcomes.jsonl.gz"),
            "changed supplement")
    require(digest(prior_review/"audit.json") == AUDIT, "changed previous physical review")
    benchmark = read(prior_review/"audit.json")
    require(benchmark["physical"] == digest(prior_review/"outcomes.jsonl.gz"), "changed previous outcomes")
    original = verify(args.old, grade.OLD, args.joint)
    frozen = prior.group(args.stored/"frozen")
    previous = prior.group(source/"frozen")
    tables = [records(args.stored/"audit/outcomes.jsonl.gz"), records(supplements/"outcomes.jsonl.gz"),
              records(prior_review/"outcomes.jsonl.gz"), records(args.direct/"requests.jsonl.gz")]
    folder = args.output
    folder.mkdir(parents=True)
    path = folder/"outcomes.jsonl.gz"
    report = Report()
    with writer(path) as emit:
        for game in original["games"]:
            frames, base = open_game(args.old, original, args.joint, game)
            items = [entry[0] for entry in base]
            old = prior.plan_for(frozen[game], frames, items)
            extra = historical.dispatch.plan_for(previous[game], frames, items)
            earlier = grade.collect(args.stored/"sdk", game, prior.VERIFIED, frames, old)[0] if old else {}
            later = grade.collect(source/"sdk", game, PREVIOUS, frames, extra)[0] if extra else {}
            game_path = args.old/"games"/game
            complete = read(game_path/"complete.json")
            directory = complete["attempt"]
            require(Path(directory).name == directory and directory.startswith("attempt-"), "wrong historical path")

            def record(item, signed, replies, token):
                chain = [next(stream) for stream in tables]
                require(chain[0]["original_plan"] == token, "different historical pairing")
                emit(report.record(item, signed, replies, earlier.pop(item.step, {}), later.pop(item.step, {}),
                                   frozen[game][item.step-1], previous[game][item.step-1], chain))

            receipts = verified_game(game_path/directory, game, grade.OLD, frames, base, record)
            require(receipts == complete and not earlier and not later, "unreconciled public opportunities")
            print(game, report.counts, flush=True)
    require(all(next(s, None) is None for s in tables) and report.counts["openings"] == verified["counts"]["openings"]
            and report.counts["granted"] == 0, "wrong authority cohort")
    retained = report.totals["retained"]
    require(all(retained[k] == n for k, n in benchmark["groups"]["fixed.retained"].items()),
            "different retained score")
    for name in ARMS:
        totals, changes = report.totals[name], report.comparison[name]
        require(totals["fixed"] == report.counts["fixed"] and
                totals["unknown"]+totals["goals"] == totals["fixed"], "moved denominator")
        if not totals["unknown"]:
            for key in METRICS:
                require(totals[key] == retained[key]+changes[key+"_gained"]-changes[key+"_lost"], "unexplained shift")
        print(name, [totals[k] for k in METRICS], totals["unknown"])
    post = report.post.seal(folder/"observed.json", args.gap, args.roots)
    save(folder/"audit.json", dict(source=digest(Path(__file__)), verified=args.pin, evidence=digest(path),
                                   original=grade.OLD, stored=prior.AUDIT, previous=AUDIT,
                                   counts=report.counts, totals=report.totals, cases=report.families,
                                   changes=report.comparison, possible=report.support, first=report.first,
                                   post=post))
    print(digest(folder/"audit.json"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("joint", "old", "stored", "reference", "previous", "direct", "verified", "output", "gap"):
        parser.add_argument(key, type=Path)
    parser.add_argument("roots")
    parser.add_argument("--pin", required=True)
    review(parser.parse_args())
