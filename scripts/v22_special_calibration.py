"""Reconstruct prospective response choices from the fixed model and earlier independent outcomes."""
from collections import Counter
from functools import lru_cache
import math

from scripts.v14_public_prefix import public_blob
from scripts.v22_health import identity, require
from tests.bench.v14_computation_process import digest, raw_class


def revision(key, event, prediction, observed, arm):
    return digest([1, key, event, prediction, observed, arm])


def next_arm(baseline, original):
    return "reference" if baseline+16*math.ulp(1.) < original else "mixture"


def design(ticket, job, labels, law):
    targets = ticket["targets"]
    if len(targets) != 1 or targets[0]["kind"] != "response":
        return "other_carrier", None
    if ticket["random"] or ticket["outside"] or ticket["unresolved"]:
        return "unresolved_design", None
    if law is None:
        return "unresolved_members", None
    col, = job["targets"]
    target = job["schema"][col-1]
    require(targets == [target] and target["id"] == "public-action-response"
            and target["domain"] == [0, 1, 2, 3], "52 invalid response carrier")
    census = {}
    for row in job["samples"]:
        ref, value = row["event"], row["values"][col-1]
        require(ref not in census and type(value) is int and labels.get(ref) == value,
                "52 baseline changed a confirmed response")
        census[ref] = value
    require(census and census.keys() <= set(job["construction_events"]), "52 non-construction baseline")
    counts = Counter(census.values())
    baseline = [(1+counts[i])/(len(census)+4) for i in range(4)]
    require(baseline == ticket["baseline"] == job["baseline"], "52 baseline differs from fitted prefix")
    fields = [ticket[k] for k in ("scope", "model_ref", "schema_digest", "question_scope", "action",
                                  "conditions", "random", "role", "targets", "weight_version", "baseline")]
    inputs = [[m["id"], m["posterior_ref"], m["weight"], m["forecast"]["probabilities"]]
              for m in ticket["members"] if m["weight_status"] != "excluded"]
    return "paired", digest([1, fields, inputs])


def dependencies(ticket, job):
    return [*job["construction_events"], *ticket["weight_events"], *ticket["reads"]]


def withdrawn(ticket, groups, sources, invalid):
    if not invalid:
        return False
    return (any(ticket[k] in invalid for k in ("scope", "model_ref", "weight_version", "schema_digest", "before_ref"))
            or any(r in invalid or groups.get(r) in invalid for r in sources))


def origin(ref, group, sources, groups):
    values = {groups.get(r) for r in sources}
    if ref in sources or group and group in values:
        return "overlap"
    if not values or not group or None in values:
        return "unknown"
    return "separate"


def prior_withdrawn(prior, invalid):
    return not invalid.isdisjoint([prior["event"], prior["revision"], prior["before"], *prior["reads"]])


def choose(ticket, job, labels, law, groups, earlier, invalid):
    """No current event, current group or label is passed to the pre-action selection."""
    state, key = design(ticket, job, labels, law)
    base = dict(version=1, key=key, control=False, source=None, revision=None, arm=None, law=None)
    if state != "paired":
        return dict(base, status=state)
    sources = dependencies(ticket, job)
    if withdrawn(ticket, groups, sources, invalid):
        return dict(base, status="withdrawn")
    raw = dict(base, arm="mixture", law=law)
    prior = earlier.get(key)
    if not prior:
        return dict(raw, status="untried")
    if prior["group"] != groups.get(prior["event"]) or prior_withdrawn(prior, invalid):
        return dict(raw, status="withdrawn_source")
    if origin(prior["event"], prior["group"], sources, groups) != "separate":
        return dict(raw, status="dependent_source")
    return dict(base, status="read", source=prior["event"], revision=prior["revision"], arm=prior["next"],
                law=ticket["baseline"] if prior["next"] == "reference" else law)


