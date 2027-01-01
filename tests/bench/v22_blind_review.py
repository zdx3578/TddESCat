"""Reconstruct every denominator, identify actual consumption and retain unknowns."""

from collections import Counter, defaultdict
import argparse
import gzip
from hashlib import sha256
import subprocess
import json
from pathlib import Path

from scripts.v22_answer_balance import Balance, verdict
from tests.bench.v21_unseen_protocol import (
    RESET,
    Issue,
    canonical,
    digest,
    events,
    require,
    save,
    validate_reply,
)
from tests.bench.v22_directed_live import Schedule, grid_to_screen, sha, ROOT, git
from tests.bench.v22_blind import archived, separation, specification, sources
from tests.bench.v22_blind_terms import Predictions
from tests.bench.v22_path_controls import compare as manual, point
from tests.bench.v22_path_report import compare, paid as paid_paths
from tests.bench.v22_path_study import count_trial


def previous(prior, cmd):
    return sha([prior.image.hex(), cmd])


def index(config, output):
    keys = set()
    report = {}
    for batch in config["config"]["history"]:
        meta = archived(batch)
        counts = Counter()
        for file in meta:
            prior = None
            stream = events(file)
            for item in stream:
                require(isinstance(item, Issue), "swapped record")
                if item.command != RESET:
                    require(prior is not None, "missing anchor")
                    key = previous(prior, item.command)
                    counts["repeated"] += key in keys
                    keys.add(key)
                    counts["total"] += 1
                prior = next(stream)
        report[batch] = dict(counts=counts, files=sha({f.name: v for f, v in meta.items()}))
        print(batch, counts, len(keys), flush=True)
    save(output, dict(history=report, inputs=sorted(keys), version=1))


def fibres(raw):
    table = defaultdict(list)
    for i, v in enumerate(raw):
        table[str(v)].append(divmod(i, 64))
    return table


def offsets(a, b):
    if len(a) != len(b) or not a:
        return None
    x, y = a[0]
    u, v = b[0]
    d, e = u - x, v - y
    if all(i + d == m and j + e == n for (i, j), (m, n) in zip(a, b)):
        return d, e
    return None


def moved(points, shift):
    if shift is None:
        return None
    delta, epsilon = shift
    result = [(x + delta, y + epsilon) for x, y in points]
    return sha(result) if all(0 <= i < 64 and 0 <= j < 64 for i, j in result) else None


def projected(before, receipt):
    group = receipt["production"]
    if not group or group["cells"] is None:
        return None
    pixels = bytearray(before.image)
    locations = set()
    for k, v in group["cells"]:
        require(
            0 <= k < len(pixels) and k not in locations and v != pixels[k] and 0 <= v < 256, "bad projection"
        )
        pixels[k] = v
        locations.add(k)
    return fibres(pixels)


def control_hash(data):
    return sha(
        [data[k] for k in ("before", "panel", "selected", "baseline", "served", "changed", "queries")]
        + [
            data["order"]["choice"]["question"],
            data["order"]["served"],
            data["order"]["round"],
            data["order"]["ranking_ready"],
        ]
    )


def verify_offer(n, groups, prior, base, commands, packet):
    d = packet["dispatch"]
    require(
        sha(d) == packet["seal"]
        and n == d["event"]
        and list(map(list, commands)) == d["commands"]
        and list(base) == d["base"],
        "changed offer",
    )
    ballot = d["ballot"]
    data = ballot["data"]
    cmd = grid_to_screen(d["command"], prior)
    probe = separation(d["offers"]["learn"]["offers"])
    require(
        d["panel"] == data["panel"] == sha(d["offers"]["learn"])
        and data["selected"] == d["command"]
        and data["baseline"] == d["base"]
        and data["changed"] is (cmd != base)
        and cmd in commands
        and (cmd == base or probe and list(cmd) == probe["command"])
        and probe == d["probe"]
        and control_hash(data) == ballot["seal"],
        "unbound choice",
    )
    order = data["order"]
    accepted = [x for x in order["contracts"] if x["reason"] == "test_constructed_effect_output"]
    require(
        len(accepted) == int(data["served"])
        and set(order["served"]) == {x["question"] for x in order["contracts"]}
        and (cmd == base or accepted),
        "inconsistent admission",
    )
    if accepted:
        require(
            probe
            and probe["command"] == list(cmd)
            and [x["answer"] for x in data["queries"]] == probe["answers"]
            and {x["query_ref"] for x in data["queries"]} == set(accepted[0]["queries"]),
            "detached alternatives",
        )
    table = fibres(prior.image)
    for group in groups:
        request = d["offers"][group]
        require(
            request["event"] == n and [tuple(o["command"]) for o in request["offers"]] == commands,
            "different legal commands",
        )
        (row,) = [x for x in request["offers"] if tuple(x["command"]) == cmd]
        require(table.keys() == d["answers"][group].keys() == row["fibres"].keys(), "lost role")
        for k, state in row["fibres"].items():
            outcomes = state["alternatives"]
            expected = outcomes[0] if len(outcomes) == 1 and not state["undefined"] else None
            require(
                d["answers"][group][k] == expected
                and (state["state"] != "prior" or expected == sha(table[k])),
                "withheld or changed answer",
            )
            if group == "cut":
                require(state.get("method") is None, "method leaked into cut")
    compare(d["diagrams"]["learn"], d["diagrams"]["cut"])
    require(
        d["diagrams"]["learn"]["before"] == sha([[64, 64], list(prior.image)])
        and d["diagrams"]["learn"]["cmd"] == list(cmd),
        "wrong input for extension",
    )
    return cmd


