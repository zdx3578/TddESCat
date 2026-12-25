"""Control is credited per original nonempty target. Partial rival overlap blocks strict credit."""

from collections import Counter, defaultdict

from tests.bench.v21_control_protocol import eligible, endpoint, require, target_hits


def fraction(n, d):
    return dict(n=n, d=d, percent=100 * n / d if d else None)


def old_counts(item):
    selected = eligible(item.before, item.action, item.receipt)
    n = Counter(opportunities=1, ordinary=int(item.action[0] != 7), isolated=int(item.action[0] == 7),
                continuous=int(selected), targets=int(bool(item.target)), no_target=int(not item.target),
                proposed_candidates=len(item.commands) if item.target else 0, all_candidates=len(item.commands),
                continuous_without_target=int(selected and not item.target),
                historical_boundary=int(bool(item.target) and not item.comparable),
                comparable=int(item.comparable))
    if not item.comparable:
        return n
    hits = target_hits(item.target, item.receipt)
    rival = target_hits(item.target, item.rival)
    truth = endpoint(item.before, item.receipt)
    reached = len(hits) == len(item.target)
    strict = reached and not rival
    other = any(c[0] != 7 and c not in (item.action, item.baseline) for c in item.commands)
    exact = item.old.status != "unknown" and truth == item.old.edits
    n.update(candidates=len(item.commands), sites=len(item.target), selected_hits=len(hits), rival_hits=len(rival),
             selected_only_sites=len(hits - rival), shared_sites=len(hits & rival),
             rival_only_sites=len(rival - hits), neither_sites=len(item.target) - len(hits | rival),
             blocked=int(bool(rival)), blocked_all=int(len(rival) == len(item.target)), upper=int(not rival),
             no_alternative=int(not other), limited=int(not other and not rival and not reached),
             menu_upper=int(strict or (not rival and other)),
             reached=int(reached), strict=int(strict), exact=int(exact), joint=int(exact and strict),
             exact_not_strict=int(exact and not strict), strict_not_exact=int(strict and not exact),
             neither=int(not exact and not strict), empty=int(not truth))
    return n


def contrast(action, rival):
    if not action:
        return "no_selection"
    if action == rival:
        return "identical"
    if action[0] != rival[0]:
        return "different_action"
    return "one_coordinate" if action[1] == rival[1] or action[2] == rival[2] else "two_coordinates"


def labels(item, signed=None):
    result = dict(game=item.capture, original=f"ACTION{item.action[0]}",
                  baseline=f"ACTION{item.baseline[0]}",
                  target_size="none" if not item.target else "single" if len(item.target) == 1 else "multiple",
                  original_contrast=contrast(item.action, item.baseline),
                  local="with_local" if item.local else "without_local",
                  scope="old_comparable" if item.comparable else "old_boundary" if item.target else "no_target")
    if signed is not None:
        result.update(selected=f"ACTION{signed.selected[0]}" if signed.selected else "none",
                      new_contrast=contrast(signed.selected, item.baseline))
    return result


def forecast_stats(item, command, prediction, receipt):
    if command is None or receipt is None:
        return None, Counter()
    out = Counter(observed=1, progressed=int(receipt.state[1] > item.before.state[1]),
                  win=int(receipt.state[0] == "WIN"), terminal=int(receipt.state[0] == "GAME_OVER"))
    if not eligible(item.before, command, receipt):
        out["boundary"] = 1
        return None, out
    hits = target_hits(item.target, receipt)
    actual = endpoint(item.before, receipt)
    predicted = prediction.resolved(item.target)
    known = {i for i, v in enumerate(predicted) if v is not None}
    answers = {i for i in known if predicted[i] == item.target[i][3]}
    correct = sum((i in hits) == (i in answers) for i in known)
    observed = receipt.image
    exact = sum(observed[item.target[i][1] * receipt.width + item.target[i][0]] == predicted[i] for i in known)
    changed = {e[:2] for e in actual}
    out.update(continuous=1, reached=int(len(hits) == len(item.target)), targets=len(item.target),
               hits=len(hits), known=len(known), known_correct=correct,
               answered=int(len(known) == len(item.target)), target_exact=int(exact == len(item.target)),
               correct_values=exact, hit_set_exact=int(correct == len(item.target)),
               unknown=int(prediction.status == "unknown"), predicted_hits=len(answers),
               member_holds=len(prediction.held), false_holds=sum(e[:2] in changed for e in prediction.held),
               true_edits=len(actual), written=len(prediction.edits), correct_edits=len(prediction.edits & actual),
               missed=len(actual - prediction.edits), wrong=len(prediction.edits - actual),
               exact=int(prediction.status != "unknown" and actual == prediction.edits))
    return hits, out


def prefix(counts, name):
    return {name + "_" + k: v for k, v in counts.items()}


