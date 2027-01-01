"""Prequential diagnosis on sealed public archives. No SDK or authority to act."""
import argparse
from collections import Counter, defaultdict
from dataclasses import asdict
from hashlib import sha1
import json
from pathlib import Path

from scripts.v22_view_construction import Discovery, agreement, encode_values
from tests.bench.v21_unseen_protocol import events, RESET


def split(proposals, control):
    return {
        "projections_only": control,
        "once": tuple(item for item in proposals if len(item.path) == 1),
        "twice": tuple(item for item in proposals if len(item.path) == 2),
        "combined": proposals,
        "ignore_command": tuple(item for item in proposals if ((), ()) in item.contexts),
        "only_full_command": tuple(item for item in proposals
                                   if any(len(fields) == 3 for fields, _ in item.contexts)),
    }


def score(answer, before, target, resized):
    if answer is None:
        return Counter(abstain=1)
    right = answer == target
    different = target != before
    result = Counter(answer=1, right=int(right), wrong=int(not right))
    if right:
        result["changed_right" if different else "static_right"] += 1
        if resized:
            result["resized_right"] += 1
    elif not different:
        result["static_damage"] += 1
    return result


def external_inputs(folder, catalog):
    seen = set()
    for name, expected in sorted(catalog["files"].items()):
        path = folder / name
        check_file(path, expected)
        stream = iter(events(path))
        prior = None
        for issue in stream:
            if issue.command != RESET:
                seen.add((prior.image, tuple(issue.command)))
            prior = next(stream)
    return seen


def check_file(path, expected):
    content = path.read_bytes()
    if sha1(b"blob " + str(len(content)).encode() + b"\0" + content).hexdigest() != expected:
        raise ValueError("archive hash mismatch")


def grade(folder, catalog, prior_inputs=()):
    records = defaultdict(Counter)
    witnesses = {}
    seen = set(prior_inputs)
    if len(catalog["files"]) != 25:
        raise ValueError("incomplete archive")
    for name, fingerprint in sorted(catalog["files"].items()):
        path = folder / name
        check_file(path, fingerprint)
        stream = iter(events(path))
        engine = None
        prior = None
        for issue in stream:
            command = tuple(issue.command)
            if command == RESET:
                prior = next(stream)
                engine = None
                continue
            if engine is None:
                shape = (prior.height, prior.width)
                engine = Discovery(shape, prior.image, order=2)
                control = Discovery(shape, prior.image, order=2, comparisons=False)
                start = issue.step - 1
            identity = (prior.image, command)
            fresh = identity not in seen
            seen.add(identity)
            before = engine.root.latest
            arms = split(engine.ask(command), control.ask(command))
            answers = {arm: agreement(items) for arm, items in arms.items()}
            for proposal in arms["combined"]:
                proposal.source_frames(engine.root.event)
                if max(proposal.sources) > engine.root.event or any(
                    cause.target > min(proposal.sources) for cause in proposal.causes
                ):
                    raise AssertionError("unavailable evidence")
            reply = next(stream)
            records["cohort"]["issued"] += 1
            records["dispatch"][command[0]] += 1
            endpoint = reply.image if reply.aligned else None
            engine.pay(command, endpoint)
            control.pay(command, endpoint)
            prior = reply
            if endpoint is None:
                engine = None
                continue
            target = encode_values(endpoint)
            resized = Counter(identity[0]) != Counter(endpoint)
            different = before != target
            records["cohort"].update(aligned=1, fresh=int(fresh), changed=int(different),
                                     resized=int(resized), new_changed=int(fresh and different),
                                     new_resized=int(fresh and resized))
            for arm, answer in answers.items():
                delta = score(answer, before, target, resized)
                if arms[arm] and answer is None:
                    delta["disagreement"] += 1
                records[arm].update(delta)
                if fresh:
                    records["new/" + arm].update(delta)
            if not fresh:
                continue
            if answers["combined"] == target and different:
                changed_cells = sum(old != new for old, new in zip(identity[0], endpoint, strict=True))
                records["detail"].update(multiple=int(changed_cells>1), multiple_resized=int(changed_cells>1 and resized))
            records["game/" + name.split("-")[0]].update(score(answers["combined"], before, target, resized))
            records["action/" + str(command[0])].update(score(answers["combined"], before, target, resized))
            for arm in ("once", "ignore_command", "projections_only", "only_full_command"):
                correct = answers["combined"] == target
                prior_correct = answers[arm] == target
                records["against/" + arm].update(
                    gained=int(correct and not prior_correct and different),
                    lost=int(prior_correct and not correct and different),
                    both=int(correct and prior_correct and different))
            if answers["once"] != answers["combined"]:
                records["increment/" + name.split("-")[0]].update(
                    gained=int(different and answers["combined"] == target),
                    lost=int(different and answers["once"] == target),
                    also_no_command=int(different and answers["combined"] == target == answers["ignore_command"]),
                    added_errors=int(answers["combined"] is not None and answers["combined"] != target),
                    removed_errors=int(answers["once"] is not None and answers["once"] != target))
            if resized and answers["combined"] == target:
                tag = "only_twice" if answers["once"] != target else "recovered"
                witness = min(arms["combined"], key=lambda item: (len(item.path), len(item.sources)))
                records["training_lengths"][len(witness.sources)] += 1
                records["forms"][str([plan.payload for plan in witness.path])] += 1
                if tag not in witnesses:
                    witnesses[tag] = dict(
                        file=name, command=command, step=issue.step, segment_start=start,
                        path=[asdict(plan) for plan in witness.path],
                        causes=[asdict(cause) for cause in witness.causes],
                        sources=witness.sources, contexts=witness.contexts,
                        input_frames=witness.source_frames(issue.step - start - 1),
                        net_positions=sum(old != new for old, new in zip(identity[0], endpoint, strict=True)))
    for arm in ("combined", "once", "twice", "projections_only", "only_full_command", "ignore_command"):
        for prefix, unit in (("", "aligned"), ("new/", "fresh")):
            counts = records[prefix + arm]
            if counts["answer"] + counts["abstain"] != records["cohort"][unit]:
                raise AssertionError("lost opportunity")
    return dict(records=records, witnesses=witnesses)


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("index", type=Path)
    cli.add_argument("batch")
    cli.add_argument("root", type=Path)
    cli.add_argument("--exclude", nargs="*", default=[])
    args = cli.parse_args()
    catalog = json.loads(args.index.read_text(encoding="utf-8"))
    archive = catalog[args.batch]
    prior = set()
    for name in args.exclude:
        if name == args.batch:
            raise ValueError("cannot exclude the evaluated cohort")
        source = catalog[name]
        prior.update(external_inputs(args.root / source["directory"], source))
    report = grade(args.root / archive["directory"], archive, prior)
    report["batch"] = args.batch
    report["excluded"] = sorted(args.exclude)
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
