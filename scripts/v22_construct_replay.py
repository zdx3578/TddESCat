"""Independent calculations on published V22 proofs. Never imported by the learner."""

from collections import Counter, defaultdict
from itertools import combinations

from scripts.v22_health import identity, require


def closure(inputs, frontier, *, removed=(), bindings=None):
    """Ground every conjunction once. A locally ready replacement may rely on the removed path."""
    known, pending, wait, ready = set(inputs), {}, defaultdict(list), []
    bindings = bindings or {}
    seen = set()
    for edge in frontier:
        name = edge["name"], edge["version"]
        out = edge["output"]
        require(name not in seen and len(edge["inputs"]) == len(set(edge["inputs"])), "43 repeated producer or port")
        seen.add(name)
        if (edge["effect"] != "pure" or name in removed or bindings.get(out, name) != name
                or edge.get("status") in {"incompatible", "withdrawn", "excluded"}):
            continue
        missing = set(edge["inputs"]) - known
        if missing:
            pending[name] = len(missing)
            for key in missing:
                wait[key].append((name, out))
        else:
            ready.append(out)
    for key in ready:
        if key in known:
            continue
        known.add(key)
        for name, out in wait[key]:
            pending[name] -= 1
            if not pending[name]:
                ready.append(out)
    return known


def origin_plan(plan, path):
    """Recheck the selected proof and the independent deletion of each producing algorithm."""
    inputs = {"groups", "event", "sources"}
    if path == "reuse":
        inputs.add("retained")
    steps, graph = plan["steps"], plan["frontier"]
    require(len(steps) == 2 and steps[0]["output"] == "origins"
            and steps[0]["name"] == ("reuse_verified_origins" if path == "reuse" else "read_confirmation_origins")
            and steps[1]["name"] == "assess_source_independence" and steps[1]["output"] == "source_independence",
            "43 wrong producer or output meaning")
    reachable = closure(inputs, graph)
    known = set(inputs)
    for edge in steps:
        require(edge["version"] == 1 and edge["effect"] == "pure" and set(edge["inputs"]) <= known
                and edge["output"] not in known and dict(edge, status="selected", missing=[]) in graph,
                "43 unbound producer " + edge["name"])
        known.add(edge["output"])
    require("source_independence" in reachable, "43 ungrounded output")
    for edge in graph:
        require(set(edge["missing"]) == set(edge["inputs"]) - reachable, "43 changed unmet ports")
    # This is a structural cut of the *bound* programme, never an observed failed delivery.
    cuts = []
    for edge in steps:
        known = closure(inputs, graph, removed={(edge["name"], edge["version"])})
        if "source_independence" not in known:
            cuts.append(edge["name"])
    return dict(producer=steps[0]["name"], output=steps[1]["output"], version=identity(steps),
                inputs=sorted(inputs), cuts=cuts)


def origin_readings(record, measured, answers):
    """One output per occupied source slot. Reuse and declaration aliases are readers of that slot."""
    plans, calls = {}, record.get("derivations")
    result = []
    if not calls:
        return result, plans
    first, start = {}, 0
    for slot, n in record["runs"]:
        first.setdefault(slot, answers[start]["query_ref"])
        start += n
    require(start == len(answers) and len(measured) == len(calls["calls"]), "43 missing consumer declaration")
    for slot, (proof, row, call) in enumerate(zip(record["proofs"], measured, calls["calls"], strict=True), 1):
        path = row["path"]
        if path not in plans:
            plans[path] = origin_plan(calls[path], path)
        require(slot == call["slot"] == row["slot"] and row["status"] == proof["status"]
                and path == call["active"]["frozen"]["path"] and row["declarations"] + row["eligibility"] > 0
                and row["eligibility"] == record["eligibility"][slot-1]
                and bool(row["declarations"]) == (slot in first), "43 no attested source reader")
        prior = sorted(set(call["active"]["by_slot"]) - {0})
        require(all(0 < k < slot for k in prior) and bool(prior) == (path == "reuse"), "43 stale source slot")
        result.append(dict(slot=slot, path=path, status=proof["status"], proof=identity(proof),
                           prior=prior, declarations=row["declarations"], eligibility=row["eligibility"],
                           first_query=first.get(slot), comparison=row["comparison"]))
    return result, plans


