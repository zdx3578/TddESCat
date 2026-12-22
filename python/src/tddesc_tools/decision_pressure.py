"""Stage-local demand observed before an issued command, without access to its outcome."""
from bisect import insort
from collections import Counter, defaultdict

from .reuse_analysis import CompressionReview


DECISION_STAGES = ("observation", "ranking", "spatial", "programs", "arbitration", "prediction")
REQUESTS = "numeric_read_requests"


def program_reuse(work):
    """Count logical consumers separately from calls and from elapsed time."""
    bodies = work["program_root_rankings_computed"]
    reuse = work["program_root_rankings_reused"]
    issued = work["program_root_numeric_requests"]
    avoided = work["program_root_numeric_requests_skipped"]
    if bodies > 1 or (reuse or issued) and not bodies or issued > work[REQUESTS] or avoided != issued * reuse:
        raise ValueError("Unbound program ranking reuse")
    result = dict(computed=bodies, reused=reuse, reads=issued, skipped=avoided,
                  cursor_dependent=work["program_root_cursor_dependent"],
                  projected=work["program_projected_rankings"], saved_ns=None)
    fields = ("program_private_rankings", "program_menu_ids", "program_ranked_ids", "program_excluded_ids")
    if any(k in work for k in fields):
        calls, menu, ranked, excluded = (work[k] for k in fields)
        if (not all(k in work and type(work[k]) is int and work[k] >= 0 for k in fields)
                or not calls or calls < result["projected"] + result["cursor_dependent"]
                or menu != ranked + excluded):
            raise ValueError("Inconsistent private program demand")
        result["demand"] = dict(calls=calls, available_ids=menu, evaluated_ids=ranked, excluded_ids=excluded)
    return result


def goal_demand(work, other_reads):
    fields = ("goal_inputs", "goal_inputs_satisfied", "goal_producer_applications", "goal_producer_evaluations",
              "goal_producer_numeric_requests", "goal_producer_numeric_requests_skipped")
    if not any(k in work for k in fields) and not any(k.startswith("goal_filter_") for k in work):
        return None
    inputs, satisfied, uses, calls, reads, skipped = (work[k] for k in fields)
    if (not all(type(work[k]) is int and work[k] >= 0 for k in fields)
            or not inputs or satisfied > inputs or calls > uses or reads + other_reads > work[REQUESTS]
            or (uses and (not calls or satisfied == inputs)) or (reads and not calls)
            or (skipped and (not reads or calls == uses))):
        raise ValueError("Inconsistent goal producer demand")
    result = dict(inputs=inputs, satisfied=satisfied, uses=uses, calls=calls, reads=reads, skipped=skipped,
                  saved_ns=None)
    # Rules and pairs are counted before click coordinates are expanded.
    # A retained pair may have zero, one or many concrete action bindings.
    names = ("goal_filter_rules", "goal_filter_excluded", "goal_filter_pairs", "goal_filter_retained")
    if any(k in work for k in names):
        rules, excluded, pairs, kept = (work[k] for k in names)
        if (not all(k in work and type(work[k]) is int and work[k] >= 0 for k in names)
                or not 0 <= rules - excluded <= kept <= pairs - excluded or not rules <= pairs <= rules*(inputs-satisfied)
                or (rules == excluded) != (kept == 0) or (uses and not kept)):
            raise ValueError("Inconsistent pre-expansion goal support")
        result["support"] = dict(rules=rules, excluded=excluded, pairs=pairs, retained=kept)
    return result


class DecisionMonitor:
    """Use only earlier completed decisions in this Julia generation as comparators."""

    def __init__(self):
        self.samples = defaultdict(lambda: defaultdict(list))
        self.reports = {}
        self.pending = {}
        self.on_progress = None

    def observe(self, old, new):
        stage = old["stage"]
        if stage not in DECISION_STAGES:
            return
        generation, command = old["generation"], old["command"]
        if stage == "observation":
            self.pending[generation] = (command, old.get("before"), Counter(), defaultdict(Counter),
                                        defaultdict(CompressionReview))
        state = self.pending.get(generation)
        if state is None or state[:2] != (command, old.get("before")):
            return
        _, before, times, work, compression = state
        if new.get("reuse_version") == 1:
            compression[stage].include(new)
        times[stage] += new["previous_ns"]
        work[stage].update(new["counters"])
        if "program_sample" in new:
            if (stage != "programs" or new["stage"] != stage or new["command"] != command
                    or new["before"] != before or new["program_sample"] != dict(
                        start_ns=new["monotonic_ns"]-times[stage], elapsed_ns=times[stage])):
                raise ValueError("Unbound program progress")
            past = self.samples[generation]
            durations, volumes = past[stage, "ns"], past[stage, "requests"]
            prior = len(durations)
            middle = (prior - 1) // 2
            ns, n = times[stage], work[stage][REQUESTS]
            slower = prior > 0 and ns > durations[middle]
            larger = prior > 0 and n > volumes[middle]
            if self.on_progress:
                extra = dict(compression=compression[stage].report()) if stage in compression else {}
                self.on_progress(generation=generation, command=command, before=before, sequence=new["sequence"],
                                 elapsed_ns=ns, requests=n, prior=prior, time_growth=slower, read_growth=larger,
                                 review="inspect_repeated_work" if slower and larger else "observe",
                                 terminal=False, **extra)

        if new["stage"] != "seal":
            return
        del self.pending[generation]
        if tuple(times) != DECISION_STAGES:
            return
        elapsed = sum(times.values())
        requests = sum(w[REQUESTS] for w in work.values())
        prior = self.samples[generation]
        reports = []
        for name in DECISION_STAGES:
            ns, n = times[name], work[name][REQUESTS]
            durations, volumes = prior[name, "ns"], prior[name, "requests"]
            history = len(durations)
            middle = (history - 1) // 2
            dominant = 2 * ns > elapsed
            concentrated = 2 * n > requests
            time_growth = dominant and bool(history) and ns > durations[middle]
            read_growth = concentrated and bool(history) and n > volumes[middle]
            row = dict(stage=name, ns=ns, requests=n, prior=history, dominant=dominant, concentrated=concentrated,
                       median_ns=durations[middle] if history else None, median_requests=volumes[middle] if history else None,
                       time_growth=time_growth, read_growth=read_growth)
            if name == "programs":
                row["root"] = program_reuse(work[name])
            goals = goal_demand(work[name], row.get("root", {}).get("reads", 0))
            if goals:
                row["goal_producers"] = goals
            if name in compression:
                row["compression"] = compression[name].report()
            reports.append(row)
            insort(durations, ns)
            insort(volumes, n)
        # Joint dominance cannot occur at two stages. Neither dominance
        # nor a high read count is evidence that the work was redundant.
        focus = next((r for r in reports if r["time_growth"] and r["read_growth"]), None)
        self.reports[command, before] = dict(generation=generation, seal=new["sequence"], stages=reports,
                                             elapsed_ns=elapsed, requests=requests,
                                             focus=focus and focus["stage"])
        if compression:
            self.reports[command, before]["opportunities"] = [
                [r["stage"], op] for r in reports for op in r.get("compression", {}).get("targets", ())
            ]

    def report(self, command, before):
        return self.reports.get((command, before))
