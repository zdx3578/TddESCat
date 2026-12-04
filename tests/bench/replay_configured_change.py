"""Enumerate the native configured-change fixtures and verify their original evidence."""

from copy import deepcopy
import itertools
import json
import math
from pathlib import Path
import sys

from tests.bench.v14_computation_process import checked_change_comparison, close, log_sum
from tests.bench.v14_surprise_evidence import checked_frozen_change_rate, checked_surprise


def replay(case):
    p, feedback, job, config, decision = (case[k] for k in ("prediction", "feedback", "job", "config", "decision"))
    checked_frozen_change_rate(p, config)
    actual = feedback["actual"]
    cells = list(itertools.product(*(t["domain"] for t in p["targets"])))
    seen = [i for i, row in enumerate(cells) if all(v is None or v == x for v,x in zip(actual,row,strict=True))]
    member_logs = {}
    for member, score in zip(p["members"], feedback["members"], strict=True):
        logs = [-math.inf if v is None else v for v in member["forecast"]["log_probabilities"]]
        likelihood = log_sum(logs[i] for i in seen)
        status = "scored" if math.isfinite(likelihood) else "structural_conflict"
        actual_log = score["log_probability"]
        if score["id"] != member["id"] or score["status"] != status or (
                actual_log is not None if status == "structural_conflict" else not close(actual_log, likelihood)):
            raise ValueError("Member likelihood differs from enumeration of the frozen receipt")
        member_logs[member["id"]] = logs
    checked_change_comparison(p, job, actual, member_logs, {}, set(), feedback["change_comparison"])
    checked_surprise(p, feedback, decision)


def main():
    cases = {case["name"]: case for case in json.loads(Path(sys.argv[1]).read_bytes())["cases"]}
    for case in cases.values():
        replay(case)

    def rate(case):
        case["prediction"]["change_rate"]["probability"] = 0.6

    def omitted(case):
        case["prediction"].pop("change_rate")

    def wrong_input(case):
        case["prediction"]["change_rate"]["input"] = "changed-after-dispatch"

    def wrong_hypothesis(case):
        case["prediction"]["change_hypothesis"]["kind"] = "another_process"

    def unknown_prior(case):
        case["prediction"]["change_rate"] = deepcopy(cases["rate-0.25"]["prediction"]["change_rate"])

    def posterior(case):
        case["feedback"]["change_comparison"]["change_probability"] = 0.3

    def false_zero(case):
        case["feedback"]["surprise"]["entries"]["shannon.mixed"]["reason"] = "structural_zero"

    def false_positive(case):
        case["feedback"]["change_comparison"]["change_probability"] = 1e-12

    def numeric_error(case):
        case["feedback"]["surprise"]["entries"]["absolute_error.mixed"]["value"][0]["value"] = 0.25

    def omit_family(case):
        case["prediction"].pop("variational_contract")

    def wrong_prior(case):
        case["prediction"]["variational_contract"]["prior"] = "frozen_structure_prior"

    def wrong_winner(case):
        case["feedback"]["surprise"]["variational_fit"]["winner"] = ["2"]

    def wrong_size_objective(case):
        case["feedback"]["surprise"]["variational_fit"]["size_objectives"][1] += 0.2

    def wrong_gap(case):
        case["feedback"]["surprise"]["variational_fit"]["posterior_gap"] = 0.0

    def fake_zero_evidence_fit(case):
        case["feedback"]["surprise"]["variational_fit"] = cases["rate-0.25"]["feedback"]["surprise"]["variational_fit"]

    def wrong_read_positions(case):
        case["feedback"]["surprise"]["variational_fit"]["read_positions"] = [1, 2]

    corruptions = (
        ("rate-0.25", rate, "declared run process"),
        ("rate-0.25", omitted, "declared run process"),
        ("rate-0.25", wrong_input, "declared run process"),
        ("rate-0.25", wrong_hypothesis, "hypothesis differs"),
        ("no-prior", unknown_prior, "declared run process"),
        ("rate-0.25", posterior, "Change posterior differs"),
        ("underflow-event", false_zero, "receipt mass qualification"),
        ("underflow-posterior", false_positive, "Change posterior differs"),
        ("rate-0.25", numeric_error, "frozen typed effect comparison"),
        ("rate-0.25", omit_family, "Frozen variational family"),
        ("rate-0.25", wrong_prior, "Frozen variational family"),
        ("rate-0.25", wrong_winner, "Variational optimum"),
        ("rate-0.25", wrong_size_objective, "Variational optimum"),
        ("rate-0.25", wrong_gap, "Variational optimum"),
        ("structural-zero", fake_zero_evidence_fit, "unqualified minimum"),
        ("partial-read", wrong_read_positions, "Variational optimum"),
    )
    for name, mutate, reason in corruptions:
        case = deepcopy(cases[name])
        mutate(case)
        try:
            replay(case)
        except ValueError as error:
            if reason in str(error):
                continue
            raise
        raise AssertionError(f"Accepted changed evidence from {mutate.__name__}")
    print(json.dumps(dict(verified=len(cases), rejected_mutations=len(corruptions)), sort_keys=True))


if __name__ == "__main__":
    main()
