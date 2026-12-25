"""Independent scoring and whole-family resampling for frozen member predictions."""

from collections import Counter, defaultdict
from math import ceil
from random import Random
from statistics import fmean

from tests.bench.v21_unseen_protocol import require

METRICS = {"recall": ("hits", "changed"), "precision": ("hits", "written"), "exact_rate": ("exact", "nonempty")}


class Novelty:
    def __init__(self, path, records):
        require(path.stat().st_size == 96 * records, "development index truncated")
        self.roots, self.prefixes, self.inputs = set(), set(), set()
        with path.open("rb") as source:
            for _ in range(records):
                self.roots.add(source.read(32))
                self.prefixes.add(source.read(32))
                self.inputs.add(source.read(32))

    def classify(self, key):
        if key is None:
            return ()
        root, prefix, pair = key
        labels = ["all"]
        if prefix not in self.prefixes:
            labels.append("new_prefix")
        if pair not in self.inputs:
            labels.append("new_input")
        if root not in self.roots and len(labels) == 3:
            labels.append("novel_family")
        self.prefixes.add(prefix)
        self.inputs.add(pair)
        return tuple(labels)


class Families:
    """Keep all descendants of one initial public condition in a single family."""

    def __init__(self, games):
        self.owners = {}
        self.names = {game: game for game in games}

    def observe(self, game, key):
        if key is None:
            return
        referent = self.owners.setdefault(key[0], game)
        left, right = self.names[game], self.names[referent]
        if left != right:
            for name, tag in self.names.items():
                if tag == right:
                    self.names[name] = left


def score(output, truth, reply):
    status, body = output.prediction
    correct = body & truth
    wrong = body - truth
    actual = {item[:2] for item in truth}
    result = Counter(continuous=1, nonempty=int(bool(truth)), changed=len(truth), written=len(body),
                     hits=len(correct), missed=len(truth - body), wrong=len(wrong),
                     wrong_value=sum(e[:2] in actual for e in wrong),
                     exact=int(bool(truth) and truth == body), unknown=int(status == "unknown"),
                     certified_empty=int(not truth and status == "hold"),
                     empty_unknown=int(not truth and status == "unknown"),
                     empty_false_write=int(not truth and bool(body)),
                     silent_nonempty=int(bool(truth) and status == "unknown"))
    for kind in ("marker", "foreground"):
        examined = [r for r in output.members["bindings"] if r["kind"] == kind]
        if examined:
            result[kind + "_examined"] += 1
            result[kind + "_counterexamples"] += sum(bool(r["counterexamples"]) for r in examined)
            result[kind + "_conflicts"] += sum(r["status"] == "conflict" for r in examined)
        selected = [r for r in examined if r["status"] == "issued"]
        if not selected:
            continue
        edits = {tuple(e[1:]) for row in selected for e in row["edits"]}
        held = {tuple(e[1:]) for row in selected for e in row["held"]}
        image = reply.image
        final = {e[:2] for e in body}
        result.update({kind + "_issued": 1, kind + "_writes": len(edits),
                       kind + "_signed_hits": len(edits & truth), kind + "_in_final": len(edits & body),
                       kind + "_signed_wrong": len(edits - truth), kind + "_holds": len(held),
                       kind + "_false_holds": sum(image[y * reply.width + x] != a for x, y, a, _ in held),
                       kind + "_holds_in_final": sum((x, y) not in final for x, y, _, _ in held)})
    return result


def contrast(outputs, counts, child, parent, truth):
    positive, negative = outputs[child].prediction, outputs[parent].prediction
    gain = positive[1] - negative[1]
    lost = negative[1] - positive[1]
    return Counter(changed_predictions=int(positive != negative),
                   fixed=int(counts[child]["exact"] and not counts[parent]["exact"]),
                   broken=int(counts[parent]["exact"] and not counts[child]["exact"]),
                   new_hits=len(gain & truth), lost_hits=len(lost & truth),
                   new_wrong=len(gain - truth), removed_wrong=len(lost - truth))


def percentage(num, den):
    return 100 * num / den if den else None


def rates(total):
    return {key: percentage(total[n], total[d]) for key, (n, d) in METRICS.items()}


def summary(total, target):
    scores = rates(total)
    result = dict(total, rates=scores)
    result["point_gate"] = (all(100 * total[n] >= target * total[d] for n, d in METRICS.values())
                            if None not in scores.values() else None)
    for kind in ("marker", "foreground"):
        if not total[kind + "_issued"]:
            result[kind + "_issued"] = 0
    return result