def settle(ticket, job, chosen, event, group, observed, graded, groups, earlier, invalid):
    ref, key = event["event_id"], chosen["key"]
    head = dict(version=1, key=key, group=group, before=ticket["before_ref"], reads=ticket["reads"],
                parent=chosen["revision"], arm=chosen["arm"], consumer="public_response_brier")

    def absent(reason):
        return dict(head, status=reason, observed=None, loss=None, alternative=None, next=None, revision=None)

    if chosen["law"] is None:
        return absent(chosen["status"])
    sources = dependencies(ticket, job)
    if chosen["source"]:
        sources.append(chosen["source"])
        if prior_withdrawn(earlier[key], invalid):
            return absent("withdrawn")
    if ref in invalid or group in invalid or withdrawn(ticket, groups, sources, invalid):
        return absent("withdrawn")
    if graded["brier"] is None:
        return absent("unread")
    label, = observed
    status = origin(ref, group, sources, groups)
    if status == "separate" and group != ref:
        status = "repeat"
    costs = graded["brier"], graded["baseline_brier"]
    loss, other = reversed(costs) if chosen["arm"] == "reference" else costs
    future, version = None, None
    if status == "separate":
        future = next_arm(costs[1], costs[0])
        version = revision(key, ref, ticket["digest"], label, future)
    return dict(head, status=status, observed=label, loss=loss, alternative=other, next=future, revision=version)


def verify_record(given, expected):
    require(isinstance(given, dict) and given.keys() == expected.keys(), "52 missing response choice evidence")
    for k, value in expected.items():
        if k in ("loss", "alternative", "law") and value is not None:
            a, b = (given[k], value) if k == "law" else ([given[k]], [value])
            require(isinstance(a, list) and len(a) == len(b) and
                    all(type(x) in (int, float) and math.isclose(x, y, rel_tol=1e-12, abs_tol=1e-14)
                        for x, y in zip(a, b, strict=True)), "52 changed deployed loss or probabilities")
        else:
            require(identity(given[k]) == identity(value), "52 changed response "+k)


class ResponseReader:
    def __init__(self, public):
        self.public = public
        self.labels, self.earlier = {}, {}
        self.blob = lru_cache(maxsize=12)(lambda ref: public_blob(public, ref))

    def reset(self):
        self.earlier.clear()

    def remember(self, event, prior, data):
        ref = event["event_id"]
        if "state" in prior and "state" in data:
            self.labels[ref] = raw_class({ref: (event, data), event["before_ref"]: (None, prior)}, ref)

    def invalid(self, event, phase):
        from scripts.v18_numeric_dispatch import DispatchGraph
        from scripts.v22_evidence_effects import checkpoint
        _, manifest = checkpoint(self.public, event, phase)
        graph = DispatchGraph(manifest["graph"], self.blob)
        run = graph.named(graph.named(graph.root)["run"])
        state = graph.named(run["state"])
        index = graph.struct(state["knowledge"], "OnlineKnowledge", 25)[22]
        invalid = graph.node(graph.node(index, "dependency_index")[2], "set")[2]
        require(all(type(x) is str for x in invalid), "52 malformed withdrawal set")
        return set(invalid)

    def consume(self, ticket, job, decision, event, prediction, answer, groups, row, before, group):
        modern = (decision.get("special_circuit_duty") or {}).get("version") == 2
        require(("response_choice" in ticket) == modern and ("response_trial" in (answer or {})) == modern,
                "52 unbound response protocol")
        if not modern:
            return
        require(answer and answer["event"] == event["event_id"], "52 missing actual response")
        chosen = ticket["response_choice"]
        invalid = self.invalid(before(), "dispatch") if chosen.get("key") else set()
        expected = choose(ticket, job, self.labels, row["law"], groups, self.earlier, invalid)
        verify_record(chosen, expected)
        if chosen["source"]:
            require(chosen["source"] in prediction["event_reads"], "52 response revision outside signed reads")
        trial = answer["response_trial"]
        if chosen["law"] is not None:
            invalid = self.invalid(event, "settled")
        result = settle(ticket, job, chosen, event, group, row["observed"], row, groups, self.earlier, invalid)
        verify_record(trial, result)
        if trial["revision"]:
            self.earlier[trial["key"]] = dict(result, event=event["event_id"])
        row.update(choice=chosen, trial=trial, response_sources=sorted(set(dependencies(ticket, job)))
                   if chosen["law"] is not None else [])