def verify_views(start, answer, actor, settled, seen):
    n = actor["event"]
    require(n == settled["event"], "wrong payment")
    for d in actor["diagrams"]:
        x, y = d["inputs"], d["outputs"]
        require(
            len(x) == len(y) > 0 and d["factor"] == (y if len(set(zip(x, y))) == len(set(x)) else None),
            "noncommuting table",
        )
    for z in actor["plans"]:
        require(
            z["id"] == sha({k: v for k, v in z.items() if k != "id"})
            and all(0 < i < n for i in z["evidence"]),
            "postdated program",
        )
        seen[z["id"]] = z
    cols = list(start.image)
    frames = settled["changes"]
    require(len(frames) * len(cols) == len(answer.pixels), "incomplete windows")
    for k, edits in enumerate(frames):
        touched = set()
        for j, old, new in edits:
            require(
                0 <= j < len(cols) and j not in touched and cols[j] == old and old != new, "invented edit"
            )
            touched.add(j)
            cols[j] = new
        require(bytes(cols) == answer.pixels[k * len(cols) : (k + 1) * len(cols)], "different public path")
    for r in settled["settlements"].values():
        if r["plan"]:
            require(r["plan"] in seen, "unsealed plan")


class Origins:
    def __init__(self):
        self.proofs = {}
        self.methods = {}
        self.invalid = set()
        self.cost = Counter()
        self.plan = {"learn": {}, "cut": {}}
        self.events = {}
        self.roots = {}
        self.targeted = []
        self.predictions = {}

    def track(self, n, site, statement, input_id, training):
        self.events[n] = input_id
        if statement["kind"] == "demonstration":
            w = statement["example"]
            require(
                w["event"] == n and w["site"] == site and w["id"] in self.plan["learn"],
                "unregistered example",
            )
            parent = self.plan["learn"][w["id"]]
            require(parent["event"] <= n and w["via"] == parent.get("method"), "wrong parent")
            self.roots[w["id"]] = {self.events[i] for i in [*parent["evidence"], n]}
            if w["via"]:
                self.roots[w["id"]].update(self.roots[w["via"]])
            self.proofs[w["id"]] = w
        elif statement["kind"] == "withdraw":
            key = statement["method"]
            require(
                statement["event"] == n and key in self.methods and key not in self.invalid,
                "unknown withdrawn template",
            )
            self.invalid.add(key)
        else:
            require(statement["kind"] == "generate", "unknown source event")
            z = statement["method"]
            parents = z["parents"]
            left, right = [self.proofs[p] for p in parents[:2]]
            roots = [set(w["sources"]) for w in (left, right)]
            require(
                parents == [left["id"], right["id"]] + [p for p in (right["via"], left["via"]) if p]
                and z["depth"] == 1 + max((self.methods[m]["depth"] for m in parents[2:]), default=0)
                and z["created"] == n
                and z["id"] == sha([parents, z["template"]])
                and not roots[0] & roots[1]
                and sorted(roots[0] | roots[1]) == z["sources"]
                and not self.invalid.intersection(parents),
                "overlapping methods or missing source",
            )
            self.roots[z["id"]] = set.union(*(self.roots[x] for x in parents))
            independent = self.roots[parents[0]].isdisjoint(self.roots[parents[1]]) and all(
                self.methods[p]["distinct"] for p in parents[2:]
            )
            self.methods[z["id"]] = dict(z, distinct=independent, old=bool(training & self.roots[z["id"]]))

    def observe(self, site, game, n, packet, payment, group, training, prior, answer, rows):
        self.events[n] = group
        if not prior.aligned:
            self.predictions = {}
        inputs = fibres(prior.image)
        for k in ("learn", "cut"):
            actor = packet["offers"][k]
            settled = payment["transitions"][k]
            verify_views(prior, answer, actor, settled, self.plan[k])
            if k not in self.predictions:
                self.predictions[k] = Predictions()
            self.predictions[k].verify(
                site, actor, settled, packet["command"], inputs, self.plan[k], k == "cut"
            )
            if k == "cut":
                require(
                    not settled["learning"] and all(not t.get("method") for t in actor["plans"]),
                    "knowledge crossed cut",
                )
            else:
                for label, results in settled["settlements"].items():
                    pid = results["plan"]
                    if not pid:
                        continue
                    plan = self.plan[k][pid]
                    mid = plan.get("method")
                    if mid:
                        source = self.methods[mid]
                        require(
                            site not in source["sources"]
                            and source["created"] < n
                            and mid not in self.invalid,
                            "invalid use",
                        )
                        edges = {self.events[i] for i in plan["evidence"]}
                        alternatives = sorted({mid for path in plan["paths"] for mid in path})
                        require(
                            all(
                                x in self.methods
                                and x not in self.invalid
                                and site not in self.methods[x]["sources"]
                                and self.methods[x]["created"] < n
                                for x in alternatives
                            ),
                            "stale alternative",
                        )
                        self.targeted.append(
                            dict(
                                game=game,
                                site=site,
                                event=n,
                                fibre=label,
                                plan=pid,
                                method=mid,
                                distinct=source["distinct"]
                                and edges.isdisjoint(self.roots[mid])
                                and group not in self.roots[mid] | edges,
                                alternatives=alternatives,
                                previous=source["old"] or bool(edges & training) or group in training,
                                fresh=settled["fresh"] and results["new_input"],
                                input=group,
                                answer=rows[label]["learn"],
                                without=rows[label]["cut"],
                                method_depth=source["depth"],
                                parents=source["parents"],
                            )
                        )
                for statement in settled["learning"]:
                    if statement["kind"] == "demonstration":
                        w = statement["example"]
                        s = settled["settlements"][str(w["port"][1])]
                        require(
                            w["port"][0] == packet["command"]
                            and w["id"] == s["plan"]
                            and s["new_input"]
                            and settled["fresh"]
                            and s["verdict"] == "right",
                            "unpaid demonstration",
                        )
                    self.cost[statement["kind"]] += 1
                    self.track(n, site, statement, group, training)


