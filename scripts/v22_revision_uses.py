"""Rebuild a projection's origin, training, withdrawal and use on public inputs.

No solver or game request is made. A deletion below holds the command and
history fixed. It never assigns a result to an action that was not taken.
"""

from types import SimpleNamespace

import numpy as np

from scripts.v22_generated_reads import Prefix
from scripts.v22_motion_revisions import partition, project
from scripts.v22_operational import digest, require


def first_demand(history, anchor):
    """Unchanged positions never win. Group only sites with observed net edits."""
    labels = {}
    for i, (_, _, frame, frames, _) in enumerate(history):
        left = np.asarray(frame, dtype=np.uint8).ravel()
        right = np.asarray(frames[-1], dtype=np.uint8).ravel()
        for j in np.flatnonzero(left != right).tolist():
            labels.setdefault(j + 1, []).append((i, int(left[j]) * 256 + int(right[j])))
    if not labels:
        return None
    groups = {}
    for site, word in labels.items():
        groups.setdefault(tuple(word), []).append(site)

    def priority(word):
        constant = len(word) == len(history) and len({val for _, val in word}) == 1
        return not constant, len(groups[word]), -min(groups[word])

    chosen = max(groups, key=priority)
    site, token = min(groups[chosen]), chosen[0][1]
    binding = digest(["position", [64, 64], site])
    effect = digest(["write", token])
    return dict(
        site=site,
        token=token,
        binding=binding,
        effect=effect,
        scope=digest([1, anchor, binding, effect]),
    )


def effect_at(history, target):
    row, col = divmod(target["site"] - 1, 64)
    answers = []
    for _, _, prior, frames, _ in history:
        x, y = prior[row][col], frames[-1][row][col]
        answers.append(bool(x != y and x * 256 + y == target["token"]))
    return answers


def claim(target, version, predicate, side):
    return "implication/" + digest(
        [target["scope"], "endpoint", version, predicate, target["effect"], side]
    )


def pair(target, trial):
    return [
        claim(target, trial, "projection/" + trial, s)
        for s in ("necessary", "sufficient")
    ]


def value(prefix, i, port):
    x = prefix.value(i, tuple(port))
    return None if x < 0 else int(x)


def project_readings(columns, answers, query, limit):
    return project(list(zip(*columns, strict=True)), answers, query, limit=limit)


def selection(prefix, answers, target, limit, repairs):
    # Derive the observed distinguishing ports before opening the sealed graph.
    selected = dict.fromkeys([(0, 0), (0, target["site"])][:limit])
    first = {}
    for i, sample in enumerate(prefix.samples):
        j = first.setdefault(sample.command, i)
        if answers[i] == answers[j]:
            continue
        for port in prefix.ports(j, i):
            if len(selected) == limit:
                break
            selected[port] = None
        if len(selected) == limit:
            break
    for trial in repairs:
        for label in trial["names"]:
            selected[tuple(map(int, label.split("/")))] = None
    return sorted(selected)


def live_rule(rule, prefix, i):
    status = True
    for term in rule["terms"]:
        family = set()
        for a, b, k in term["aliases"]:
            x = value(prefix, i, (a, b))
            family.add(None if x is None else x == k)
        require(len(family) == 1, "different readings behind a graph alias")
        test = family.pop()
        if test is None and status:
            status = None
        elif test is not None and test is not term["required"]:
            status = False
    if status is None:
        return None
    return int(status != rule["necessary"])


def boundaries(nodes, crossed):
    lookup = {n[0]: n for n in nodes}
    losses = []
    missing = False
    for idx in crossed:
        todo = ["condition"]
        checked = set()
        for key in todo:
            if key in checked:
                continue
            checked.add(key)
            name, parents, column, x, _ = lookup[key]
            if column[idx] is None or x is None:
                missing = True
            elif column[idx] == x:
                for parent in parents:
                    _, _, values, y, _ = lookup[parent]
                    if y is None or values[idx] is None:
                        missing = True
                    elif y == values[idx]:
                        todo.append(parent)
                    else:
                        losses.append(
                            dict(
                                i=idx + 1,
                                parent=parent,
                                child=name,
                                previous=values[idx],
                                now=y,
                            )
                        )
    return losses, missing


def consensus(records):
    yes = any(r["expects"] for r in records)
    no = any(r["excludes"] for r in records)
    return yes if yes != no else None


def result(guess, actual):
    if actual is None:
        return "incomparable"
    if guess is None:
        return "unanswered"
    return "correct" if guess == actual else "wrong"