def join_pairs(left, right, pairs):
    """Compare a multiset of original row indices without expanding the Cartesian product."""
    left, right = [identity(v) for v in left], [identity(v) for v in right]
    a, b = Counter(left), Counter(right)
    expected = sum(n*b[k] for k, n in a.items())
    seen = set()
    wrong = extra = 0
    first = None
    for i, j in pairs:
        if not (type(i) is type(j) is int and 1 <= i <= len(left) and 1 <= j <= len(right)
                and left[i-1] == right[j-1]):
            wrong += 1
        elif (i, j) in seen:
            extra += 1
        else:
            seen.add((i, j))
            continue
        if first is None:
            first = [i, j]
    missing = expected-len(seen)
    if missing and first is None:
        by_key = defaultdict(list)
        for j, k in enumerate(right, 1):
            by_key[k].append(j)
        first = next([i, j] for i, key in enumerate(left, 1) for j in by_key[key] if (i, j) not in seen)
    return dict(left=len(left), right=len(right), common=len(a.keys() & b.keys()),
                expected=expected, correct=len(seen), missing=missing, extra=extra, wrong=wrong, first=first)


def checked_join(info):
    """Verify every original pair, its projected witness and any withdrawn dependencies."""
    from tests.bench.v14_program_process import checked_join_operation

    join, layout, table = info["join"], info["layout"], info["output"]
    keys = [[[row[p[side]] for p in layout["shared"]] for row in join[k]]
            for side, k in enumerate(("left", "right"))]
    counts = join_pairs(*keys, join["pairs"])
    require(counts["first"] is None, f"44 row expansion {counts}")
    request = checked_join_operation(info)
    withdrawn = sum(not row["valid"] for t in info["inputs"] for row in t["rows"])
    valid = all(t["closed"] and t["witnesses_complete"] for t in [*info["inputs"], table])
    surviving = sum(1 for i, j in join["pairs"] if all(
        (both := join["left"][i-1] + join["right"][j-1])[a] != both[b] for a, b in layout["distinct"]))
    return dict(**counts, surviving=surviving, request=request, result=identity(table),
                values=len(table["rows"]), withdrawn=withdrawn, complete=valid and not withdrawn,
                backend=info["backend"], scope=identity(info["scope"]))


def check_concepts(view):
    """Recompute each seed, including duplicates and empty intents, on ternary incidence."""
    from tests.bench.v14_construction_process import check_factor

    check_factor(view)
    objects, attrs = view["objects"], view["attributes"]
    require(all(type(v) is int for v in objects + attrs), "45 invalid incidence binding")
    rows = dict(zip(objects, view["rows"], strict=True))

    def derive(seed):
        require(set(seed) <= rows.keys(), "45 foreign seed")
        intent = [j for j in range(len(attrs)) if all(rows[o][j] == "1" for o in seed)]
        extent = [o for o in objects if all(rows[o][j] == "1" for j in intent)]
        possible = [o for o in objects if all(rows[o][j] != "0" for j in intent)]
        return dict(extent=extent, intent=[attrs[j] for j in intent], possible=possible)

    seeds = []
    for seed in view["seeds"]:
        concept = derive(seed) if seed else None
        if concept and concept["intent"]:
            require(derive(concept["extent"]) == concept and concept in view["concepts"],
                    "45 closure not idempotent")
            seeds.append(view["concepts"].index(concept) + 1)
        else:
            seeds.append(None)
    factors = [c for c in view["concepts"] if len(c["extent"])*len(c["intent"]) > len(c["extent"])+len(c["intent"])]
    require(factors == view["factors"], "45 changed Boolean factor")
    return dict(seeds=seeds, concepts=len(view["concepts"]), unknown=sum(r.count("?") for r in rows.values()),
                cells=len(rows)*len(attrs), incidence=identity(view))