class Baselines:
    def __init__(self):
        self.last = {}
        self.tables = defaultdict(set)

    def forecast(self, fibre, command, points):
        hits = self.tables.get((fibre, command, tuple(points)), set())
        return dict(
            hold=sha(points),
            lookup=next(iter(hits)) if len(hits) == 1 else None,
            shift=moved(points, self.last.get((fibre, command))),
        )

    def record(self, fibre, cmd, old, new):
        self.tables[fibre, cmd, tuple(old)].add(sha(new))
        self.last[fibre, cmd] = offsets(old, new)


def issued(d, p, prior, reply):
    control = p["control"]
    verdicts = control["outcome"]
    ballot = d["ballot"]
    item = ballot["data"]
    require(
        verdicts["seal"] == ballot["seal"] and verdicts["valid"] is (item["served"] and reply.aligned),
        "unbound admission",
    )
    observed = fibres(reply.image)
    checks = verdicts["checks"]
    if verdicts["valid"]:
        require(item["queries"] and item["selected"] == d["command"], "missing query")
        for check, q in zip(checks, item["queries"], strict=True):
            answer = sha(observed.get(str(q["label"]), []))
            require(
                check
                == dict(
                    query_ref=q["query_ref"],
                    observed=answer,
                    status="supported" if answer == q["answer"] else "refuted",
                ),
                "wrong feedback",
            )
    else:
        require(not checks, "confusing refusal with response")
    current = fibres(prior.image)
    if not reply.aligned:
        require(
            all(not x["settlements"] for x in p["transitions"].values())
            and all(not x["measured"] for x in p["diagrams"].values()),
            "unlicensed endpoint",
        )
    else:
        for a in p["transitions"].values():
            require(a["settlements"].keys() == current.keys(), "missing settlement")
    return current, observed


