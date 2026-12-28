"""Reconcile separately checked effects on one public attempt before pooling any fractions."""
from collections import Counter

from scripts.v22_effect_metrics import EXTENSIONS, FEEDBACK, GOALS, SOURCES
from scripts.v22_health import identity, rate, require


def score(fields, counts):
    out = {}
    for metric, (a, b) in fields.items():
        x, y = counts.get(a, 0), counts.get(b, 0)
        require(type(x) is type(y) is int and 0 <= x <= y, "invalid settled population "+metric)
        out[metric] = rate(x, y)
    return out


def providers():
    # The catalogue is inert. Only a verifier that will actually consume
    # the measurements needs to load the specialist and transfer readers.
    from importlib import import_module
    for name in EXTENSIONS:
        yield name, import_module("scripts.v22_"+name)


# Each of these single-task readers already records the complete stream.
# Reuse it to avoid duplicating the snapshots in every persisted report.
EVENT_STREAMS = {"rewrite_effects": "38", "incremental_effects": "58"}


def check_steps(section, part, actions, events):
    if section in EVENT_STREAMS:
        table = part["tasks"][EVENT_STREAMS[section]]["events"]
        anchors = events if section == "rewrite_effects" else actions
        require(len(table) == len(anchors), "missing specialist source")
        keys = ("event", "step", "segment", "before", "action", "command", "response", "boundary")
        for row, anchor in zip(table, anchors, strict=True):
            require(all(row[k] == anchor[k] for k in keys)
                    and (not anchor["action"][0] or row["decision"] == anchor["decision"]),
                    "foreign specialist source")
        return
    steps = part["steps"]
    require(len(steps) == len(actions), "missing specialist step")
    for i, row in enumerate(steps, 1):
        require(row["step"] == i, "reordered specialist step")
        keys = ("event", "step", "decision", "action", "segment")
        match(row, actions, keys)
    for table in part["tasks"].values():
        for row in table["events"]:
            match(row, actions, ("step", "event"))


def match(row, actions, fields):
    step = row["step"]
    require(type(step) is int and 1 <= step <= len(actions), "foreign effect step")
    action = actions[step-1]
    require(all(row[key] == action[key] for key in fields), "effect crossed public event "+str(step))


def checked_sections(report, sections):
    """Validate common event links for the requested consumers. Full attempts require all sections."""
    origin = report["evidence"]
    actions = [e for e in origin["events"] if e["action"][0]]
    require(len(actions) == report["actions"] and len({e["event"] for e in actions}) == len(actions)
            and all(e["step"] == n for n, e in enumerate(actions, 1)), "repeated or missing effect root")
    anchor = ("step", "event", "command", "action", "before", "decision", "boundary", "group")
    goals = report["goal_effects"]
    scores = {}
    for section in sections:
        part, definitions = report[section], SOURCES[section]
        require(part["game"] == report["game"] and part["actions"] == len(actions) and part["version"] == 1
                and part["last_prefix"] == origin["last_prefix"] and part["tasks"].keys() == definitions.keys(),
                "foreign effect report "+section)
        if section in EXTENSIONS:
            check_steps(section, part, actions, origin["events"])
        for task, fields in definitions.items():
            table = part["tasks"][task]
            measured = score(fields, table["counts"])
            require(measured == table["rates"], "settled denominators do not match "+task)
            scores.update(measured)
    require(len(goals["receipts"]) == len(actions), "missing goal receipts")
    for i, row in enumerate(goals["receipts"], 1):
        require(row["step"] == i, "reordered goal receipt")
        match(row, actions, anchor)
    for table in report["reading_effects"]["tasks"].values():
        for row in table["events"]:
            match(row, actions, (*anchor, "response", "segment"))
    for task, table in goals["tasks"].items():
        require(len(table["events"]) == len(actions), "incomplete goal steps")
        for i, row in enumerate(table["events"], 1):
            require(row["step"] == i, "repeated goal step")
            match(row, actions, ("event", "step", "segment"))
    return scores, actions, anchor


def attempt(report, *, require_complete=False):
    """No activity tags. Each row must point back to the same command and observed response."""
    sections = [key for key in SOURCES if key != "feedback_effects"]
    if not any(key in report for key in sections):
        require(not require_complete, "missing independent effects")
        return {}
    require(all(key in report for key in sections), "partial independent effects")
    scores, actions, anchor = checked_sections(report, sections)
    if "phase_consumption" in report:
        from scripts.v22_repair_review import verified_repairs
        verified_repairs(report)
    goals = report["goal_effects"]
    proofs = report["proof_effects"]
    require(len(proofs["steps"]) == len(actions), "missing receipt comparison")
    for i, (row, proof) in enumerate(zip(goals["receipts"], proofs["steps"], strict=True), 1):
        require(row["step"] == proof["step"] == i and row["prefix"] == proof["prefix"], "incorrect effect prefix")
        match(proof, actions, (*anchor, "sequence", "response", "root", "checkpoint", "segment"))
    for table in proofs["tasks"].values():
        for row in table["rows"]:
            match(row, actions, ("step", "event"))
    return scores