def interval(values, profile, clusters):
    ordered = sorted(v for v in values if v is not None)
    eligible = len(ordered) == profile["draws"] and clusters >= 2
    lo = ceil(profile["lower"] * len(ordered))
    hi = ceil((1 - profile["lower"]) * len(ordered))
    return {"valid": len(ordered), "clusters": clusters,
            "lower": ordered[lo - 1] if eligible else None, "upper": ordered[hi - 1] if eligible else None}


def family_estimates(games, families, arms, pairs, profile):
    active = [g for g in games if games[g][arms[0]]["continuous"]]
    rng = Random(profile["seed"])
    clusters = sorted({families.names[g] for g in active})
    equal = {}
    matrix = {}
    for arm in arms:
        equal[arm] = {}
        matrix[arm] = {}
        for metric, (num, den) in METRICS.items():
            raw = [percentage(games[g][arm][num], games[g][arm][den]) for g in active if games[g][arm][den]]
            equal[arm][metric] = dict(games=len(raw), mean=fmean(raw) if raw else None)
            values = [[0] * len(clusters) for _ in range(2)]
            for game in active:
                j = clusters.index(families.names[game])
                values[0][j] += games[game][arm][num]
                values[1][j] += games[game][arm][den]
            matrix[arm][metric] = values
    draws = {arm: defaultdict(list) for arm in arms}
    gaps = {child + "-" + parent: defaultdict(list) for child, parent in pairs}
    if clusters:
        for _ in range(profile["draws"]):
            sample = rng.choices(range(len(clusters)), k=len(clusters))
            for arm in arms:
                for name, (good, total) in matrix[arm].items():
                    draws[arm][name].append(percentage(sum(good[i] for i in sample), sum(total[i] for i in sample)))
            for child, parent in pairs:
                for name in METRICS:
                    a, b = draws[child][name][-1], draws[parent][name][-1]
                    gaps[child + "-" + parent][name].append(None if a is None or b is None else a - b)
    return dict(clusters=len(clusters), equal_game=equal,
                rates={arm: {metric: interval(samples[metric], profile, len(clusters)) for metric in METRICS}
                       for arm, samples in draws.items()},
                paired_percentage_points={
                    pair: {metric: interval(samples[metric], profile, len(clusters)) for metric in METRICS}
                    for pair, samples in gaps.items()})


class Totals:
    def __init__(self, games, arms, plan):
        self.arms = arms
        self.plan = plan
        self.pairs = [(a, b) for a, b in plan["pairs"] if a in arms and b in arms]
        self.breakdown = {scope: {name: defaultdict(Counter) for name in games} for scope in plan["scopes"]}
        self.first = {}
        self.families = Families(games)

    def add(self, name, item, outputs, reply, truth, scopes):
        counts = {arm: score(out, truth, reply) for arm, out in outputs.items()}
        for a, b in self.pairs:
            key = a + "-" + b
            counts[key] = contrast(outputs, counts, a, b, truth)
            if counts[key]["changed_predictions"]:
                for scope in scopes:
                    self.first.setdefault(scope, {}).setdefault(key, dict(
                        capture=name, step=item.step, command=item.command, changes=dict(counts[key])))
        for scope in scopes:
            for arm, c in counts.items():
                self.breakdown[scope][name][arm].update(c)
        return counts

    def report(self):
        result = {}
        for scope, games in self.breakdown.items():
            total = defaultdict(Counter)
            by_family = defaultdict(lambda: defaultdict(Counter))
            for name, metrics in games.items():
                for arm, counts in metrics.items():
                    total[arm].update(counts)
                    by_family[self.families.names[name]][arm].update(counts)
            comparisons = {}
            for child, parent in self.pairs:
                key = child + "-" + parent
                pair = total[key]
                for a, b, field in (("fixed", "broken", "exact"), ("new_hits", "lost_hits", "hits"),
                                    ("new_wrong", "removed_wrong", "wrong")):
                    require(pair[a] - pair[b] == total[child][field] - total[parent][field],
                            f"paired {field} mismatch")
                comparisons[key] = dict(pair, first_difference=self.first.get(scope, {}).get(key))
            result[scope] = dict(
                methods={arm: summary(total[arm], self.plan["percent"]) for arm in self.arms},
                comparisons=comparisons, by_game=games, by_family=by_family,
                uncertainty=family_estimates(games, self.families, self.arms, self.pairs, self.plan["bootstrap"]))
        return result