def pair_stats(item, command, scores, *, changed=False):
    result = Counter()
    if command is None:
        result["no_proposal"] = 1
        return result
    if changed:
        result["changed_target"] = 1
        return result
    if command == item.baseline:
        result["same_command"] = 1
        return result
    result["proposed"] = 1
    a, p = scores[command]
    b, q = scores[item.baseline]
    if a is None or b is None:
        result["incomparable"] = 1
        return result
    n = len(item.target)
    strict = len(a) == n and not b
    joint = strict and bool(p["exact"])
    explicit = p["answered"] and q["answered"]
    predicted = bool(explicit and p["predicted_hits"] == n and q["predicted_hits"] == 0)
    result.update(comparable=1, reached=int(len(a) == n), blocked=int(bool(b)), upper=int(not b),
                  strict=int(strict), joint=int(joint), exact=int(p["exact"]),
                  dual_exact=int(p["exact"] and q["exact"]), both_exact_strict=int(joint and q["exact"]),
                  selected_only_sites=len(a - b), shared_sites=len(a & b), rival_only_sites=len(b - a),
                  neither_sites=n - len(a | b), sites=n, explicit=int(explicit),
                  predicted_unique=int(predicted), confirmed_unique=int(strict and predicted),
                  false_unique=int(predicted and not strict), missed_unique=int(strict and not predicted),
                  partly_unknown=int(not explicit))
    return result


def current_counts(item, signed, results, mode, *, physical=None):
    """Keep original, re-predicted old and new outcomes on their respective denominators."""
    n = Counter(opportunities=1, ordinary=int(item.action[0] != 7), isolated=int(item.action[0] == 7),
                targets=int(bool(item.target)))
    for command, result in results.items():
        n["branches"] += 1
        n[result["status"]] += 1
        if result["status"] == "ok":
            source = item.receipt if command == item.action else item.rival if command == item.baseline else None
            if source is not None:
                n["reference_checked"] += 1
                n["reference_changed"] += result["receipt"] != source
    if not item.target:
        n["no_original_target"] = 1
        n["changed_outside_original"] = int(signed.changed_target)
        return n
    scores = {}
    for command, result in results.items():
        receipt = result["receipt"] if result["status"] == "ok" else None
        scores[command] = forecast_stats(item, command, signed.forecasts[command], receipt)
        n.update(prefix(scores[command][1], "physical"))
        if physical is not None:
            physical[command] = scores[command][1]
    for name, command in (("old_action", item.action), ("rival", item.baseline), ("selected", signed.selected)):
        if command:
            n.update(prefix(scores[command][1], name))
    old = pair_stats(item, item.action, scores)
    new = pair_stats(item, signed.selected, scores, changed=signed.changed_target)
    n.update(prefix(old, "reforecast"))
    n.update(prefix(new, "new"))
    if old["comparable"]:
        old_reply = results[item.action]["receipt"]
        n["replayed_old_joint"] = int(old["strict"] and item.old.edits == endpoint(item.before, old_reply))
    if item.comparable:
        n["fixed"] = 1
        rival = scores[item.baseline][0]
        n["fixed_rival_open"] = int(rival is not None and not rival)
        n["fixed_rival_blocked"] = int(bool(rival))
        n["fixed_rival_unresolved"] = int(rival is None)
        for key in ("comparable", "reached", "strict", "joint"):
            n["fixed_" + key] = new[key]
        if new["comparable"] and old["comparable"]:
            n["matched"] = 1
            for key in ("strict", "joint"):
                n[f"{key}_fixed"] = int(new[key] and not old[key])
                n[f"{key}_broken"] = int(old[key] and not new[key])
                n[f"matched_new_{key}"] = new[key]
                n[f"matched_old_{key}"] = old[key]
    if mode == "replay-all":
        viable = [c for c in results if c != item.baseline]
        compared = [old if c == item.action else new if c == signed.selected and not signed.changed_target
                    else pair_stats(item, c, scores) for c in viable]
        complete = all(r["status"] == "ok" for r in results.values())
        n.update(diag_exhaustive=int(complete), diag_unresolved=int(not complete),
                 diag_reached=int(any(p["reached"] for p in compared)))
        for field in ("strict", "joint"):
            possible = any(p[field] for p in compared)
            # A confirmed rival hit precludes strict success even for an unknown candidate.
            blocked = bool(scores[item.baseline][0])
            rival_boundary = bool(scores[item.baseline][1]["boundary"])
            upper = possible or (not complete and not blocked and not rival_boundary)
            n["diag_" + field] = int(possible)
            n["diag_upper_" + field] = int(upper)
            n["diag_missed_" + field] = int(possible and not new[field])
            if item.comparable:
                n["fixed_diag_" + field] = int(possible)
                n["fixed_diag_upper_" + field] = int(upper)
    return n


