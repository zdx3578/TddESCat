"""Rebuild internal component partitions using only the sealed command and earlier visible supports."""
from collections import Counter, defaultdict
import json

from scripts.v20_target_audit import require
from scripts.v21_click_domains import readings
from scripts.v21_response_operator import Screen
from scripts.v21_scoped_claims import digest, receipt_root
from tests.bench.v14_computation_process import action_key
from tests.bench.v14_numeric_process import components, shape


def context(prior, epoch, action):
    f = prior["frame"][-1]
    visible = dict(available=sorted(prior["available_actions"]), game=prior["game_id"],
                   level=prior["levels_completed"], shape=[len(f), len(f[0])])
    return digest([epoch, prior["guid"], visible, action_key(action)])


def parent(points, width):
    return min(y*width+x for x, y in points)


def bounds(points):
    xs, ys = zip(*points)
    return [[min(xs), min(ys), max(ys)], [max(xs), min(ys), max(ys)],
            [min(ys), min(xs), max(xs)], [max(ys), min(xs), max(xs)]]


def learn(before, after, event, domain, groups, supports):
    frame, new = before["frame"][-1], after["frame"][-1]
    root = receipt_root(event)
    ref, prior = event["event_id"], event["before_ref"]
    found, mixed = [], 0
    screen = Screen(frame)
    for color, cells in supports:
        different = {(x, y) for x, y in cells if new[y][x] != color}
        if not different or len(different) == len(cells):
            continue
        mixed += 1
        inks = {new[y][x] for x, y in different}
        if len(inks) != 1:
            continue
        stay = set(cells) - different
        tests = []
        columns = {point: readings(screen, (6, *point)) for point in cells}
        for i, edge in enumerate(bounds(cells), 1):
            limit = min(columns[p][i] for p in stay) - 1
            if limit < 0 or {p for p in cells if columns[p][i] <= limit} != different:
                continue
            if not any(columns[p][i] == limit for p in different):
                continue
            tests.append(dict(axis=i, limit=limit, edge=edge))
        if not tests:
            continue
        model = dict(domain=domain, ink=color, target=inks.pop(), tests=tests)
        definition = digest(model)
        at = parent(cells, len(frame[0]))
        key = "member-example/" + digest([root, at, definition])
        found.append(dict(id=key, model=model, definition=definition, parent=at, total=len(cells),
                          changed=len(different), witness=dict(edited=list(min(different)), held=list(min(stay))),
                          root=root, before=prior, event=ref, sequence=event["sequence"],
                          groups=[groups.get(prior), groups.get(ref)]))
    return mixed, sorted(found, key=lambda row: row["parent"])


def partition(ink, cells, selected, before):
    require(set() < selected < set(cells), "Member concept does not refine its visible support")
    left, right = min(x for x, _ in cells), min(y for _, y in cells)
    pieces = selected, set(cells)-selected
    template = shape(ink, cells)
    roles = ["partition-role/" + digest([template, sorted((x-left, y-right) for x, y in piece)])
             for piece in pieces]
    supports = sorted((sorted((x, y, ink) for x, y in piece) for piece in pieces),
                      key=lambda p: json.dumps(p, separators=(",", ":")))
    grouping = digest(dict(event=before, phase="before", members=supports))
    return dict(members=roles, grouping=grouping, size=len(cells), selected=len(selected))