def forecasts(d, p, prior, reply, history, totals, game, new):
    x, y = issued(d, p, prior, reply)
    if not reply.aligned:
        return {}
    control = d["control"]
    revision = projected(prior, control)
    cmd = tuple(d["command"])
    records = {}
    for k, pts in x.items():
        actual = sha(y.get(k, []))
        observed = control["special"].get(k)
        interval = None if observed is None else observed["answer"]
        answers = dict(
            history.forecast(k, cmd, pts),
            finite=None if interval is None else sha(interval),
            revision=None if revision is None else sha(revision.get(k, [])),
        )
        for arm, a in p["transitions"].items():
            pred = d["answers"][arm][k]
            z = a["settlements"][k]
            require(actual == z["actual"] and verdict(pred, actual) == z["verdict"], "false fibre verdict")
            answers[arm] = pred
        for label, ans in answers.items():
            totals["learn-" + label].record(game, ans, answers["learn"], actual)
            if new:
                totals["new-" + label].record(game, ans, answers["learn"], actual)
        history.record(k, cmd, pts, y.get(k, []))
        records[k] = {label: verdict(ans, actual) for label, ans in answers.items()}
    return records


def read(path):
    return json.loads(path.read_bytes())


def records(folder):
    registration = read(folder / "registration.json")
    spec = registration["declaration"]
    logs = [json.loads(line) for line in (folder / "progress.jsonl").read_bytes().splitlines()]
    require(registration["seal"] == sha(spec), "wrong registration")
    return spec, logs


def old_inputs(config, archive, pilot):
    # This index is available only to the reviewer. The six history pins
    # include the source blob hashes. Replaying index() must give the same bytes.
    pinned = config["config"]
    require(digest(archive) == pinned["index_sha256"], "different historical baseline")
    old = read(archive)
    require(set(old["history"]) == set(pinned["history"]) and old["version"] == 1, "missing batches")
    keys = set(old["inputs"])
    spec, logs = records(pilot)
    sealed = read(pilot / "completed.json")
    require(
        sealed
        == dict(complete=True, seal=sha(spec), count=200, receipts=pinned["pilot_receipts"], steps=1000)
        and sha(logs) == sealed["receipts"]
        and len(logs) == sealed["count"],
        "unsealed pilot",
    )
    for entry in logs:
        f = pilot / "public" / (entry["game"] + "-" + str(entry["arm"]) + ".jsonl.gz")
        require(digest(f) == entry["raw"], "changed reference")
        count = 0
        with gzip.open(f, "rb") as stream:
            for row in map(json.loads, stream):
                if row["kind"] in ("anchor", "receipt"):
                    img = bytes(v for line in row["value"]["frame"][-1] for v in line)
                if row["kind"] == "dispatch":
                    keys.add(sha([img.hex(), row["value"]["offer"]["command"]]))
                    count += 1
        require(count == entry["counts"]["steps"], "missing reference dispatch")
    return keys


def registered(folder):
    spec, logs = records(folder)
    pin = spec["build"]
    require(
        len(pin) == 40
        and all(ch in "abcdef0123456789" for ch in pin)
        and git("rev-parse", pin + "^{tree}") == spec["tree"],
        "wrong build",
    )
    if not spec["history"]:
        require(
            spec["stage"] in ("diagnosis", "public50")
            and all(spec[k] == v for k, v in specification(spec["stage"]).items()),
            "invalid protocol",
        )
        require(
            set(spec["sources"]) == {str(p.relative_to(ROOT)) for p in sources()},
            "different reviewer or learner",
        )
        for name, stamp in spec["sources"].items():
            blob = subprocess.check_output(["git", "show", pin + ":" + name], cwd=ROOT)
            require(sha256(blob).hexdigest() == stamp == digest(ROOT / name), "different source")
    require(
        [r["game"] for r in logs] == spec["slots"]
        and len(logs) == 25
        and not spec["control"]
        and read(folder / "completed.json")
        == dict(
            complete=True,
            seal=sha(spec),
            games=len(logs),
            steps=sum(r["steps"] for r in logs),
            receipts=sha(logs),
        )
        and {f.name for f in (folder / "public").iterdir()} == {g + ".jsonl.gz" for g in spec["slots"]},
        "missing sessions",
    )
    return spec, logs


