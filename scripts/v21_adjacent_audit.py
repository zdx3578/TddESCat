"""Read only public SDK receipts and the commitments written before every command."""
import argparse
from collections import Counter, defaultdict
import gzip
from hashlib import sha256
import json
from pathlib import Path
import tomllib

import numpy as np


FIELDS = ("same", "column", "row", "before", "after")
COUNTS = ("changed", "windows", "pairs", "abstractions", "revisions", "predicted", "hits",
          "continuous", "exact", "covered", "adopted", "target_hit")
ROOT = Path(__file__).resolve().parents[1]


def require(test, reason):
    if not test:
        raise ValueError(reason)


def read(path):
    return json.loads(path.read_bytes())


def check(expected, observed, label):
    for key, value in expected.items():
        require(key in observed and observed[key] == value, (label, key, value, observed.get(key)))


def frames(receipt):
    data = np.asarray(receipt["frame"], dtype=np.int16)
    require(data.ndim == 3 and data.shape[0] and data.min() >= 0 and data.max() <= 255, "invalid public frame")
    return data


def edits(before, after):
    rows, columns = np.nonzero(before != after)
    return set(zip(columns.tolist(), rows.tolist(), before[rows, columns].tolist(), after[rows, columns].tolist()))


def differences(before, images):
    net = edits(before, images[-1])
    if len(images) == 1:
        return [net, net]
    changes = [net]
    previous = before
    for image in images:
        changes.append(edits(previous, image))
        previous = image
    return changes


def verify_forecast(message, menu, number):
    command, forecast, route = message["action"], message["forecast"], message["route"]
    require(command == forecast["command"] == route["proposal"], "mismatched selection")
    commands, scores = route["commands"], route["scores"]
    require(len(commands) == len(scores) and route["baseline"] == commands[0] and command in commands,
            "inconsistent route menu")
    for action, column, row in commands:
        require(action in menu and 1 <= action <= 7, "illegal command")
        require((0 <= column < 64 and 0 <= row < 64) if action == 6 else column == row == -1,
                "invalid click or simple-action parameters")
    require((route["baseline"] != command) == route["changed"], "adoption without command change")
    for event in forecast["reads"] + route["reads"]:
        require(0 <= int(event) < number, "future input to prediction")
    for proof in forecast["proof"]:
        require(all(0 <= int(step) < number for step in proof["origin"]), "future rule origin")
    predictions = {tuple(edit) for edit in forecast["edits"]}
    addresses = {edit[:3] for edit in predictions}
    require(len(addresses) == len(forecast["edits"]), "rival or repeated commitments at one address")
    require(all(phase >= 0 and old != new for phase, _, _, old, new in predictions), "invalid edit")
    verified = {tuple(edit) for edit in forecast["confirmed"]}
    targets = {tuple(edit) for edit in route["target"]}
    require(verified <= predictions and targets <= verified and all(edit[0] == 0 for edit in targets),
            "uncommitted control target")
    require(forecast["predicted"] == sum(edit[0] == 0 for edit in predictions), "wrong prediction count")
    require(forecast["proven"] == len(verified) and forecast["conflicts"] >= 0, "invalid forecast counts")
    return predictions, targets


def verify_choice(message):
    route, forecast = message["route"], message["forecast"]
    commands, scores = route["commands"], route["scores"]
    selected = commands.index(message["action"])
    if len(scores[selected]) == 2:
        require(scores[selected] == [forecast["proven"], -forecast["conflicts"]], "route score mismatch")
        winner = scores.index(max(scores)) if max(scores)[0] > 0 else 0
        require(selected == winner, "rank mismatch")
    else:
        require(len(scores[selected]) == 3 and
                scores[selected] == [len(route["target"]), forecast["proven"], -forecast["conflicts"]]
                and route["excluded"] + len(route["target"]) == forecast["proven"],
                "unverified or shared target used in ranking")
        winner = scores.index(max(scores)) if max(scores)[0] > 0 else 0
        require(selected == winner, "distinct effect rank mismatch")