def response_measure(row, step, origins, prior, counts, reads):
    """Recheck the frozen costs, origin and handoff again when combining signed game reports."""
    choice, trial = row.get("choice"), row.get("trial")
    if choice is None and trial is None:
        return
    require(choice and trial and choice["version"] == trial["version"] == 1 and choice["control"] is False
            and choice["key"] == trial["key"] and choice["arm"] == trial["arm"]
            and trial["consumer"] == "public_response_brier" and step["group"] == trial["group"]
            and trial["parent"] == choice["revision"], "52 detached response protocol")
    key = step["segment"], choice["key"]
    source = prior.get(key)
    sources = row["response_sources"]
    used = choice["status"] == "read"
    if used:
        require(source and source["event"] == choice["source"] and source["trial"]["revision"] == trial["parent"]
                and source["trial"]["next"] == choice["arm"] and source["step"] < row["step"]
                and origin(source["event"], source["trial"]["group"], sources, origins) == "separate",
                "52 detached response revision")
        sources = [*sources, source["event"]]
        counts["response_read"] += 1
    else:
        require(choice["revision"] is choice["source"] is None and choice["arm"] in (None, "mixture"),
                "52 unsolicited fallback")
    if choice["law"] is not None:
        require(choice["arm"] in ("reference", "mixture"), "52 missing selected forecast")
        law = row["baseline"] if choice["arm"] == "reference" else row["law"]
        verify_record(dict(law=choice["law"]), dict(law=law))
    if trial["loss"] is None:
        require(trial["status"] in ("withdrawn", "unread", "other_carrier", "unresolved_members",
                                    "unresolved_design") and all(trial[k] is None for k in (
                                        "alternative", "revision", "next", "observed")), "52 missing selected score")
        counts["response_unknown"] += 1
        if used:
            reads.append(dict(step=row["step"], event=row["event"], source=source["event"], revision=trial["parent"],
                              arm=choice["arm"], status=trial["status"], independent=None, gain=None))
        return
    require(row["settled"] and row["gain"] is not None and choice["law"] is not None
            and choice["key"] and row["observed"] == [trial["observed"]], "52 unscored response")
    ref = row["event"]
    status = origin(ref, step["group"], sources, origins)
    if status == "separate" and step["group"] != ref:
        status = "repeat"
    require(status == trial["status"], "52 wrong response origin")
    fallback = choice["arm"] == "reference"
    raw, base = row["brier"], row["baseline_brier"]
    selected, other = (base, raw) if fallback else (raw, base)
    verify_record(dict(loss=trial["loss"], alternative=trial["alternative"]), dict(loss=selected, alternative=other))
    counts.update(selected_paired=1, selected_better=int(selected < base), selected_worse=int(selected > base),
                  fallback=int(fallback))
    if used:
        independent = status == "separate"
        reads.append(dict(step=row["step"], event=ref, source=source["event"], revision=trial["parent"],
                          arm=choice["arm"], status=status, independent=independent,
                          gain=raw-selected if independent else None))
        if independent:
            counts.update(independent_reuse=1, independent_better=int(selected < raw),
                          independent_worse=int(selected > raw))
    if status == "separate":
        future = next_arm(base, raw)
        require(trial["next"] == future and trial["revision"] == revision(
            choice["key"], ref, row["forecast"], trial["observed"], future), "52 altered response trial")
        prior[key] = row
        counts["response_trials"] += 1
    else:
        require(trial["revision"] is trial["next"] is None, "52 dependent trial granted a revision")
        counts["response_dependent"] += 1


def response_scores(rows):
    selected = [r for r in rows if r.get("trial") and r["trial"]["loss"] is not None]
    independent = [r for r in selected if r["choice"]["status"] == "read" and r["trial"]["status"] == "separate"]
    result = {}
    for key, cases in (("selected_brier", selected), ("independent_brier", independent)):
        if not cases:
            continue
        raw = math.fsum(r["brier"] for r in cases)/len(cases)
        baseline = math.fsum(r["baseline_brier"] for r in cases)/len(cases)
        deployed = math.fsum(r["baseline_brier"] if r["choice"]["arm"] == "reference"
                             else r["brier"] for r in cases)/len(cases)
        result[key] = dict(events=len(cases), brier=deployed, original_brier=raw, baseline_brier=baseline,
                           gain=baseline-deployed, gain_over_original=raw-deployed)
    return result