def report_rates(counts, active):
    rates = {}
    if not active:
        rates["coverage"] = fraction(counts["comparable"], counts["opportunities"])
        for key in ("strict", "joint", "upper", "menu_upper", "exact"):
            rates[key] = fraction(counts[key], counts["comparable"])
    else:
        rates["coverage"] = fraction(counts["fixed_comparable"], counts["fixed"])
        rates["rival_upper"] = fraction(counts["fixed"] - counts["fixed_rival_blocked"], counts["fixed"])
        for key in ("strict", "joint"):
            rates[key] = fraction(counts["fixed_" + key], counts["fixed"])
            rates[key + "_on_comparable"] = fraction(counts["new_" + key], counts["new_comparable"])
            rates[key + "_on_targets"] = fraction(counts["new_" + key], counts["targets"])
            rates[key + "_on_all"] = fraction(counts["new_" + key], counts["opportunities"])
            if "fixed_diag_upper_" + key in counts:
                for label in ("diag_", "diag_upper_"):
                    rates[label + key] = fraction(counts["fixed_" + label + key], counts["fixed"])
    gates = {}
    for threshold in (90, 95):
        gate = {}
        for label in ("strict", "joint"):
            value = rates[label]
            need = (threshold * value["d"] + 99) // 100
            gate[label] = dict(required=need, gap=max(0, need - value["n"]),
                               passed=value["n"] >= need if value["d"] else None)
        gates[str(threshold)] = gate
    return dict(rates=rates, gates=gates)


class Summary:
    def __init__(self, active=False):
        self.active = active
        self.total = Counter()
        self.groups = defaultdict(lambda: defaultdict(Counter))
        self.first = {}

    def observe(self, item, values, signed=None):
        self.total.update(values)
        for group, key in labels(item, signed).items():
            self.groups[group][key].update(values)
        fields = (("divergence", "reference_changed", "new_no_proposal", "new_changed_target", "new_same_command",
                   "strict_broken", "strict_fixed", "joint_broken", "joint_fixed", "diag_missed_strict",
                   "new_false_unique", "new_missed_unique", "new_incomparable", "selected_false_holds")
                  if self.active else ("blocked", "strict_not_exact", "exact_not_strict", "neither"))
        for key in fields:
            if values.get(key):
                self.first.setdefault(key, dict(capture=item.capture, step=item.step,
                                                action=item.action, baseline=item.baseline,
                                                selected=signed.selected if signed is not None else None))

    def report(self):
        require(all(sum(group.values(), Counter()) == self.total for group in self.groups.values()),
                "incomplete partition")
        for key in ("strict", "joint"):
            t = self.total
            require(t[key + "_fixed"] - t[key + "_broken"] ==
                    t["matched_new_" + key] - t["matched_old_" + key], "pair difference mismatch")
        return dict(totals=self.total, first=self.first, groups=self.groups, **report_rates(self.total, self.active))


def conditional_bounds(item, proposal, prior):
    """After sealing only. No estimate from the old record is a new physical intervention."""
    if not item.comparable:
        return Counter()
    command = proposal.selected
    actual = endpoint(item.before, item.receipt)
    original_forecast = proposal.forecasts[item.action]
    answer = Counter(comparable=1, old_strict=prior["strict"], old_joint=prior["joint"],
                     new_prediction_old_joint=int(prior["strict"] and original_forecast.edits == actual),
                     rival_blocked=prior["blocked"])
    other = [f for c, f in proposal.forecasts.items() if c[0] != 7 and c not in (item.action, item.baseline)]
    # Exact endpoint control requires an explicit write of every target at its correct value.
    unblocked = not prior["blocked"]
    covered = any(f.edits.issuperset(item.target) for f in other)
    answer.update(no_alternative=int(not other),
                  any_strict_upper=int(prior["strict"] or (unblocked and bool(other))),
                  any_joint_upper=int(answer["new_prediction_old_joint"] or (unblocked and covered)),
                  alternate_covers=int(unblocked and covered))
    require(answer["any_strict_upper"] == prior["menu_upper"], "menu bound disagreement")
    if command is None or command == item.baseline or proposal.changed_target:
        answer["without_distinct_fixed_proposal"] = 1
    elif command == item.action:
        joint = answer["new_prediction_old_joint"]
        answer.update(unchanged=1, strict_lower=prior["strict"], strict_upper=prior["strict"],
                      joint_lower=joint, joint_upper=joint)
    else:
        clear = not prior["blocked"]
        covered = proposal.forecasts[command].edits.issuperset(item.target)
        answer.update(substituted=1, substituted_blocked=prior["blocked"],
                      strict_upper=int(clear), joint_upper=int(clear and covered))
    return answer


def summarize_bounds(games):
    total = Counter()
    for group in games.values():
        total.update(group)
    n = total["comparable"]
    rates = {}
    for k in ("strict", "joint"):
        low, high = total[k + "_lower"], total[k + "_upper"]
        any_choice = total["any_" + k + "_upper"]
        require(0 <= low <= high <= any_choice <= n - total["rival_blocked"], "invalid historical interval")
        rates[k] = dict(lower=fraction(low, n), upper=fraction(high, n), any_choice_upper=fraction(any_choice, n))
    return dict(scope="historical_terminals_assumed_reproducible", measured_new_sessions=0,
                counts=total, rates=rates, by_game=games)