def diagnostic(detail, health):
    """Return only the compact linkage for collection.json. Raw issues stay in reflection.json."""
    require(detail["game"] == health["game"] and detail["ordinary"] == health["actions"]
            and detail["tasks"].keys() == detail["counts"].keys() == FEEDBACK.keys(), "feedback scope")
    actions = [e for e in health["evidence"]["events"] if e["action"][0]]
    require(len(actions) == detail["ordinary"], "feedback command count")
    rates = {}
    for task, fields in FEEDBACK.items():
        item = detail["tasks"][task]
        measured = score(fields, detail["counts"][task])
        require(measured == item["rates"], "feedback denominator "+task)
        rates.update(measured)
        for row in item["events"]:
            match(row, actions, ("step", "event", "before", "command", "action"))
    return dict(game=health["game"], chain=health["chain"], actions=health["actions"],
                effects=identity(detail), counts=detail["counts"], rates=rates)


def reviewed(report, feedback=None):
    result = attempt(report)
    if feedback is not None:
        require(result and all(report[k] == feedback[k] for k in ("game", "chain", "actions"))
                and feedback["counts"].keys() == FEEDBACK.keys(), "feedback from another receipt chain")
        checks = {k: v for task, fields in FEEDBACK.items()
                  for k, v in score(fields, feedback["counts"][task]).items()}
        require(feedback["rates"] == checks, "altered feedback rates")
        result.update(checks)
    return result


def goal_totals(report):
    require(not report["causal_authority"] and report["control_gain"] is None, "unsigned intervention credit")
    totals = {key: Counter() for key in GOALS}
    for task, table in report["tasks"].items():
        counts = totals[task]
        for row in table["events"]:
            counts.update(row["counts"])
        if task == "28":
            outcomes = {}
            for rev in report["revisions"]:
                if rev.get("independent"):
                    event = rev["event"]
                    require(outcomes.setdefault(event, rev["result"]) == rev["result"], "mixed reuse at same event")
            counts.update(independent_reuses=len(outcomes), revision_candidates=len(report["revisions"]),
                          repaired=sum(outcomes.values()))
        if task == "26":
            # Only the open final comparison is censored by the end of the attempt.
            tail = table["counts"].get("tail_truncated", 0) - counts["tail_truncated"]
            require(tail in (0, 1), "repeated end-of-attempt truncation")
            counts["tail_truncated"] += tail
        require(counts == Counter(table["counts"]), "miscounted goal consumption "+task)
    return totals


def batch(rows, *, formal=False):
    from scripts.v22_evidence_effects import evidence_batch
    from scripts.v22_reading_effects import reading_batch
    from scripts.v22_proof_effects import proof_batch

    output = evidence_batch(rows)
    if not output:
        require(not formal and not any(attempt(r["health"]) for r in rows), "missing effect settlement")
        return {}, {}
    output["reading_effects"] = reading_batch(rows)
    output.update(proof_batch(rows))
    for section, reader in providers():
        output[section] = reader.batch(rows)
    available = ["feedback_effects" in r.get("reflection", {}) for r in rows]
    require(all(available) or (not formal and not any(available)), "missing per-game feedback")
    goals = {task: Counter() for task in GOALS}
    feedback = {task: Counter() for task in FEEDBACK}
    for row in rows:
        report = row["health"]
        terminal = row.get("reflection", {}).get("feedback_effects")
        reviewed(report, terminal)
        for task, counters in goal_totals(report["goal_effects"]).items():
            goals[task].update(counters)
        if terminal:
            for task, counts in terminal["counts"].items():
                feedback[task].update(counts)
    def combined(populations, spec):
        return dict(tasks={task: dict(counts=dict(c), rates=score(spec[task], c)) for task, c in populations.items()})
    output["goal_effects"] = combined(goals, GOALS)
    if all(available):
        output["feedback_effects"] = combined(feedback, FEEDBACK)
    scores = {}
    for report in output.values():
        if "rates" in report:
            scores.update(report["rates"])
        else:
            for item in report["tasks"].values():
                scores.update(item["rates"])
    return output, scores
