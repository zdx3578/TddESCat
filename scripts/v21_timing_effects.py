"""Competing public write hypotheses before any clock consolidation."""

from collections import Counter
from itertools import pairwise

from scripts.v14_effect_alternatives import ConfirmationGroups, source_assessment
from scripts.v14_public_prefix import receipt_boundary

NAMES = ("cadence", "direct", "lag")
PAIRS = ((0, 1), (0, 2), (1, 2))


def edits(a, b):
    return {(x, y, v, b[y][x]) for y, line in enumerate(a) for x, v in enumerate(line) if v != b[y][x]}


def windows(prior, frames):
    return [edits(a, b) for a, b in pairwise([prior, *frames])]


def forecast(history, current, command, before, direct_parts):
    from scripts.v21_response_clocks import predict_clocks
    from scripts.v21_response_operator import primary_parts

    active = history if command[0] in range(1, 7) else []
    size = len(active)
    all_rows = list(range(size))
    selected = [i for i in all_rows if active[i][1] == command]
    previous = active[-1][1] if active else None
    deferred = [i for i in range(1, size) if active[i-1][1] == previous]
    pool = []

    def save(changes):
        raw = changes.hex() if isinstance(changes, bytes) else bytes(v for row in sorted(changes) for v in row).hex()
        if raw not in pool:
            pool.append(raw)
        return pool.index(raw) + 1

    def sources(indices, lag):
        ids = []
        for i in indices:
            if lag:
                ids.append(i-1)
            ids.append(i)
        if lag and indices:
            ids.append(size-1)
        return list(dict.fromkeys(k for i in ids for k in (active[i][2].origin, active[i][0]) if k is not None))

    def phase_wire(i):
        _, _, a, b = active[i]
        # Multi-frame traces keep only the compact change bytes collected
        # by the phase reader. A single phase needs no extra storage.
        return getattr(b, "timing", None) or [bytes(v for w in sorted(edits(a.pixels, b.pixels)) for v in w)]

    def candidate(indices, parts, *, clock=False, lag=False):
        original = sources(indices, lag)
        exact = [] if clock else [i for i in indices if active[i][2].pixels == current.pixels]
        if exact:
            trace = phase_wire(exact[-1])
            proofs = sources(exact, lag)
            if any(phase_wire(i) != trace for i in exact[:-1]):
                return dict(kind="conflict", sources=proofs, endpoint=None, phases=None)
            last = active[exact[-1]]
            return dict(kind="exact", sources=proofs, endpoint=save(edits(last[2].pixels, last[3].pixels)),
                        phases=[save(s) for s in trace])
        if lag and indices:
            parts = (direct_parts if indices == selected else
                     primary_parts(active, [active[i] for i in indices], current, True, 50))
        has_unknown = any(p["mode"] == "unknown" for p in parts)
        predicted = {tuple(w) for p in parts if p["mode"] != "unknown" for w in p["writes"]}
        if len({w[:2] for w in predicted}) != len(predicted):
            return dict(kind="conflict", sources=original, endpoint=None, phases=None)
        if not parts or has_unknown and not predicted:
            return dict(kind="unread", sources=original, endpoint=None, phases=None)
        endpoint = save(predicted)
        single = all(not getattr(active[i][3], "timing", None) for i in indices)
        return dict(kind="partial" if has_unknown else "projection",
                    sources=original if clock else sources(all_rows, False),
                    endpoint=endpoint, phases=[endpoint] if single else None)

    ticks = predict_clocks(active, current, integral=True, rank_duration=True)
    width = max((len(t["loss"]) for t in ticks), default=0)
    cadence = candidate(list(range(size-width, size)), ticks, clock=True)
    direct = candidate(selected, direct_parts)
    lag = candidate(deferred, (), lag=True)
    return dict(version=1, command=command, before=before, previous=previous, pool=pool,
                cadence=cadence, direct=direct, lag=lag)


def compare(predictions, observed):
    scores, pairs = [], []
    unknown = observed.copy()
    for predicted in predictions:
        if predicted is None:
            scores.append(None)
        else:
            unknown -= predicted
            scores.append(dict(expected=len(predicted), matched=len(observed & predicted),
                               missing=len(predicted-observed), extra=len(observed-predicted)))
    for i, j in PAIRS:
        a, b = predictions[i], predictions[j]
        if a is None or b is None:
            pairs.append(None)
        else:
            pairs.append(dict(shared=len(a & b), confirmed=len(a & b & observed), different=len(a ^ b)))
    return dict(observed=len(observed), unexplained=len(unknown), scores=scores, pairs=pairs)