def proves_core(columns, choices, key, witness):
    """The whole intersection must be empty and deleting any one row must restore it."""
    core = witness["core"]
    require(len(core) >= 2 and core == sorted(set(core))
            and all(type(i) is int and 1 <= i <= len(choices) for i in core), "46 invalid conflict rows")
    for k in key:
        require(len({columns[k-1][i-1] for i in core} - {None}) <= 1, "46 incompatible conflict block")
    answers = [set(choices[i-1]) for i in core]
    require(not set.intersection(*answers), "46 false conflict")
    restored = [dict(row=i, answers=sorted(set.intersection(*(answers[:j]+answers[j+1:]))))
                for j, i in enumerate(core)]
    require(all(row["answers"] for row in restored) and identity(restored) == identity(witness["restored"]),
            "46 redundant conflict member or wrong deletion answers")


def validate_search(columns, choices, minimal, separation, *, mode="all", complete=True):
    """Small closed domains use independent enumeration, with non-minimal supersets pruned."""
    require(mode in {"all", "any"} and choices and all(choices)
            and all(len(c) == len(choices) for c in columns), "46 unread answers or shifted rows")
    width = len(columns)
    keys = list(range(1, width+1))
    known = all(x is not None for col in columns for x in col)
    solutions = set()
    for key, row in zip(minimal, separation["deletions"], strict=True):
        require(key == sorted(set(key)) and all(type(k) is int and k in keys for k in key)
                and key == row["key"] and tuple(key) not in solutions, "46 repeated or unknown answer")
        solutions.add(tuple(key))
        for k, witness in zip(key, row["remove"], strict=True):
            require(k == witness["column"], "46 lost deletion binding")
            proves_core(columns, choices, [j for j in key if j != k], witness)
    if separation["conflict"] is not None:
        proves_core(columns, choices, [] if minimal or not complete else keys, separation["conflict"])
    else:
        require(minimal == [[]] or not complete, "46 missing conflict core")
    if not known:
        return dict(checked=0, enumerated=False, remaining="missing_read")
    def safe(key):
        blocks = {}
        for i, values in enumerate(choices):
            block = tuple(columns[k-1][i] for k in key)
            if not blocks.setdefault(block, set(values)).intersection(values):
                return False
            blocks[block].intersection_update(values)
        return True
    require(all(safe(key) for key in solutions), "46 uncovered conflict")
    if not complete or mode != "all" or width > 10:
        require(not complete or solutions or not safe(keys), "46 false inseparability")
        return dict(checked=len(solutions), enumerated=False,
                    remaining="queue" if not complete else "not_requested" if mode != "all" else "large_domain")
    expected = set()
    for size in range(width+1):
        for key in combinations(keys, size):
            if any(set(k).issubset(key) for k in expected):
                continue
            if safe(key):
                expected.add(key)
    require(solutions == expected, f"46 incomplete antichain {sorted(expected-solutions)[:1]}")
    return dict(checked=len(solutions), enumerated=True, remaining=None)