def replay(path, identity, slot, start):
    number = when = 0
    prior = None
    schedule = None if identity["history"] else Schedule(identity["config"]["study"], slot)
    with gzip.open(path, "rb") as stream:

        def take(kind):
            nonlocal when
            line = stream.readline()
            require(bool(line), f"missing {kind} at {number}")
            r = json.loads(line)
            require(
                r["kind"] == kind
                and r["number"] == number
                and r["time_ns"] >= when
                and line == canonical(r) + b"\n",
                "changed sequence",
            )
            when = r["time_ns"]
            return r["value"]

        while number < identity["steps"] and not (prior and prior.current[0] == "WIN"):
            if not prior or prior.current[0] == "GAME_OVER":
                require(take("reset") == {}, "wrong anchor")
                prior = validate_reply(take("anchor"), Issue(number, RESET, {}), prior)
            number += 1
            packet = take("dispatch")
            if schedule:
                choices, base = schedule.offer(prior)
            else:
                base = grid_to_screen(packet["dispatch"]["command"], prior)
                choices = [base]
            n = start + number
            cmd = verify_offer(n, identity["config"]["groups"], prior, base, choices, packet)
            answer = validate_reply(take("receipt"), Issue(number, cmd, {}), prior)
            paid = take("paid")
            p = paid["payment"]
            d = packet["dispatch"]
            require(
                paid["seal"] == packet["seal"]
                and p["aligned"] is answer.aligned
                and set(p["transitions"]) == set(p["diagrams"]) == set(d["offers"]) == {"learn", "cut"}
                and all(
                    x["event"] == n
                    for x in (p, p["control"], d["control"], *p["diagrams"].values(), *d["diagrams"].values())
                ),
                "misplaced payment",
            )
            yield number, prior, answer, packet, paid
            prior = answer
        require(stream.read(1) == b"", "unexpected tail")


def group_balance(pair):
    # Jackknife over tasks, retaining the effect in correct answers.
    values = [group["net_correct"] for group in pair["groups"].values()]
    rolled = pair["all"]["net_correct"]
    return [rolled - max(values), rolled - min(values)] if values else None


def movement(before, after):
    if not before or len(before) != len(after):
        return None
    y, x = after[0]
    dy, dx = offsets(before, after) or (None, None)
    return [x, y] if dy is not None and dx is not None else None


def check_votes(data, outcome):
    if not outcome["learning"]:
        return
    for xs, ys, factor in outcome["native"]:
        require(
            len(xs) == len(ys) > 0 and factor == (ys if len(set(zip(xs, ys))) == len(set(xs)) else None),
            "invalid guard factor",
        )
    judgments = []
    for label, (plan, decision) in data["plans"].items():
        diagnosis = outcome["measured"][label]["diagnosis"]
        target = diagnosis["status"]
        dropped = []
        require(len(plan["laws"]) == len(decision["ballots"]), "missing guard tests")
        for i, record in enumerate(decision["ballots"]):
            require(i == record["index"], "reordered laws")
            yes = no = False
            for vote in record["votes"]:
                condition = vote["condition"]
                side = vote["side"]
                require(
                    side in ("necessary", "sufficient") and type(condition) is bool, "unguarded direction"
                )
                yes |= condition and side == "sufficient"
                no |= not condition and side == "necessary"
                if target in ("different_support", "unrepresented"):
                    paid = "unmeasured"
                else:
                    observed = i not in diagnosis["blockers"]
                    trigger, result = (condition, observed) if side == "sufficient" else (observed, condition)
                    paid = "not_triggered" if not trigger else "support" if result else "refuted"
                judgments.append([int(label), i, vote["program"], side, paid])
            if no and not yes:
                dropped.append(i)
            require(record["disputed"] is (yes and no), "erased counterclaim")
        remaining = set(range(len(plan["choices"])))
        for i, law in enumerate(plan["laws"]):
            if i not in dropped:
                remaining.intersection_update(law["feasible"])
        value = plan["choices"][min(remaining)] if len(remaining) == 1 else None
        expected = dict(remaining=sorted(remaining), answer=None if value == "outside" else value)
        require(dropped == decision["dropped"] and expected == decision["guarded"], "incorrect removal")
    require(
        sorted(map(canonical, judgments)) == sorted(map(canonical, outcome["learning"]["judgments"])),
        "missing directional payment",
    )