def audit_score(message, predictions, targets, before, current, continuous, answer):
    change = differences(before, current) if before.shape == current.shape[1:] else []
    net = {edit[1:] for edit in predictions if edit[0] == 0}
    phases = [edit for edit in predictions if edit[0] > 0]
    covered = continuous and bool(net or message["forecast"]["expects_empty"])
    actual = change[0] if continuous else set()
    hits = len(actual & net)
    count = len(net) if continuous else 0
    targeted = {edit[1:] for edit in targets}
    target_hit = continuous and bool(targeted) and targeted <= actual
    adopted = message["action"] != message["route"]["baseline"]
    phase_hits = sum(edit[0] < len(change) and edit[1:] in change[edit[0]] for edit in phases) if continuous else 0
    score = dict(continuous=continuous, changed=len(actual), windows=len(current),
                 covered=covered, predicted=count, hits=hits, exact=covered and net == actual,
                 adopted=adopted, target_hit=target_hit)
    check(score, answer, "selection or declared effect")
    if continuous:
        check(dict(missed=len(actual) - hits, wrong=count - hits, phase_claims=len(phases),
                   phase_hits=phase_hits), answer, "error decomposition")
    else:
        check(dict(interrupted=True, unsettled=len(net)), answer["detail"], "boundary")
    statistics = Counter(phase_hits=phase_hits, phase_claims=len(phases) if continuous else 0,
                         unsettled_net=0 if continuous else len(net),
                         unsettled_phases=0 if continuous else len(phases),
                         reported_conflicts=message["forecast"]["conflicts"],
                         conflict_steps=int(message["forecast"]["conflicts"] > 0),
                         target_steps=int(bool(targeted)), target_eligible=int(continuous and bool(targeted)),
                         adopted_eligible=int(continuous and adopted), adopted_interrupted=int(adopted and not continuous),
                         adopted_with_target=int(adopted and bool(targeted)),
                         net_missed=len(actual) - hits, net_wrong=count - hits,
                         observed_phase_edits=sum(map(len, change[1:])),
                         changed_then_restored=int(bool(change) and not change[0] and any(change[1:])),
                         raw_endpoint_edits=len(change[0]) if change else 0)
    return change, statistics


def source_examples(detail, previous, change, number, origins, command, stages):
    summaries = detail.get("summaries", [])
    require(sum(item["field"] not in ("same", "residual") for item in summaries) == detail.get("abstractions", 0),
            "abstract group count")
    for item in summaries:
        field = item["field"]
        if field == "residual":
            continue
        phase = item["phase"]
        prior = tuple(item["example"])
        image = tuple(item["image"])
        require(phase < len(previous) and phase < len(change) and prior in previous[phase] and image in change[phase],
                "source or mapped edit missing from public pair")
        changed = [index for index in range(4) if prior[index] != image[index]]
        if field == "same":
            require(not changed, "different edits marked identical")
        else:
            field_index = FIELDS.index(field) - 1
            require(changed == [field_index], "more than one dimension changed in example")
            parameter = image[field_index] - prior[field_index] if field_index <= 1 else image[field_index]
            require(item["parameter"] == parameter, "wrong single-field parameter")
        require(all(value == -1 or value == prior[index] for index, value in enumerate(item["guard"])),
                "guard does not match source")
        if item["seen"] == 1:
            stages["introduced_" + field] += 1
        if item["support"] > 1:
            stages["shared_" + field] += 1
        origins[(number, phase, field, item["parameter"], tuple(item["guard"]))] = dict(
            from_step=number - 1, to_step=number, actions=command, phase=phase, field=field,
            parameter=item["parameter"], guard=item["guard"], path=item["path"],
            support=item["support"], source=item["example"], mapped=item["image"])


def proof_key(item):
    phase, (field, parameter), guard = item["signature"]
    return int(item["origin"][-1]), phase, FIELDS[field], parameter, tuple(guard)


def target_overlap(proof, previous, targets):
    """A demonstrated edit of a previously validated rule must occur in the stated target."""
    phase, (field, parameter), guard = proof["signature"]
    if phase or not proof["confirmations"] or proof["refutations"]:
        return []
    matched = set()
    for row in previous[0]:
        if all(test in (-1, value) for test, value in zip(guard, row, strict=True)):
            image = list(row)
            if field:
                image[field - 1] = image[field - 1] + parameter if field <= 2 else parameter
            edit = (0, *image)
            if edit in targets:
                matched.add(edit)
    return sorted(matched)