class ContactSearch:
    """Retain only the five contact readings, exact tick supports and edit counts for each paid click."""
    def __init__(self, session):
        self.version = session.get("response_operator_version")
        self.withdraw = session.get("withdraw_click_sequence")
        self.clear()

    def clear(self):
        self.inputs = []
        self.length = 0
        self.commands = set()
        self.removed = None
        self.latest_failure = None

    def _remember(self, event, cmd, before, data, step):
        from scripts.v21_click_domains import readings
        from scripts.v21_response_clocks import section, trace
        from scripts.v21_response_operator import Screen

        self.length += 1
        self.commands.add(cmd)
        if cmd[0] != 6:
            return
        if self.withdraw == event["sequence"]:
            self.removed = event["event_id"]
            return
        after = Screen(data["frame"][-1])
        ticks = {}
        for key, (n, color) in trace(before, after).items():
            x, y, w, h = section(before.faces[key], key[0], n)
            ticks[key] = n, color, {(u, v) for u in range(x, x+w) for v in range(y, y+h)}
        changes = sum(step["changes"])
        actual = step["prediction"]["actual"]
        self.inputs.append((self.length, event["event_id"], cmd, readings(before, cmd), ticks, changes, actual))

    def _search(self, operator, cmd, screen):
        from scripts.v21_click_domains import domain_sources, readings
        from scripts.v21_response_clocks import face

        domain = operator.get("domain")
        clocks = operator["parts"]
        if (cmd[0] != 6 or cmd in self.commands or operator.get("phase") or not clocks
                or any(p["kind"] != "clock" for p in clocks)):
            require(domain is None, "46 unsolicited domain")
            return None
        labels, rows, refs, positives = [], [], [], set()
        for at, source, command, local, ticks, changes, actual in self.inputs:
            covered = set()
            if changes == actual and actual:
                offset = self.length-at+1
                for clock in clocks:
                    key = face(clock["box"], clock["edge"])
                    n = clock["loss"][-offset] if len(clock["loss"]) >= offset else 0
                    if n and key in ticks and ticks[key][:2] == (n, clock["color"]):
                        covered.update(ticks[key][2])
            quiet = changes == actual == len(covered)
            if quiet:
                positives.add(command)
            labels.append(quiet)
            refs.append(source)
            rows.append(local)
        query = readings(screen, cmd)
        if len(positives) < 2 or None in rows or query is None:
            require(domain is None, "46 underdetermined click scope")
            return None
        require(domain and domain["events"] == refs and identity(domain["quiet"]) == identity(labels),
                "46 missing response domain or withdrawn row")
        if all(labels):
            require(domain["reason"] in ("new_form", "uniform") and not domain.get("separation"),
                    "46 uniform contact misidentified as a search")
            return None
        keys = domain["minimal"]
        columns = list(zip(*rows, strict=True))
        checked = validate_search(columns, [[int(x)] for x in labels], keys, domain["separation"])
        matches = [[i for i, row in enumerate(rows, 1) if all(query[k-1] == row[k-1] for k in key)] for key in keys]
        reason = ("inseparable" if not keys else "unbound" if [] in matches else
                  "consistent" if all(labels[i-1] for block in matches for i in block) else "contradicted")
        require(domain["reason"] == reason and identity(matches) == identity(domain["matches"])
                and operator["scope"] == domain_sources(domain), "46 changed binding or downstream selection")
        choice = bool(operator["scope"])
        require(choice == (reason == "consistent") and (choice or operator["status"] == "unseen"),
                "46 disputed sources in prediction")
        return dict(mode="all", target="response_operator", rows=len(refs), version=identity([refs, rows, labels]),
                    proof=identity(domain), selected=choice, reason=reason, removed=self.removed,
                    retry=self.latest_failure if self.latest_failure in refs else None,
                    first=domain["separation"]["conflict"]["core"], minimal=keys, **checked)

    def check(self, event, decision, check, prior, data, step):
        from scripts.v21_response_operator import Screen, settle

        cmd = tuple(step["action"])
        operator = decision.get("response_operator")
        required = self.version is not None and "query_batch" in decision and not decision["query_batch"]["transfer"]
        require(required == ("response_operator" in decision) == ("response_operator" in check)
                and (not required or operator["version"] == self.version), "46 missing or unbound operator")
        value = None
        if cmd[0] == 6:
            screen = Screen(prior["frame"][-1])
            if operator and operator["version"] >= 49:
                require(tuple(operator["command"]) == cmd and operator["before"] == event["before_ref"],
                        "46 foreign command")
                value = self._search(operator, cmd, screen)
                if value:
                    result = settle(operator, event, prior, data)
                    require(identity(result) == identity(check["response_operator"]), "46 incorrect downstream receipt")
                    value["settlement"] = result["status"]
                    value["score"] = result["score"]
                    if result["status"] == "refuted":
                        self.latest_failure = event["event_id"]
                        after = data["frame"][-1]
                        writes = {(x, y): c for part in operator["parts"] for x, y, _, c in part["writes"]}
                        value["wrong"] = next((dict(cell=[x, y], predicted=writes.get((x, y), c), measured=after[y][x])
                                               for y, row in enumerate(screen.pixels) for x, c in enumerate(row)
                                               if writes.get((x, y), c) != after[y][x]), dict(retention=True))
        if step["boundary"] == "continuous":
            self._remember(event, cmd, screen if cmd[0] == 6 else None, data, step)
        else:
            self.clear()
        return value