def reset_condition(reset, event, prior):
    """Only the confirmed first picture of a continuous segment may condition its intervened samples."""
    if not reset or event["before_ref"] != reset["event_id"]:
        return None
    if not (type(reset["action"]["id"]) is int and type(event["action"]["id"]) is int
            and reset["action"] == {"id": 0} and reset["completion"] == event["completion"] == "confirmed"
            and reset["sequence"] < event["sequence"] and event["action"]["id"] in range(1, 7)
            and reset["version_refs"]["game"] == prior["game_id"] == event["version_refs"]["game"]
            and reset["intervention_group"] == prior["guid"] == event["intervention_group"]):
        raise ValueError("Invalid timing RESET evidence")
    return dict(event=reset["event_id"], child=event["event_id"], sequence=reset["sequence"],
                request=reset["request_sha256"], response=reset["response_blob"])


def interventions(known, ref, sources, initial):
    if initial and sources and sources[0] == initial["event"] and known.get(initial["event"]) is None:
        if (ref == sources[0] or len(sources) < 2 or sources[1] != initial["child"]
                or sources.count(initial["event"]) != 1):
            raise ValueError("Changed first timing intervention")
        sources = sources[1:]
    return source_assessment(known, ref, sources)["source_status"]


def settle(ticket, event, prior, response, groups):
    ref = event["event_id"]
    models = [ticket[k] for k in NAMES]
    known = ConfirmationGroups(groups or {})
    origins = [source_assessment(known, ref, m["sources"])["source_status"] for m in models]
    report = dict(event=ref, origins=origins, control=False)
    if "initial" in ticket:
        report["interventions"] = [interventions(known, ref, m["sources"], ticket["initial"]) for m in models]
    old = prior["frame"][-1]
    frames = response["frame"]
    if (not frames or receipt_boundary(event, prior, response) != "continuous" or
            any(list(map(len, f)) != list(map(len, old)) for f in frames)):
        return dict(report, status="boundary", endpoint=None, phases=None)
    pool = {None: None}
    for i, word in enumerate(ticket["pool"], 1):
        raw = bytes.fromhex(word)
        pool[i] = {tuple(raw[j:j+4]) for j in range(0, len(raw), 4)}
    endpoint = compare([pool[m["endpoint"]] for m in models], edits(old, frames[-1]))
    phases = []
    for i, actual in enumerate(windows(old, frames)):
        local = [pool[m["phases"][i]] if m["phases"] and len(m["phases"]) == len(frames) else None for m in models]
        phases.append(compare(local, actual))
    return dict(report, status="measured", endpoint=endpoint, phases=phases)


class TimingAudit:
    def __init__(self):
        self.counts = Counter()
        self.models = {k: Counter() for k in NAMES}

    @staticmethod
    def inputs(session, decision, check, required, operator):
        version = session.get("timing_effect_version", 0)
        if type(version) is not int or version not in (0, 1) or version and operator != 50:
            raise ValueError("Invalid timing effect protocol")
        if "timing_origin_version" in session:
            v = session["timing_origin_version"]
            if type(v) is not int or v != 1 or version != 1:
                raise ValueError("Invalid timing origin protocol")
        enabled = bool(version and required)
        if ("timing_effects" in decision) != enabled or ("timing_effects" in check) != enabled:
            raise ValueError("Missing or unrequested timing hypotheses")
        return [] if enabled else None

    def verify(self, history, current, parts, command, decision, check, event, prior, response, groups,
               *, origins=False):
        from scripts.v21_response_operator import encoded

        ticket = forecast(history, current, command, event["before_ref"], parts)
        if origins:
            ticket["initial"] = history[0][2].initial if history and command[0] in range(1, 7) else None
        if encoded(ticket) != encoded(decision["timing_effects"]):
            raise ValueError("Timing hypotheses differ from the frozen public prefix")
        actual = settle(ticket, event, prior, response, groups)
        if encoded(actual) != encoded(check["timing_effects"]):
            raise ValueError("Timing effects differ from the original receipt")
        self.counts[actual["status"]] += 1
        if actual["status"] != "measured":
            return
        for i, k in enumerate(NAMES):
            m = self.models[k]
            m[ticket[k]["kind"]] += 1
            score = actual["endpoint"]["scores"][i]
            if score is not None:
                m[actual["origins"][i]] += 1
                if "interventions" in actual:
                    m["intervention_" + actual["interventions"][i]] += 1
                m["duration_unresolved"] += any(p["scores"][i] is None for p in actual["phases"])
        for p in actual["phases"]:
            self.counts["windows"] += 1
            self.counts["unexplained_writes"] += p["unexplained"]
            self.counts["observed_writes"] += p["observed"]
            self.counts["overlapping_windows"] += any(q and q["confirmed"] for q in p["pairs"])
            self.counts["divergent_windows"] += any(q and q["different"] for q in p["pairs"])

    def report(self):
        return dict(windows=dict(self.counts), models={k: dict(v) for k, v in self.models.items()}, control=False)
