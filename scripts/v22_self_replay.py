"""Replay a verified v1 (or pre-forecast) capture in public prefix order."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import numpy as np

from scripts.v14_public_prefix import read_public_file
from scripts.v22_foundation import order_profile
from scripts.v22_health import identity, observe, require
from scripts.v22_operational import action
from scripts.v22_self_effects import (Effects, KEYS, application, available, fit, grade, measurements, scope,
                                      summarize, training_slice)
from scripts import v22_self_witnesses as witnesses


def read(path):
    return json.loads(path.read_bytes())


def replay(public, report, folder=None):
    h = read(report)
    game = h["game"]
    review = Effects(public, 5)
    require(review.version in (0, 1) and not review.session["frozen"] and h["evidence"]["width"] == 5,
            "65 need an ordinary legacy or v1 capture with five-step windows")
    model, previous, prior = None, None, None
    steps, old_steps, groups = [], [], {}
    for source in h["evidence"]["events"]:
        ref = source["event"]
        event = read(public/"events"/(ref+".json"))
        require(event["event_id"] == ref and event["sequence"] == source["sequence"]
                and (event["sequence"] == previous["sequence"]+1 if previous else not source["action"][0])
                and list(action(event["action"])) == source["action"]
                and event["response_blob"] == source["response"] and ref not in groups, "65 wrong receipt")
        if source["action"][0]:
            name = source["command"]+".json"
            raw = read_public_file(public, "decisions/"+name)[0]
            decision = json.loads(raw)
            require(sha256(raw).hexdigest() == source["decision"] == event["dispatch"]["decision_sha256"]
                    and previous["event"] == source["before"] == decision["before_ref"] == event["before_ref"]
                    and source["command"] == decision["command_id"] == event["command_ref"]
                    and decision["action"] == event["action"], "65 altered pre-action commitment")
            issued = dict(before=previous["event"], command=event["command_ref"], level=prior["levels_completed"],
                          action=source["action"], sequence=previous["sequence"]+1, step=len(steps)+1)
            proposal = witnesses.frozen(decision)
            isolated = "isolated_probe" in decision
            gen, invalid = review.lineage(review.load(previous["checkpoint"]))
            status = "interleaved" if isolated else available(issued, model, previous, invalid, gen)
            base = application(scope(issued, decision), None if isolated else previous["checkpoint"],
                               None if isolated else previous["head"], model, status)
            old = dict(base)
            if status == "expired":
                legacy = available(issued, dict(model, version=1), previous, invalid, gen)
                old = application(scope(issued, decision), previous["checkpoint"], previous["head"], model, legacy)
            require(identity(decision.get("self_application")) == identity(old if review.version else None),
                    "65 changed original issuance")
            view = witnesses.application(base, proposal, model, gen, groups, invalid)
            if any(c["status"] == "selected" for c in view["candidates"]):
                damaged = invalid | {c["source"] for c in view["candidates"] if c["source"]}
                removed = witnesses.application(base, proposal, model, gen, groups, damaged)
                require(removed["rules"] == base["rules"], "65 withdrawal left a dependent rule")
        # Current observation, diagnostic head, check and group enter only after the two calls.
        manifest = review.load(source["checkpoint"])
        require(manifest["event"] == ref and manifest["sequence"] == source["sequence"], "65 wrong checkpoint")
        head = (manifest.get("self_diagnosis") or {}).get("record")
        current = review.load(source["response"])
        if source["action"][0]:
            raw = read_public_file(public, "checks/"+name)[0]
            check = json.loads(raw)
            group = source["group"]
            require(sha256(raw).hexdigest() == source["check"] and check["event_ref"] == ref and
                    check["source_independence"]["group"] == group and issued["step"] == source["step"],
                    "65 altered response")
            audit = None
            if source["boundary"] == "continuous":
                truth, phases, _ = observe(np.asarray(prior["frame"][-1]), map(np.asarray, current["frame"]))
                windows = decision["adjacent_effect"]["generation"]["ordered"]["windows"]
                audit = dict(order=order_profile(windows, phases, truth, Counter(), {}))
                if folder is not None:
                    details = read(folder/f'step-{issued["step"]:06}.json')["details"]
                    require(details["foundation"]["order"] == audit["order"], "65 changed original trace")
            actual = measurements(prior, current, decision, source, base["work"], audit)
            verified = witnesses.write_result(proposal, decision, check, ref, prior, current,
                                              source["boundary"] == "continuous")
            assessment = witnesses.assessment(grade(view, group, actual), view, actual, ref, verified)
            refs = witnesses.dependencies(proposal, groups, model)
            if model:
                refs.update(model["sources"]+model["groups"])
            row = dict({k: source.get(k) for k in KEYS}, open_count=source["open_count"], verdict=source["verdict"],
                       head=head, level=issued["level"], next_level=current["levels_completed"], publication=None,
                       isolated=isolated, prior=previous, work=base["work"], actual=actual, generator=gen,
                       withdrawn=sorted(refs & invalid))
            steps.append(dict(row, used=view, assessment=assessment, profile=proposal, part_confirmed=verified))
            baseline = grade(old, group, actual)
            require(identity(check.get("self_assessment")) == identity(baseline if review.version else None),
                    "65 changed original assessment")
            old_steps.append(dict(row, used=old, assessment=baseline))
            if head != previous["head"]:
                body = review.load(head)
                require(body["game"] == game and body["previous_record"] == previous["head"]
                        and body["source_sequence"] == source["sequence"] and body["raw_cutoff"] == ref
                        and body["end_step"] == len(steps), "65 changed window")
                model = plain = None
                if not body["final"] and body["phase"] == "settled" and not source["open_count"] and len(steps)%5 == 0:
                    parent, invalid = review.lineage(manifest)
                    selected = training_slice(steps, len(steps), 5, invalid)
                    plain = fit(game, body["id"], len(steps), source["sequence"]-len(steps),
                                current["levels_completed"], parent, selected)
                    model = witnesses.publication(plain, selected, game, invalid)
                    pub = dict(window=body["id"], record=head, parent=parent, invalid=sorted(invalid))
                    steps[-1]["publication"] = dict(pub, model=model)
                    old_steps[-1]["publication"] = dict(pub, model=plain)
                require(identity(body.get("self_forecast")) == identity(plain if review.version else None),
                        "65 changed original publication")
        groups[ref] = source.get("group")
        prior = current
        previous = {k: source[k] for k in ("sequence", "event", "checkpoint", "open_count")}
        previous["head"] = head
    old, trial = summarize(game, old_steps, 5), summarize(game, steps, 5)
    require(old["counts"]["opportunities"] == trial["counts"]["opportunities"], "65 changed denominator")
    if review.version and "self_effects" in h:
        require(identity(h["self_effects"]["tasks"]["65"]) == identity(old), "65 wrong v1 score")
    return dict(game=game, public=str(public.resolve()), steps=steps), dict(
        game=game, session_version=review.version, original=old, trial=trial)


def compare(root, destination):
    prior = read(root/"joint216"/"shadow.json")
    result, panels = {}, []
    for case in sorted((root/"joint216").glob("historic01-??-????")):
        _, batch, name = case.name.split("-")
        public, = (root/f"integrated-pilot{batch}"/"captures").glob(name+"*/*/public")
        panel, report = replay(public, case/"offline-review.json", case/"offline")
        require(identity(report["original"]) == identity(prior[case.name]), "65 baseline differs from 216")
        panels.append(panel)
        result[case.name] = report
        print(case.name, report["trial"]["counterfactual"]["changes"], flush=True)
    require(result.keys() == prior.keys(), "65 missing attempt")
    save(destination, result, panels)


def save(destination, result, panels):
    for mode in ("original", "trial"):
        for task in ("all", "missed_change", "ordered_path"):
            totals = Counter()
            for entry in result.values():
                block = entry[mode]
                totals.update(block["counts"] if task == "all" else block["per_task"].get(task, {}))
            print(mode, task, dict(totals), flush=True)
    for name, data in (("comparison.json", result), ("panels.json", panels)):
        with (destination/name).open("x") as f:
            json.dump(data, f, ensure_ascii=False, allow_nan=False, sort_keys=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("joint216_root", nargs="?", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--public", type=Path)
    parser.add_argument("--review", type=Path)
    parser.add_argument("--steps", type=Path)
    args = parser.parse_args()
    if not (args.public and args.review and not args.joint216_root or
            args.joint216_root and not any((args.public, args.review, args.steps))):
        parser.error("pass the 216 root or both --public and --review")
    args.destination.mkdir(parents=True, exist_ok=True)
    require(not any(args.destination.iterdir()), "65 destination must be empty")
    if args.joint216_root:
        compare(args.joint216_root, args.destination)
    else:
        panel, report = replay(args.public, args.review, args.steps)
        save(args.destination, {report["game"]:report}, [panel])