def trace_steps(game, number, message, answer, origins, chains, stages, previous, targets):
    detail = answer["detail"]
    def scoped_key(item):
        return proof_key(item), tuple(tuple(command) for command in item.get("scope", []))

    verdicts = {scoped_key(item): item for item in detail.get("verdicts", [])}
    require(answer["revisions"] == sum(item["negative"] > 0 for item in detail.get("verdicts", [])),
            "revision count")
    for proof in message["forecast"]["proof"]:
        key = proof_key(proof)
        require(key in origins, ("unavailable rule source", key))
        stages["used_" + key[2]] += 1
        if scoped_key(proof) not in verdicts:
            continue
        verdict = verdicts[scoped_key(proof)]
        positive, negative = verdict["positive"], verdict["negative"]
        stages[("refuted_" if negative else "supported_") + key[2]] += 1
        if key[1] or key[2] == "same":
            continue
        record = chains.setdefault((game, scoped_key(proof)), dict(game=game, origin=origins[key], scope=proof.get("scope")))
        step = dict(step=number, action=message["action"], support_before=proof["support"],
                    confirmations_before=proof["confirmations"], refutations_before=proof["refutations"],
                    rule_success=positive, rule_miss=negative, predicted=answer["predicted"],
                    hits=answer["hits"], changed=answer["changed"], exact=answer["exact"])
        if positive and not negative:
            record.setdefault("confirmed", step)
        if proof["confirmations"]:
            record.setdefault("reused", step)
        if negative:
            record.setdefault("refuted", step)
        shared_targets = target_overlap(proof, previous, targets) if answer["adopted"] else []
        if shared_targets:
            step.update(baseline=message["route"]["baseline"], all_targets=answer["target_hit"],
                        matched_targets=len(shared_targets), target_example=shared_targets[0])
            record.setdefault("adopted", step)


def metrics(answer):
    row = Counter({name: int(answer[name]) for name in COUNTS})
    row.update(actions=1, changed_steps=int(answer["changed"] > 0),
               predicted_steps=int(answer["predicted"] > 0),
               exact_changed=int(answer["exact"] and answer["changed"] > 0),
               covered_changed=int(answer["covered"] and answer["changed"] > 0),
               adopted_target_hit=int(answer["adopted"] and answer["target_hit"]))
    return row


def events(path):
    last_time = 0
    with gzip.open(path, "rb") as stream:
        for line in stream:
            event = json.loads(line)
            require(event["time_ns"] > last_time, "non-increasing public ledger timestamp")
            last_time = event["time_ns"]
            yield event


def consume(stream, kind, number):
    event = next(stream)
    require((event["kind"], event["number"]) == (kind, number),
            (kind, number, event["kind"], event["number"]))
    return event["value"]