def evaluate(frame, supports, active, known, prior, action, domain):
    screen = Screen(frame)
    indexed = defaultdict(list)
    for r in active:
        model = r["model"]
        require(model["domain"] == domain and digest(model) == r["definition"], "Changed member definition")
        t = model["tests"][0]
        indexed[model["ink"], t["axis"], tuple(t["edge"])].append(r)
    pending, comparable = [], {}
    conflicts, already, unmatched = [], [], 0
    for ink, cells in supports:
        if len(cells) < 2:
            continue
        at = parent(cells, len(frame[0]))
        edges = bounds(cells)
        candidates = []
        distances = None
        for i, edge in enumerate(edges, 1):
            for r in indexed.get((ink, i, tuple(edge)), ()):
                tests = r["model"]["tests"]
                if any(t["edge"] != edges[t["axis"]-1] for t in tests):
                    continue
                if distances is None:
                    distances = {p: readings(screen, (6, *p)) for p in cells}
                splits = {frozenset(p for p in cells if distances[p][t["axis"]] <= t["limit"]) for t in tests}
                if len(splits) != 1 or len(next(iter(splits))) in (0, len(cells)):
                    unmatched += 1
                    continue
                candidates.append((r, splits.pop()))
        if not candidates:
            continue
        if len({(r["model"]["target"], s) for r, s in candidates}) != 1:
            conflicts.append(at)
            continue
        candidates.sort(key=lambda pair: pair[0]["definition"])
        head, selected = candidates[0]
        part = partition(ink, cells, selected, prior)
        if set(part["members"]) & known:
            already.append(at)
            continue
        proofs = [{k: r[k] for k in ("id", "definition", "before", "event", "groups", "revision") if k in r}
                  for r, _ in candidates]
        key = digest([prior, action, at, part, proofs])
        pending.append(dict(reader=key, parent=at, partition=part, proofs=proofs, model=head["model"]))
        comparable[key] = cells, selected
    return dict(before=prior, action=action, domain=domain, active=len(active), unmatched=unmatched,
                readings=sorted(pending, key=lambda row: row["parent"]), conflicts=sorted(conflicts),
                known=sorted(already)), comparable


def rank(row):
    return None in row["groups"], len(set(row["groups"])) < 2, row["sequence"], row["id"]


def check_method_budget(execution, session):
    version = session.get("unclaimed_version", 0)
    require(type(version) is int and 0 <= version <= 8, "Unknown member method protocol")
    if version < 7:
        return
    budget = execution.get("max_ordinary_actions")
    require(session.get("frozen") is False and execution.get("frozen_evaluation", False) is False
            and type(budget) is int and budget > 0, "Changed member method budget")


def areas(frame):
    return Counter(pixel for line in frame for pixel in line)


def revise_member(positive, negative, counts, groups, current, *, omit=()):
    """Enumerate all measured one-column separators without using producer choices."""
    def source(row):
        return dict(id=row["id"], before=row["before"], event=row["event"],
                    groups=[groups.get(row["before"]), groups[row["event"]]])

    support = [r for r in positive if None not in source(r)["groups"]]
    if not support:
        return None
    sources = [source(r) for r in sorted(support, key=lambda r: r["id"])]
    failures = [source(r) for r in sorted(negative, key=lambda r: r["id"])]
    complete = len({r["groups"][-1] for r in sources})
    columns = []
    model = support[0]["model"]
    if complete > 1:
        inks = set.intersection(*(set(counts[p["event"]]) for p in support))
        for ink in sorted(inks - {model["ink"], model["target"], *omit}):
            values = {counts[p["event"]][ink] for p in sources}
            if len(values) == 1 and not any(counts[p["event"]][ink] in values for p in failures):
                columns.append(dict(ink=ink, area=values.pop(), actual=current[ink]))
    decisions = {r["area"] == r["actual"] for r in columns}
    status = ("insufficient_groups" if complete < 2 else "inseparable" if not columns
              else "reopened" if decisions == {True} else "excluded" if decisions == {False} else "ambiguous")
    return dict(definition=positive[0]["definition"], sources=sources, failures=failures,
                distinct=complete, columns=columns, status=status)


def revision_group(forecast, proof, pair):
    study, = [s for s in forecast["reopenings"] if s["definition"] == proof["definition"]]
    require(study["status"] == "reopened" and digest(study) == proof["revision"], "Changed member study")
    origins = {g for s in study["sources"] + study["failures"] for g in s["groups"]}
    if None in origins or None in pair:
        return "missing_group"
    return "outside_revision" if len(set(pair)) == 2 and origins.isdisjoint(pair) else "shared_group"