def check_path(d, p, prior, answer, meter, balances, changes, tasks, game, unique):
    a, b = (p["diagrams"][k] for k in ("learn", "cut"))
    original, cut = (d["diagrams"][k] for k in ("learn", "cut"))
    check_votes(original, a)
    check_votes(cut, b)
    paid_paths(a, b, original, cut, game, balances["paths"], balances["paths-fresh"], changes, tasks)
    count_trial(meter, original, a)
    require((a["learning"] is not None) == answer.aligned, "different diagram boundary")
    if answer.aligned and original["plans"]:
        before, after = map(fibres, (prior.image, answer.image))
        for key, (plan, rule) in original["plans"].items():
            dst = movement(before[key], after.get(key, []))
            require(
                dst == a["measured"][key]["actual"] and plan["source"] == list(reversed(before[key][0])),
                "wrong endpoint",
            )
            actual = dst if dst is not None else "outside_domain"
            main = rule["guarded"]["answer"]
            if unique:
                balances["new-paths"].record(game, cut["plans"][key][1]["guarded"]["answer"], main, actual)
            for mask, z in manual(plan, rule)["arms"].items():
                alt = z["answer"]
                balances["manual-" + str(mask)].record(
                    game, alt, point(main), point(actual) if dst else actual
                )


def selected(d, arm):
    return next(o["fibres"] for o in d["offers"][arm]["offers"] if o["command"] == d["command"])


def elapsed(d, p, cost):
    for source in (d, p):
        for label in ("known_ns", "production_ns"):
            cost[label] += source["control"][label]
        cost.update(source["ns"])
        require(all(type(x) is int and x >= 0 for x in source["ns"].values()), "wrong time")


def frame_result(d, p, prior, answer, groups, game):
    if not answer.aligned:
        return
    before, after = map(fibres, (prior.image, answer.image))
    target = {name: sha(v) for name, v in after.items()}

    def result(values):
        if any(v is None for v in values.values()):
            return None
        return {k: v for k, v in values.items() if v != sha([])}

    main, without = [result(d["answers"][k]) for k in ("learn", "cut")]
    # Requires all fibres and includes new labels in the comparison.
    groups["frames-cut"].record(game, without, main, target)
    groups["frames-hold"].record(game, {key: sha(v) for key, v in before.items()}, main, target)


def admission(d):
    data = d["ballot"]["data"]
    order = data["order"]
    issued = {q["question"] for q in order["contracts"]}
    proposal = d["probe"]
    require(data["before"] == "public/" + str(d["event"] - 1), "stale decision")
    if not proposal:
        require(not data["queries"] and not data["served"], "unproposed action")
        return "no_offer"
    label, cmd, answers = [proposal[k] for k in ("fibre", "command", "answers")]
    claim = sha([d["panel"], label, cmd, answers])
    question = sha(["effect_discrimination", ["finite_relation", label, cmd, claim]])
    expected = [
        dict(
            query_ref=sha([data["before"], claim, y]),
            definition=claim,
            answer=y,
            label=label,
            holds=True,
            command=cmd,
        )
        for y in answers
    ]
    require(data["queries"] == expected and data["served"] is (question in issued), "unbound probe")
    if data["served"]:
        require(question in order["ranking_ready"], "unranked issue")
        return "changed" if data["changed"] else "same"
    return "not_selected" if question in order["ranking_ready"] else "refused"


def classified(groups, game, prior, answer, rows, d, unique):
    # A learner using a fixed fallback receives the full cost of that
    # fallback. Report program-only coverage separately on the same rows.
    if not answer.aligned:
        return
    current, actual = map(fibres, (prior.image, answer.image))
    for label, v in selected(d, "learn").items():
        mode = v["state"]
        old = sha(current[label])
        new = None if mode == "prior" else d["answers"]["learn"][label]
        truth = sha(actual.get(label, []))
        require(label in rows, "lost exposure")
        groups["programs-hold"].record(game, old, new, truth)
        if unique:
            groups["new-programs-hold"].record(game, old, new, truth)
        if new is not None and new != old:
            groups["changes-only"].record(game, old, new, truth)
            if unique:
                groups["new-changes-only"].record(game, old, new, truth)