def audit_game(directory, game, limit, stages, chains, adoptions, by_action, observations):
    path = directory / f"{game}.jsonl.gz"
    reported = read(directory / f"{game}.json")
    stream = events(path)
    totals = Counter()
    exposure = Counter()
    block = Counter()
    windows = []
    origins = {}
    first = {}
    previous = []
    prior = None
    earlier = None
    prefix = sha256()
    number = peak = resets = 0
    while True:
        if prior is None or prior["state"] == "GAME_OVER":
            require(consume(stream, "reset", number)["initial"] == (number == 0), "invalid reset")
            prior = consume(stream, "receipt", number)
            prefix.update(json.dumps(prior, separators=(",", ":")).encode())
            resets += 1
            require(prior["action_input"]["id"] == 0 and not consume(stream, "settlement", number),
                    "unexpected reset settlement")
            previous = []
            origins.clear()
            before = frames(prior)[-1]
            peak = max(peak, prior["levels_completed"])
        if prior["state"] == "WIN" or number == limit:
            break
        require(prior["state"] == "NOT_FINISHED", "invalid dispatch state")
        number += 1
        message = consume(stream, "dispatch", number)
        predictions, targets = verify_forecast(message, prior["available_actions"], number)
        verify_choice(message)
        action = message["action"]
        # Only after checking the frozen ledger entry may the receipt be consumed.
        receipt = consume(stream, "receipt", number)
        echoed = receipt["action_input"]
        require(action[0] == echoed["id"] and (action[0] != 6 or
                [echoed["data"]["x"], echoed["data"]["y"]] == action[1:]), "action echo")
        answer = consume(stream, "settlement", number)
        images = frames(receipt)
        aligned = (1 <= action[0] <= 6 and before.shape == images.shape[1:] and not receipt["full_reset"]
                   and receipt["state"] == "NOT_FINISHED" and receipt["levels_completed"] == prior["levels_completed"])
        change, extra = audit_score(message, predictions, targets, before, images, aligned, answer)
        require(answer["pairs"] == int(aligned and bool(previous)), "cross-boundary or missing adjacent pair")
        if aligned:
            trace_steps(game, number, message, answer, origins, chains, stages, previous, targets)
            detail = answer["detail"]
            check({key: answer[key] for key in ("pairs", "abstractions", "revisions")}, detail, "discovery counts")
            source_examples(detail, previous, change, number, origins, [earlier, action], stages)
            previous = change
        else:
            previous = []
            origins.clear()
        for name in ("pairs", "abstractions", "predicted", "hits", "exact", "revisions", "adopted"):
            if answer[name]:
                first.setdefault(name, number)
        if answer["adopted"] and aligned:
            entry = dict(game=game, step=number, baseline=message["route"]["baseline"], action=action,
                         target_count=len(targets), hits=sum(edit[1:] in change[0] for edit in targets),
                         target_example=min(targets) if targets else None,
                         exact=answer["exact"], predicted=answer["predicted"], changed=answer["changed"])
            if targets:
                entry["first_miss"] = min((edit for edit in targets if edit[1:] not in change[0]), default=None)
            adoptions.setdefault(("supported" if answer["target_hit"] else "missed", game), entry)
        if aligned:
            observations.append(dict(step=number, prefix=prefix.digest(), action=action, baseline=message["route"]["baseline"],
                                     targets={edit[1:] for edit in targets}, actual=change[0],
                                     screen=before.astype(np.uint8).tobytes(), width=before.shape[1],
                                     context=(prior["levels_completed"], before.shape, tuple(sorted(prior["available_actions"])))))
        prefix.update(json.dumps(receipt, separators=(",", ":")).encode())
        peak = max(peak, receipt["levels_completed"])
        prior, before, earlier = receipt, images[-1], action
        counts = metrics(answer)
        totals.update(counts)
        exposure.update(extra)
        by_action[str(action[0])].update(counts)
        block.update(counts)
        if number % 5 == 0 or number == limit or prior["state"] == "WIN":
            observed = consume(stream, "window", number)
            require(observed["last"] == number and observed["first"] == number - block["actions"] + 1, "window")
            check(block, observed["counts"], "five-step audit")
            windows.append(observed)
            block.clear()
        if number == limit or prior["state"] == "WIN":
            break
    require(next(stream, None) is None and not block, "trailing entries")
    require(windows == reported["five_steps"], "published window mismatch")
    check(dict(status="complete", issued=number, peak_levels=peak, state=prior["state"], resets=resets),
          reported, "case")
    check(totals, reported["totals"], "case counts")
    return dict(first=first, five_step_blocks=len(windows), peak_levels=peak, resets=resets,
                public_sha256=sha256(path.read_bytes()).hexdigest(), state=prior["state"],
                totals=totals, exposure=exposure)


def examples(chains):
    selected = []
    used = set()
    for stage in ("adopted", "refuted", "reused", "confirmed"):
        for field in FIELDS[1:]:
            candidates = [row for row in chains.values() if stage in row and row["origin"]["field"] == field]
            if not candidates:
                continue
            def priority(row):
                return (row["game"] not in used, "confirmed" in row, "reused" in row, "refuted" in row,
                        row["origin"]["support"], -row["origin"]["to_step"])
            chosen = max(candidates, key=priority)
            if chosen not in selected:
                selected.append(chosen)
                used.add(chosen["game"])
    return selected