class MemberAudit:
    """Maintain the earliest complete live proof and independently account for each disproof."""

    def __init__(self, *, revise=False, reuse=False):
        self.revise, self.reuse = revise, reuse
        self.methods = defaultdict(list)
        self.examples, self.failures = defaultdict(list), defaultdict(list)
        self.counts = {}
        self.known = set()
        self.catalog = defaultdict(dict)
        self.retired = set()
        self.epoch = self.previous = None
        self.groups = {}
        self.stats = Counter()

    def reuse_columns(self, study, model):
        # Independently enumerate the *entire* current palette first. Only
        # then verify the previously paid separator set bounds the answer.
        sources = {p["id"] for p in study["sources"]}
        failures = {p["id"] for p in study["failures"]}
        available = [m for m in self.methods[study["definition"]]
                     if m["example"] in sources and set(m["sources"]) <= sources and set(m["failures"]) <= failures]
        if not available or study["distinct"] < 2:
            return
        method = max(available, key=lambda m: (m["sequence"], m["id"]))
        upper = {(c["ink"], c["area"]) for c in method["columns"]}
        colors = set(self.counts[study["sources"][0]["event"]]) - {model["ink"], model["target"]}
        require(upper and all((c["ink"], c["area"]) in upper for c in study["columns"]),
                "Earlier method would drop a valid separator")
        study["reuse"] = dict(method=method["id"], reader=method["reader"], event=method["event"],
                              example=method["example"], revision=method["revision"],
                              eligible=len(colors), checked=len(upper))

    def paid_methods(self, forecast, answers, records):
        issued = []
        for row, answer in zip((forecast or {}).get("readings", ()), answers, strict=True):
            if answer["result"] != "supported" or not answer["independent"]:
                continue
            for proof, group in zip(row["proofs"], answer["groups"], strict=True):
                if group != "outside_revision":
                    continue
                name = proof["definition"]
                study, = [s for s in forecast["reopenings"] if s["definition"] == name]
                source = next((r for r in records if r["definition"] == name and r["parent"] == row["parent"]), None)
                if source is None:
                    continue
                data = dict(definition=name, event=source["event"], sequence=source["sequence"], root=source["root"],
                            example=source["id"], reader=row["reader"], revision=proof["revision"],
                            sources=[s["id"] for s in study["sources"]], failures=[s["id"] for s in study["failures"]],
                            columns=[dict(ink=c["ink"], area=c["area"]) for c in study["columns"]],
                            parent=study.get("reuse", {}).get("method"))
                record = dict(data, id="member-method/" + digest(data))
                self.methods[name].append(record)
                issued.append(record)
        return issued

    def prepare(self, prior, before, action, isolated):
        epoch = self.epoch if self.previous == before and prior["action_input"]["id"] else before
        domain = context(prior, epoch, action)
        active = [p for k, p in self.catalog.get(domain, {}).items() if k not in self.retired]
        forecast, bound = None, {}
        supports = None
        if (not isolated and action["id"] in range(1, 7) and prior["action_input"]["id"] != 7
                and prior["state"] == "NOT_FINISHED"):
            frame = prior["frame"][-1]
            studies = []
            if self.revise and (names := self.retired.intersection(self.catalog.get(domain, {}))):
                current = areas(frame)
                for name in sorted(names):
                    study = revise_member(self.examples[name], self.failures[name], self.counts, self.groups, current)
                    if study is None:
                        continue
                    if self.reuse:
                        self.reuse_columns(study, self.catalog[domain][name]["model"])
                    studies.append(study)
                    if study["status"] == "reopened":
                        active.append(dict(self.catalog[domain][name], revision=digest(study)))
            if active or studies:
                supports = components(frame)
                forecast, bound = evaluate(frame, supports, active, self.known, before, action, domain)
                if studies:
                    forecast["reopenings"] = studies
        return dict(forecast=forecast, bound=bound, epoch=epoch, domain=domain,
                    supports=supports, isolated=isolated, action=action, before=before)

    def settle(self, ticket, event, prior, response, group, partitions):
        before, ref = event["before_ref"], event["event_id"]
        require(ref not in self.groups and ticket["before"] == before and event["completion"] == "confirmed"
                and ticket["action"] == event["action"] and before != ref, "Duplicate or displaced member reading")
        self.groups[ref] = group
        frame = prior["frame"][-1]
        continuous = (not ticket["isolated"] and event["action"]["id"] in range(1, 7)
                      and prior["action_input"]["id"] != 7 and response.get("full_reset") is not True
                      and all(prior[k] == response[k] for k in ("game_id", "guid", "levels_completed"))
                      and prior["state"] == response["state"] == "NOT_FINISHED"
                      and all(len(s) == len(frame) and all(len(row) == len(frame[0]) for row in s)
                              for s in response["frame"]))
        forecast = ticket["forecast"]
        answers, retired = [], []
        for row in (forecast or {}).get("readings", ()):
            key = row["reader"]
            cells, selected = ticket["bound"][key]
            model = row["model"]
            status, losses = "unread", None
            if continuous:
                actual = response["frame"][-1]
                wrong = sum(actual[y][x] != (model["target"] if (x, y) in selected else model["ink"])
                            for x, y in cells)
                losses = dict(held=sum(actual[y][x] != model["ink"] for x, y in cells),
                              whole=sum(actual[y][x] != model["target"] for x, y in cells), computed=wrong)
                status = "refuted" if wrong else "supported"
            origins = []
            for p in row["proofs"]:
                roots = [*p["groups"], self.groups.get(before), group]
                if "revision" in p:
                    origins.append(revision_group(forecast, p, roots[-2:]))
                else:
                    origins.append("missing_group" if None in roots else
                                   "four_groups" if len(set(roots)) == 4 else "shared_group")
                if status == "refuted":
                    self.retired.add(p["definition"])
                    identifier = "member-retirement/" + digest([ref, key, p["definition"]])
                    retired.append(dict(id=identifier, definition=p["definition"], proof=p["id"],
                                        event=ref, before=before, reader=key))
            independent = continuous and ("four_groups" in origins or "outside_revision" in origins)
            answers.append(dict(reader=key, parent=row["parent"], result=status, losses=losses,
                                groups=origins, independent=independent))
            self.stats["member_"+status] += 1
            if continuous and "four_groups" in origins:
                self.stats["member_four_groups_"+status] += 1
            if continuous and "outside_revision" in origins:
                self.stats["member_revision_outside_"+status] += 1
            if any("revision" in p for p in row["proofs"]):
                self.stats["member_revision_read_"+status] += 1
        mixed, records = 0, []
        if continuous:
            supports = ticket["supports"] if ticket["supports"] is not None else components(frame)
            mixed, records = learn(prior, response, event, ticket["domain"], self.groups, supports)
        if self.revise and (records or retired):
            self.counts[ref] = areas(frame)
            for row in retired:
                self.failures[row["definition"]].append(row)
            for row in records:
                self.examples[row["definition"]].append(row)
        for study in (forecast or {}).get("reopenings", ()):
            self.stats["member_revision_"+study["status"]] += 1
            if "reuse" in study:
                self.stats["member_method_reused"] += 1
                self.stats["member_method_eligible"] += study["reuse"]["eligible"]
                self.stats["member_method_checked"] += study["reuse"]["checked"]
                self.stats["member_method_"+study["status"]] += 1
        for row in records:
            name = row["definition"]
            active = self.catalog[ticket["domain"]]
            if name not in active or rank(row) < rank(active[name]):
                active[name] = row
        for p in partitions:
            self.known.update(p["members"])
        self.epoch = ticket["epoch"] if continuous else ref
        self.previous = ref
        self.stats.update(member_mixed=mixed, member_examples=len(records), member_retired=len(retired),
                          member_known=len((forecast or {}).get("known", ())),
                          member_conflicts=len((forecast or {}).get("conflicts", ())))
        result = dict(answers=answers, mixed=mixed, records=records, retired=retired)
        if self.reuse and (paid := self.paid_methods(forecast, answers, records)):
            result["methods"] = paid
            self.stats["member_methods_issued"] += len(paid)
        return result

    def verify(self, decision, prediction, check, event, prior, after):
        ticket = self.prepare(prior, event["before_ref"], event["action"], "isolated_probe" in decision)
        expected = ticket["forecast"]
        values = (prediction or {}).get("predicted_values", {})
        for source in (decision, values):
            require(("member_forecast" in source) == (expected is not None)
                    and digest(source.get("member_forecast")) == digest(expected),
                    "Changed pre-dispatch member forecast")
        source_events = {p[k] for r in (expected or {}).get("readings", ())
                         for p in r["proofs"] for k in ("before", "event")}
        source_events.update(p[k] for s in (expected or {}).get("reopenings", ())
                             for p in s["sources"] + s["failures"] for k in ("before", "event"))
        require(source_events <= set((prediction or {}).get("event_reads", ())), "Missing member sources")
        result = self.settle(ticket, event, prior, after, check["coverage"]["confirmation_group"],
                             check.get("phase_partitions", ()))
        require(digest(result) == digest(check.get("member_concepts")), "Member receipt changed or missing")