def coverage(prior, cmd, counts, choices, rows):
    for k in range(1, 8):
        kind = "unavailable" if k not in prior.menu else "sent" if k == cmd[0] else "available_not_sent"
        counts[f"{k}/{kind}"] += 1
        if k == cmd[0]:
            counts[f"{k}/roles"] += len(choices)
            counts[f"{k}/announced"] += sum(v is not None for v in choices.values())
            counts[f"{k}/unaligned"] += int(not rows)
    for row in rows.values():
        for arm in ("learn", "cut", "hold"):
            counts[f"{cmd[0]}/{arm}/" + row[arm]] += 1
        counts[f"{cmd[0]}/{row['cut']}_to_{row['learn']}"] += 1


def review(folder, output, archive, pilot):
    spec, logs = registered(folder)
    training = old_inputs(specification(spec["stage"]), archive, pilot)
    output.mkdir(parents=True, exist_ok=False)
    origins = Origins()
    totals, work = defaultdict(Balance), Counter()
    elapsed_ns, measure, world, states = Counter(), Counter(), Counter(), Counter()
    pathcounts, paths, affected = Counter(), Counter(), []
    seen, admitted = set(), set()
    first = {}
    ids = []
    number = 0
    with gzip.open(output / "stages.jsonl.gz", "xb") as stream:
        for slot, row in enumerate(logs):
            game = row["game"]
            file = folder / "public" / (game + ".jsonl.gz")
            require(row["raw"] == digest(file), "changed public file")
            trace = []
            used = Counter()
            counters = Counter()
            start = number
            for step, prior, reply, packet, paid in replay(file, spec, slot, start):
                if step == 1 or not prior.aligned:
                    history = Baselines()
                number += 1
                d, p = packet["dispatch"], paid["payment"]
                elapsed(d, p, elapsed_ns)
                elapsed_ns.update(prepare=packet["prepare_ns"], pay=paid["pay_ns"])
                cmd = d["command"]
                key = previous(prior, cmd)
                fresh = key not in seen
                unique = fresh and key not in training
                old = key in training
                if reply.aligned:
                    require(
                        all(z["fresh"] is (key not in admitted) for z in p["transitions"].values())
                        and all(
                            t["learning"]["fresh"] is (key not in admitted) for t in p["diagrams"].values()
                        ),
                        "wrong independence",
                    )
                    admitted.add(key)
                seen.add(key)
                rows = forecasts(d, p, prior, reply, history, totals, game, unique)
                origins.observe(slot + 1, game, number, d, p, key, training, prior, reply, rows)
                check_path(d, p, prior, reply, paths, totals, affected, pathcounts, game, unique)
                frame_result(d, p, prior, reply, totals, game)
                classified(totals, game, prior, reply, rows, d, unique)
                disposition = admission(d)
                world["proposal/" + disposition] += 1
                ballots = selected(d, "learn")
                coverage(prior, cmd, used, d["answers"]["learn"], rows)
                issued = d["ballot"]["data"]
                status = p["control"]["outcome"]
                counters.update(
                    actions=1,
                    continuous=int(reply.aligned),
                    opportunities=int(d["probe"] is not None),
                    changed=int(issued["changed"]),
                    settled=int(status["valid"]),
                )
                summary = p["transitions"]["learn"]
                work.update(d["offers"]["learn"]["work"])
                work["diagrams"] += len(d["offers"]["learn"]["diagrams"])
                world.update(
                    old=old,
                    repeat=not fresh,
                    new=unique,
                    new_aligned=unique and reply.aligned,
                    aligned_frames=len(summary["changes"]) if reply.aligned else 0,
                    windows=len(summary["changes"]),
                    unobserved=not reply.aligned,
                    served=issued["served"],
                    revision_used=p["control"]["used"],
                )
                base = dict(
                    game=game,
                    slot=slot + 1,
                    event=number,
                    step=step,
                    input=key,
                    command=cmd,
                    level=reply.current[1],
                    old=old,
                    fresh=fresh,
                    independent=unique,
                )
                roles = {}
                for label, claim in summary["settlements"].items():
                    mode = claim["state"]
                    result = claim["verdict"]
                    states[mode + "/" + result] += 1
                    require(
                        claim["plan"] == ballots[label].get("plan") and mode == ballots[label]["state"],
                        "different paid plan",
                    )
                    ref = claim["plan"]
                    plan = origins.plan["learn"].get(ref)
                    view = dict(
                        fibre=label, mode=mode, plan=ref, result=rows[label], novel=claim["new_input"]
                    )
                    roles[label] = view
                    if "demand" in claim:
                        first.setdefault("demand", dict(base, **view, details=claim["demand"]))
                    if plan:
                        tag = plan.get("gap", mode + "/" + result)
                        first.setdefault(tag, dict(base, **view, program=plan))
                        if unique and claim["new_input"]:
                            first.setdefault("new/" + tag, dict(base, **view, program=plan))
                    if rows[label]["learn"] != rows[label]["cut"]:
                        ids.append(dict(base, **view))
                if d["probe"]:
                    first.setdefault("probe", dict(base, probe=d["probe"]))
                    first.setdefault("proposal/" + disposition, dict(base, probe=d["probe"], outcome=status))
                    world["probe_alternatives"] += len(d["probe"]["answers"])
                    if status["valid"]:
                        for item in status["checks"]:
                            world["probe_" + item["status"]] += 1
                if status["valid"]:
                    first.setdefault("paid", dict(base, probe=d["probe"], outcome=status))
                if issued["changed"]:
                    first.setdefault("changed", dict(base, probe=d["probe"], outcome=status))
                if p["diagrams"]["learn"]["learning"]:
                    for change in p["diagrams"]["learn"]["learning"]["changes"]:
                        first.setdefault("path/" + change["kind"], dict(base, change=change))
                for event in summary["learning"]:
                    first.setdefault("relation/" + event["kind"], dict(base, change=event))
                trace.append(
                    dict(
                        base,
                        proposal=disposition,
                        menu=prior.menu,
                        base=d["base"],
                        probe=d["probe"],
                        served=issued["served"],
                        valid=status["valid"],
                        commitment=packet["seal"],
                        aligned=reply.aligned,
                        roles=roles,
                        edits=[len(w) for w in summary["changes"]],
                        outcome=status["checks"],
                    )
                )
                if step % spec["interval"] == 0 or step == row["steps"]:
                    stream.write(canonical(dict(game=game, through=step, rows=trace, coverage=used)) + b"\n")
                    trace.clear()
                    used.clear()
            require(
                not trace
                and step == row["steps"]
                and reply.current[1] == row["progress"]
                and dict(counters) == row["counts"],
                "wrong session summary",
            )
            measure.update(counters)
            print(game, number, measure["continuous"], len(origins.methods), flush=True)
    costs = lambda arm: sum(v for k, v in elapsed_ns.items() if k.startswith("induce/" + arm + "/"))
    summaries = {}
    for name, pair in totals.items():
        cost = dict(original_ns=costs("cut"), candidate_ns=costs("learn")) if name == "learn-cut" else None
        report = pair.summarize(cost)
        report["leave_one_out_net_range"] = group_balance(report)
        summaries[name] = report
    independent = [
        r
        for r in origins.targeted
        if r["fresh"]
        and r["distinct"]
        and not r["previous"]
        and len(r["alternatives"]) == 1
        and r["answer"] != "unknown"
    ]
    report = dict(
        steps=number,
        spec=spec,
        seal=sha(spec),
        pilot_and_history=len(training),
        counts=measure,
        observations=world,
        stages=digest(output / "stages.jsonl.gz"),
        old_index=digest(archive),
        work=work,
        elapsed_ns=elapsed_ns,
        states=states,
        learning=origins.cost,
        methods=origins.methods,
        withdrawn=sorted(origins.invalid),
        attempts=origins.targeted,
        eligible=independent,
        changed=ids,
        first=first,
        paths=paths,
        exposure=pathcounts,
        changed_paths=affected,
        balances=summaries,
        authority=False,
        control=False,
        formal_acceptance=False,
        process_prediction=False,
        intervention=False,
    )
    save(output / "report.json", report)
    return report


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("output", type=Path)
    cli.add_argument("--folder", type=Path)
    cli.add_argument("--pilot", type=Path)
    cli.add_argument("--index", type=Path)
    args = cli.parse_args()
    if not args.folder:
        return index(specification("public50"), args.output)
    report = review(args.folder, args.output, args.index, args.pilot)
    print(report["counts"], report["observations"], report["learning"])


if __name__ == "__main__":
    main()