def contrast_steps(game, observations, other_run, counters, witnesses):
    """Search actual alternative commands, keeping weaker comparisons separate."""
    for index, trial in enumerate(observations):
        if trial["action"] == trial["baseline"] or not trial["targets"]:
            continue
        targets = trial["targets"]
        achieved = targets <= trial["actual"]
        width = trial["width"]
        conditions = [(row * width + column, old) for column, row, old, _ in targets]
        for source, pool in (("earlier", observations[:index]), ("contrast", other_run)):
            cases = defaultdict(list)
            for other in pool:
                if other["action"] == trial["action"] or other["context"] != trial["context"]:
                    continue
                if not all(other["screen"][offset] == old for offset, old in conditions):
                    continue
                cases["same_target_inputs"].append(other)
                if other["screen"] == trial["screen"]:
                    cases["same_screen"].append(other)
                    if other["prefix"] == trial["prefix"]:
                        cases["same_prefix"].append(other)
            for scope, candidates in cases.items():
                for match, eligible in (("different_command", candidates),
                                        ("baseline", [record for record in candidates if record["action"] == trial["baseline"]])):
                    if not eligible:
                        continue
                    key = source + "_" + scope + "_" + match
                    counts = counters[key]
                    counts["comparable"] += 1
                    counts["actual_hit"] += int(achieved)
                    positives = [other for other in eligible if targets <= other["actual"]]
                    counts["alternate_hit"] += int(bool(positives))
                    counts["both_hit"] += int(achieved and bool(positives))
                    counts["alternate_attempts"] += len(eligible)
                    counts["alternate_successes"] += len(positives)
                    if positives and achieved and len(witnesses[key]) < 2:
                        witness = positives[-1]
                        witnesses[key].append(dict(game=game, step=trial["step"], action=trial["action"],
                                                   baseline=trial["baseline"], alternative_step=witness["step"],
                                                   alternative_action=witness["action"], target_count=len(targets),
                                                   target_example=min(targets)))


def audit(directory, contrast=None):
    identity = read(directory / "identity.json")
    summary = read(directory / "summary.json")
    games = identity["games"]
    suite = tomllib.loads((ROOT / "config/acceptance/arc_public25.toml").read_text())
    require(games == suite["game_ids"] and len(set(games)) == 25, "wrong public games")
    stages, totals, exposure = Counter(), Counter(), Counter()
    by_action = defaultdict(Counter)
    reports, chains, adoptions = {}, {}, {}
    contrasts = defaultdict(Counter)
    witnesses = defaultdict(list)
    if contrast:
        reference = read(contrast / "identity.json")
        require(reference["games"] == games and reference["catalog_sha256"] == identity["catalog_sha256"],
                "comparison suite mismatch")
    for game in games:
        observations, reference_observations = [], []
        try:
            report = audit_game(directory, game, identity["ordinary_actions"], stages, chains, adoptions, by_action, observations)
            if contrast:
                audit_game(contrast, game, reference["ordinary_actions"], Counter(), {}, {}, defaultdict(Counter),
                           reference_observations)
            contrast_steps(game, observations, reference_observations, contrasts, witnesses)
        except Exception as error:
            raise ValueError(f"{game}: {error}") from error
        totals.update(report["totals"])
        exposure.update(report["exposure"])
        reports[game] = {key: value for key, value in report.items() if key not in ("totals", "exposure")}
        reports[game].update({key: report["totals"][key] for key in
                              ("actions", "continuous", "abstractions", "revisions", "covered", "exact",
                               "predicted", "hits", "adopted", "adopted_target_hit")})
    check(totals, summary["totals"], "total")
    for action, counts in by_action.items():
        check(counts, summary["by_action"][action], "action")
    check(dict(required=25, complete=25, issued=totals["actions"], worker_exit=0,
               resets=sum(row["resets"] for row in reports.values()),
               peak_levels=sum(row["peak_levels"] for row in reports.values()),
               wins=sum(row["state"] == "WIN" for row in reports.values())), summary, "complete batch")
    samples = {kind: [item for (label, _), item in adoptions.items() if label == kind][:3]
               for kind in ("supported", "missed")}
    return dict(scope="public SDK ledger only", identity=identity, totals=totals, exposure=exposure,
                five_step_blocks=sum(row["five_step_blocks"] for row in reports.values()),
                reports=reports, stages=stages, chains=examples(chains), adoptions=samples,
                contrast_identity=reference if contrast else None, alternatives=contrasts, witnesses=witnesses)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--contrast", type=Path)
    args = parser.parse_args()
    evidence = audit(args.directory, args.contrast)
    args.output.write_text(json.dumps(evidence, separators=(",", ":"), allow_nan=False) + "\n")
    print("verified", len(evidence["reports"]), "games,", evidence["five_step_blocks"], "windows")
    print(evidence["totals"])
    print(evidence["exposure"])