class Origins:
    """Once per anchor. A trial is available only after its birth receipt."""

    def __init__(self):
        self.trials = {}
        self.revoked = set()
        self.target = None
        self.samples = []

    def history(self, history, initial, selected):
        for e, _, prior, frames, command in history[len(self.samples) :]:
            self.samples.append(
                SimpleNamespace(
                    event=e,
                    command=tuple(command),
                    prior=np.asarray(prior, dtype=np.uint8).ravel(),
                    windows=np.asarray(frames, dtype=np.uint8).reshape(-1, 4096),
                )
            )
        require(
            len(self.samples) == len(history)
            and (not history or self.samples[-1].event == history[-1][0]),
            "unannounced anchor change",
        )
        return Prefix(
            self.samples, np.asarray(initial, dtype=np.uint8), tuple(selected)
        )

    def prospective(self, prefix, h, records, definitions, available):
        """Account for all available versions, including unissued alternatives."""
        target = h["target"]
        rows = {(r["needs"], tuple(r["command"])): r for r in records}
        require(len(rows) == len(records), "duplicate binding")
        retry = []
        revision = set()
        cache = {}
        registered = []
        for trial in sorted(available):
            b = available[trial]
            cmd = b["command"]
            q = prefix.with_command(tuple(cmd))
            needs, ensures = pair(target, trial)
            row = rows.get((needs, tuple(cmd)))
            require(
                row is not None
                and row["ensures"] == ensures
                and (row["binding"], row["effect"]) == (b["binding"], b["reader"]),
                "wrong revision scope",
            )
            path = sorted({trial, *b["events"], *b["groups"]})
            paths = {
                side: [] if key in self.revoked else [path]
                for side, key in zip(
                    ("necessary", "sufficient"), (needs, ensures), strict=True
                )
            }
            require(row["paths"] == paths, "altered revision proof or revival")
            ports = [tuple(map(int, name.split("/"))) for name in b["names"]]
            query = [value(q, len(q.samples), k) for k in ports]
            limit = h["options"]["work"]
            key = digest([b["columns"], b["answers"], query, limit])
            if any(query[i - 1] is None for i in b["used"]):
                status, guess = "missing_read", None
            else:
                if key not in cache:
                    cache[key] = project_readings(
                        b["columns"], b["answers"], query, limit
                    )
                proof = cache[key]
                status = proof["status"]
                guess = bool(proof["answer"]) if status == "defined" else None
            registered.append(
                dict(id=trial, mode="revision", status=status, command=cmd)
            )
            cond = 2 if guess is None else int(not guess)
            yes = cond == 0 and bool(paths["sufficient"])
            no = cond == 1 and bool(paths["necessary"])
            require(
                row["condition"] == cond
                and row["expects"] is yes
                and row["excludes"] is no,
                "replayed projection differs from frozen condition",
            )
            revision.add(needs)
            if tuple(cmd) == prefix.command:
                retry.append(
                    dict(trial=trial, status=status, guess=guess if yes or no else None)
                )
        require(
            [d for d in definitions if d["mode"] == "revision"] == registered,
            "unregistered or missing projection",
        )
        return retry, revision

    def graphs(self, prefix, h, definitions, ports, answers):
        cmd = prefix.command
        if not h["options"]["structural"] or cmd[0] == 7:
            return {}
        n = len(answers)
        labels = [f"{a}/{b}" for a, b in ports]
        columns = [[value(prefix, i, k) for i in range(n + 1)] for k in ports]
        joint = partition(zip(*columns, strict=True))
        shared = [["joint", [], joint[:-1], joint[-1], False]]
        shared.extend(
            [a, ["joint"], v[:-1], v[-1], True]
            for a, v in zip(labels, columns, strict=True)
        )
        out = {}
        t = h["target"]
        for d in definitions:
            rule = d.get("formula")
            if d["mode"] == "revision":
                continue
            scope = d["id"]
            require(
                scope == claim(t, "1", digest(rule), d["mode"])
                and scope not in self.revoked,
                "different or refuted source rule",
            )
            current = live_rule(rule, prefix, n)
            if current != int(d["mode"] == "sufficient"):
                continue
            used = list(
                dict.fromkeys(
                    f"{a}/{b}" for term in rule["terms"] for a, b, _ in term["aliases"]
                )
            )
            require(set(used) <= set(labels), "unregistered parent of predicate")
            known = [live_rule(rule, prefix, i) for i in range(n)]
            nodes = [*shared, ["condition", used, known, current, False]]
            origin = dict(
                ticket=h["directions"],
                scope=scope,
                binding=t["binding"],
                command=list(cmd),
                top="condition",
                events=h["inputs"][1:],
                groups=h["sources"],
                outputs=answers,
                reader=t["effect"],
            )
            out[scope] = (origin, nodes, digest([origin, nodes]))
        return out

    def trace_origin(self, paid, graph, limit):
        ident, nodes, seal = graph
        event = paid["event"]
        y = paid["measured"]
        condition = nodes[-1]
        prior = ident["outputs"]
        require(
            type(y) is bool and event not in ident["events"], "no paid counterexample"
        )
        crossed = [i for i, a in enumerate(prior) if a != y]
        losses, missing = boundaries(nodes, crossed)

        def proof(reason, body=None, *, carry=True):
            uid = digest(body) if body else None
            return (
                dict(
                    scope=ident["scope"],
                    reason=reason,
                    trial=uid,
                    affected=[ident["scope"]],
                    losses=losses if carry else [],
                    evidence=ident["events"],
                    graph=seal,
                ),
                body,
            )

        if not any(condition[2][i] == condition[3] for i in crossed):
            return proof("missing_read" if missing else "rule_refuted", carry=False)
        candidates = [r for r in nodes if r[4]]
        if not candidates:
            return proof("no_read")
        names = [r[0] for r in candidates]
        columns = [[*r[2], r[3]] for r in candidates]
        query = [r[3] for r in candidates]
        answers = list(map(int, [*prior, y]))
        fit = project_readings(columns, answers, query, limit)
        if fit["status"] != "defined":
            return proof("limited" if fit["status"] == "limited" else "unresolved")
        require(fit["answer"] == int(y), "repair lost the initiating example")
        used = sorted(
            {
                i
                for p in fit["alternatives"]
                for k in p["key"]
                for i in fit["aliases"][k - 1]
            }
        )
        body = dict(
            scope=ident["scope"],
            graph=seal,
            columns=columns,
            answers=answers,
            names=names,
            events=[*ident["events"], event],
            groups=[*ident["groups"], paid["group"]],
            used=used,
            binding=ident["binding"],
            reader=ident["reader"],
            command=ident["command"],
        )
        return proof("trial", body)

    def inspect(self, offer, paid, history, initial):
        h = offer["issue"]["header"]
        target = h.get("target")
        opts = h["options"]
        cmd = paid["selected"]
        if any(c[0] != 7 for c in h["menu"]):
            if self.target is None:
                self.target = first_demand(history, h["anchor"])
            require(
                self.target == target, "target does not follow from the public prefix"
            )
        if target is None:
            require(
                not (
                    paid["retry"]
                    or paid["traces"]
                    or offer.get("graphs")
                    or offer.get("definitions")
                ),
                "unissued revision",
            )
            return None
        binding, effect = target["binding"], target["effect"]
        definitions = offer["definitions"]
        require(
            h["programs"] == [d["id"] for d in definitions]
            and h["directions"] == digest(offer["conditions"]),
            "different frozen hypothesis",
        )
        prefix = self.history(history, initial, cmd)
        answers = effect_at(history, target)
        menu = [c for c in h["menu"] if c[0] != 7]
        available = {
            k: b
            for k, b in self.trials.items()
            if b["command"] in menu
            and (b["binding"], b["reader"]) == (binding, effect)
            and not self.revoked.issuperset(pair(target, k))
        }
        ports = selection(prefix, answers, target, opts["readers"], available.values())
        require(
            h["ports"] == list(map(list, ports)),
            "absent or injected distinguishing variable",
        )
        records = offer["conditions"]["records"]
        retry, revisions = self.prospective(prefix, h, records, definitions, available)
        graphs = self.graphs(prefix, h, definitions, ports, answers)
        seals = {k: p[2] for k, p in graphs.items()}
        require(
            seals == {e["key"]: e["seal"] for e in offer["graphs"]}
            and [[k, seals[k]] for k in sorted(seals)]
            == offer["issue"]["order"]["signatures"],
            "different projection graph",
        )
        for z in retry:
            b = self.trials[z["trial"]]
            require(
                paid["event"] not in b["events"],
                "a counterexample cannot confirm its repair",
            )
            used = z["guess"] is not None and paid["comparable"]
            z["independent"] = bool(
                used and paid["fresh"] and paid["group"] not in b["groups"]
            )
            z["hit"] = (z["guess"] == paid["measured"]) if used else None
        require(
            digest(retry) == digest(paid["retry"]),
            "replayed projection use did not match receipt",
        )
        expected = []
        for fact in paid["facts"]:
            key = fact["scope"]
            require(fact["graph"] == seals.get(key), "unbound denial")
            if fact["outcome"] != "refuted" or key not in graphs:
                continue
            trace, body = self.trace_origin(paid, graphs[key], opts["work"])
            expected.append(trace)
            if body is not None:
                ident = trace["trial"]
                require(ident not in self.trials, "repeated trial origin")
                self.trials[ident] = body
        require(
            digest(expected) == digest(paid["traces"]),
            "unreproducible revision or first loss",
        )
        self.revoked.update(paid["denied"])
        issued = [r for r in records if r["command"] == cmd]
        direct = [r for r in issued if r["needs"] not in revisions]
        raw = consensus(direct)
        require(consensus(issued) is paid["prediction"], "different effective vote")
        actual = paid["measured"]
        return dict(
            graphs=len(graphs),
            available=len(available),
            reused=len(retry),
            voters=[z["trial"] for z in retry if z["guess"] is not None],
            without=raw,
            positive=actual,
            change=raw is not paid["prediction"],
            pair=[result(raw, actual), result(paid["prediction"], actual)],
        )
