"""Verify proposed commands, four paired readers and the provenance of every position offer."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import tomllib

from scripts.v14_public_validation import semantic_digest
from scripts.v21_order_transfer import (
    evaluate_vote, family, minimal_keys, order_prefix, require, role_inputs, training_set,
)
from tests.bench.v14_program_process import compute_wire
from tests.bench.v21_phase_rebinding import Phases, CONFIG, direct_order, tokens, axis_tokens
from tests.bench.v21_position_prefix import audit


def command(a):
    return a["id"], a.get("x", -1), a.get("y", -1)


def scope_hash(domain):
    return sha256(compute_wire(domain)).hexdigest()


def choose(arm, prefix=None):
    """Fresh service round, ordinary comparison, no control or injected priorities."""
    groups = defaultdict(set)
    scope = defaultdict(list)
    require(arm["service_index"] == 0, "not a fresh service round")
    for offer in arm["offers"]:
        if not offer["ready"]:
            continue
        domain = offer["comparison_domain"]
        require(offer["comparison_scope"] == scope_hash(domain), "changed comparison key")
        if offer["reason"] == "test_position_disagreement":
            require(not offer["control"] and domain["unit"] == "observation", "unearned authority")
        target = domain["target"]
        if (prefix is not None and offer["reason"] == "test_delayed_effect" and target
                and target[0] == "test_delayed_effect"):
            # Keep the source identity in the ticket. Ask what would happen
            # if only its ordering key used the same underlying prefix.
            domain = dict(domain, target=target[:-1]+[prefix])
        groups[command(offer["action"])].add(offer["question"])
        scope[scope_hash(domain)].append(offer)
    require(bool(scope), "no eligible command")

    def priority(offer):
        key = command(offer["action"])
        unit = offer["comparison_domain"]["unit"]
        value = (offer["information"] if unit == "nats" else
                 offer["separation"] if unit == "excluded_models" else 0.0)
        return -value, -len(groups[key]), key

    top = min(scope[min(scope)], key=priority)
    if prefix is None:
        fields = ("source", "reason", "question", "action")
        require(all(top[k] == arm[k] for k in fields), "wrong service choice")
        if "rotation" in arm:
            from scripts.v21_scope_rotation import rotation_version, service_order
            rotated = arm["rotation"]
            require(rotation_version(rotated) == 1, "missing public order")
            keys = service_order((dict(p, unit=p["comparison_domain"]["unit"])
                                  for p in arm["offers"] if p["ready"]), rotated)
            new = min(scope[keys[0]], key=priority)
            require(all(new[k] == rotated[k] for k in fields), "altered public turn")
    return command(top["action"])


def check_offers(trial, ref, event, obs, prior_root, root):
    require(trial["event"] == event["event_id"] and trial["before"] == ref["before"]
            and trial["posted"] == event["action"] and trial["root"] == root
            and trial["prefix"] == prior_root, "changed prefix, event, command or root")
    expected = {}
    for r in ref["trace"]:
        if r["action"] is None:
            continue
        key = semantic_digest(r["scope"])
        expected[key] = (r["action"], r["reads"],
                         dict(before=ref["before"], scope=key, origin=r["origin"], offset=r["proposal"]["point"],
                              sources=r["training"]["known"], query="support_changed", window="last"))
    for item in trial["offers"]:
        scope = item["obligation"]["scope"]
        require(scope in expected and expected.pop(scope) == (item["action"], item["sources"], item["obligation"]),
                "wrong candidate, exposure set or position")
        require(item["exact_tests"] >= 0, "negative test count")
    require(not expected, "omitted proposal")
    unchanged = [o for o in trial["proposed"]["offers"] if o["reason"] != "test_position_disagreement"]
    additional = [o for o in trial["proposed"]["offers"] if o["reason"] == "test_position_disagreement"]
    require(trial["base"]["offers"] == unchanged, "changed other candidates")
    require(Counter(command(o["action"]) for o in additional) == Counter(command(o["action"]) for o in trial["offers"]),
            "missing experimental reader")
    for mode in ("base", "proposed"):
        arm = trial[mode]
        require(arm["action"]["id"] in obs["available_actions"], "invalid menu")
        choose(arm)


def compare(stream, positions):
    by_path = {}
    for line in stream:
        row = json.loads(line)
        if row["kind"] == "prefix":
            path = row["public"]
            require(path not in by_path, "repeated run")
            trials = {}
            continue
        if row["kind"] == "end":
            require(bool(trials), "empty arbitration")
            by_path[path] = trials
            continue
        require(row["kind"] == "comparison" and row["before"] not in trials, "duplicate decision")
        trials[row["before"]] = row
    counts = Counter()
    answers = defaultdict(set)
    without_names = defaultdict(set)
    rotated = defaultdict(set)
    visited = set()
    first = {}
    seen = set()

    def reader(prefix, root, event, ref, obs, prior_root):
        if not any(r["action"] for r in ref["trace"]):
            return
        path = prefix["public"]
        trial = by_path[path][ref["before"]]
        check_offers(trial, ref, event, obs, prior_root, root)
        trial["_prior"] = obs
        visited.add((path, ref["before"]))
        slots = ("base", "proposed")
        pair = tuple(command(trial[k]["action"]) for k in slots)
        answers[root].add(pair)
        without_names[root].add(tuple(choose(trial[k], prior_root) for k in slots))
        if any("rotation" in trial[k] for k in slots):
            alternative = tuple(command(trial[k]["rotation"]["action"]) for k in slots)
            rotated[root].add(alternative)
            counts["rotated_commands"] += 1
            counts["rotation_changed_base"] += pair[0] != alternative[0]
            counts["rotation_changed_proposed"] += pair[1] != alternative[1]
        changed = pair[0] != pair[1]
        counts["raw_changes"] += changed
        counts["raw_offers"] += len(trial["offers"])
        counts["raw_exact_tests"] += sum(o["exact_tests"] for o in trial["offers"])
        if changed:
            first.setdefault(path, (ref["before"], pair, event["action"]))
        for item in trial["offers"]:
            key = root, item["obligation"]["scope"]
            if key in seen:
                continue
            seen.add(key)
            counts["recovered"] += item["action"] == event["action"]
            counts["selected_offers"] += command(item["action"]) == pair[1]
            counts["new_selections"] += changed and command(item["action"]) == pair[1]
    coverage = audit(positions, reader)
    require(len(visited) == sum(map(len, by_path.values())) and visited, "unbound comparisons")
    counts.update(dict(raw_commands=len(visited), prefixes=len(by_path), unique_commands=len(answers),
                       distinct_changes=sum(all(x != y for x, y in pairs) for pairs in answers.values()),
                       divergent=sum(len(pairs) > 1 for pairs in answers.values()),
                       divergent_after_rekey=sum(len(pairs) > 1 for pairs in without_names.values()),
                       changed_prefixes=len(first), unique_offers=len(seen)))
    if rotated:
        require(counts["rotated_commands"] == len(visited), "incomplete rotation replay")
        counts["divergent_rotated"] = sum(len(pairs) > 1 for pairs in rotated.values())
        counts["distinct_rotated_changes"] = sum(all(x != y for x, y in pairs) for pairs in rotated.values())
    return by_path, dict(coverage=coverage, counts=counts, first=first)


def check_readers(paths, catalog):
    # Replay withdrawals on paid interventions only. Each unissued arm
    # inspects exactly the same prior and cannot train a later arm.
    phases = Phases(tomllib.loads(CONFIG.read_text())["symbols"])
    counts = defaultdict(Counter)
    plans = {}
    cache = {}
    for path, trials in paths.items():
        revoked = defaultdict(set)
        readings = defaultdict(set)
        history = []
        last = None
        posted, code = None, None
        for q, roles in order_prefix(Path(path), 100000):
            if q is None:
                for site, sample in roles.items():
                    if sample.value is None:
                        continue
                    for h in posted[site]["hypotheses"]:
                        if not h["withdrawn"] and h["value"] != sample.value:
                            revoked[h["address"]].add(sample.event)
                    readings[sample.role.key, code].add(sample.value)
                if all(s.value is not None for s in roles.values()):
                    history.append(code)
                else:
                    history.clear()
                    readings.clear()
                last = next(iter(roles.values())).event
                continue
            if last != q["before"]:
                readings.clear()
                history.clear()
            game = q["game"]
            code = q["action"]["id"]

            def proposal(role, action):
                binding = family(game), role.key
                if binding not in plans:
                    frozen = (r for r in catalog[role.key] if family(r.game) != binding[0])
                    source = {i: r for i, r in enumerate(frozen, 1) if r.value is not None}
                    plans[binding] = source, minimal_keys(list(source.values()))
                source, keys = plans[binding]
                return source, evaluate_vote(game, role, source, keys, revoked, action["id"])

            posted = {k: proposal(r, q["action"])[1] for k, r in roles.items()}
            if q["before"] not in trials:
                continue
            trial = trials[q["before"]]
            for mode in ("base", "proposed"):
                arm = trial[mode]
                action = arm["action"]
                raw = {tuple(i["site"]): i for i in arm["roles"]}
                require(len(raw) == len(arm["roles"]), "duplicated role")
                prior = trial["_prior"]
                for site, role in role_inputs(prior, action, history, readings).items():
                    source, answer = proposal(role, action)
                    if not source:
                        continue
                    record = raw.pop(site)
                    require(record["key"] == role.key and record["proposed"] == len(source)
                            and (record["status"], record["expected"]) == (answer["status"], answer["expected"]),
                            "lost source binding or changed vote")
                    key = family(game), role, command(action)
                    if key not in cache:
                        target = tokens(role, action)
                        constant = target[:3 if action["id"] == 6 else 2]
                        templates = [constant + axis_tokens(s.role) for s in source.values()]
                        order = phases.score(target, templates)["order"]
                        cache[key] = direct_order(role, list(source.items())), order
                    exact, phase = cache[key]
                    active = {i for h in answer["hypotheses"] if not h["withdrawn"] for i in h["hits"]}
                    ids = list(source)
                    for method, order in (("exact", exact), ("phase", phase)):
                        hit = next((n for n, j in enumerate(order, 1) if ids[j-1] in active), None)
                        require(hit == record[method], "changed first accepted role")
                    require((exact != phase) is record["changed"], "changed retrieval order")
                    counts[mode]["questions"] += 1
                    counts[mode]["usable"] += bool(active)
                    counts[mode]["reordered"] += record["changed"]
                    counts[mode]["exact_visits"] += record["exact"] or 0
                    counts[mode]["phase_visits"] += record["phase"] or 0
                    counts[mode].update(record["work"])
                require(not raw, "invented role")
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trials", type=Path)
    parser.add_argument("positions", type=Path)
    parser.add_argument("training", type=Path, nargs="+")
    args = parser.parse_args()
    with args.trials.open() as t, args.positions.open() as p:
        paths, metrics = compare(t, p)
    print(json.dumps(metrics, sort_keys=True), flush=True)
    print(json.dumps(check_readers(paths, training_set(args.training, 7)), sort_keys=True))
