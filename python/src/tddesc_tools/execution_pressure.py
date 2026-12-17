"""Incremental phase accounting for an independent reviewer. No solver-facing write API."""
from collections import Counter, defaultdict
import json
import os
import stat

# Version 1 treated every counter as a construction. Retain it for replay of
# the original unversioned investigation records only.
INVESTIGATIONS_VERSION = 2


class PhaseReader:
    def __init__(self, public):
        self.path = public / "learning/execution.jsonl"
        self.offset = 0
        self.identity = None
        self.last = {}
        self.work = defaultdict(Counter)
        self.stages = defaultdict(Counter)
        self.waits = defaultdict(Counter)
        self.commands = {}

    def refresh(self):
        try:
            fd = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except FileNotFoundError:
            if self.identity:
                raise ValueError("Execution stream disappeared")
            return
        with os.fdopen(fd, "rb") as stream:
            st = os.fstat(fd)
            key = (st.st_dev, st.st_ino)
            if not stat.S_ISREG(st.st_mode) or self.identity not in (None, key) or st.st_size < self.offset:
                raise ValueError("Changed execution stream")
            self.identity = key
            stream.seek(self.offset)
            for line in stream:
                if not line.endswith(b"\n"):
                    break
                r = json.loads(line)
                old = self.last.get(r["generation"])
                if old is None:
                    if r["sequence"] != 1 or r["stage"] != "startup" or r["previous_ns"] is not None:
                        raise ValueError("Missing process start")
                elif (r["sequence"] != old["sequence"] + 1 or old["stage"] in {"closed", "failed", "cancelled"}
                      or r["monotonic_ns"] - old["monotonic_ns"] != r["previous_ns"] or r["previous_ns"] < 0):
                    raise ValueError("Broken stage accounting")
                else:
                    request = (old["generation"], old["command"])
                    self.commands[old["command"]] = request
                    self.stages[request][old["stage"]] += r["previous_ns"]
                    self.work[request].update(r["counters"])
                    for call in r["calls"]:
                        self.waits[request].update({k: v for k, v in call["counts"].items()
                                                   if k in ("lock", "wait_read", "service_ns", "caller_ns")})
                self.last[r["generation"]] = r
                self.offset += len(line)

    def window(self, commands):
        self.refresh()
        totals, work, bridge = Counter(), Counter(), Counter()
        missing, generations = [], set()
        for command in commands:
            req = self.commands.get(command)
            if req is None:
                missing.append(command)
                continue
            generations.add(req[0])
            totals.update(self.stages[req])
            work.update(self.work[req])
            bridge.update(self.waits[req])
        return dict(exclusive_ns=dict(totals), work=dict(work), bridge_inclusive_ns=dict(bridge),
                    missing_commands=missing, generations=sorted(generations))


def investigations(profile, settlements, review_cost_ns, *, version=INVESTIGATIONS_VERSION):
    """Pareto order actual work, preserving incomparable objectives and outstanding evidence."""
    if type(version) is not int or version not in (1, 2):
        raise ValueError("Unsupported investigation version")
    candidates = []
    def add(kind, source, elapsed, repeated):
        candidates.append(dict(kind=kind, source=source, observed_ns=elapsed, repeated=repeated,
                               disposition="inspect_only", saved_ns=None))

    # Wait and service are included in the caller. Never add them to the parent.
    for stage, elapsed in profile["exclusive_ns"].items():
        if elapsed:
            add("stage", stage, elapsed, 0)
    for field, count in profile["work"].items():
        if not count:
            continue
        if version == 2:
            # Counters stay in the immutable profile. Averted work is not an
            # invocation and gives no measurement of time saved.
            if field.endswith("_skipped") or field == "joint_domains_without_witnesses":
                continue
            if field in ("source_requests", "source_eligibility", "numeric_read_requests"):
                add("request", field, None, count)
                continue
        add("construction", field, None, count)
    aliases = sum(row.get("aliases") or 0 for row in settlements)
    if aliases:
        add("representation", "declaration_aliases", None, aliases)
    if review_cost_ns:
        add("review", "independent_worker", review_cost_ns, 0)
    # Do not compare unlike units. Missing measurements are not zero.
    maxima = {}
    for item in candidates:
        family = item["kind"]
        score = item["observed_ns"] if item["observed_ns"] is not None else item["repeated"]
        maxima[family] = max(maxima.get(family, score), score)
    return [c for c in candidates if (c["observed_ns"] if c["observed_ns"] is not None else c["repeated"])
            == maxima[c["kind"]]]
