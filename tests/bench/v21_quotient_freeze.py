"""Certify a finite control factor from sealed histories before any new SDK call."""

import argparse
from collections import Counter
from hashlib import sha256
from pathlib import Path
import resource
import time

from tests.bench import v21_control_cap_inputs as inputs
from tests.bench import v21_competing_dispatch as prior
from tests.bench import v21_quotient_model as model
from tests.bench.v21_competing_graphs import layout
from tests.bench.v21_competing_policy import before
from tests.bench.v21_unseen_protocol import digest, require, save


SCHEMA = "control-quotient-v1"
TABLES = ("diagrams.jsonl.gz", "contracts.jsonl.gz", "agenda.jsonl.gz")
PROTOCOL = dict(
    scope="all_old_opportunities_same_questions_same_commands_and_old_controls_plus_one_guarded_path_each",
    semantics="equal_continuation_keys_entire_occupation_trace_hold_and_conditional_outcomes",
    minimization="all_minimal_coordinate_separators_given_occupation_first_by_width_then_index",
    full="report_all_member_and_screen_misses_even_on_sufficient_projected_readings",
    recovery="terminal_suffix_only_unchanged_variable_and_protected_rows_with_unique_complementary_exchange",
    monitor="complete_occupation_references_external_goal_mask_and_any_extended_inventory_in_all_windows",
    boundary="no_action7_no_changed_menu_no_reset_or_terminal_continuation",
    prior="previous_adaptive_and_open_loop_controls_keep_their_own_stopping_rules",
    reuse="fresh_physical_session_per_guarded_plan_no_previous_receipt_reuse",
)


def sources():
    files = [Path(p) for p in (__file__, prior.__file__, model.__file__, model.NATIVE)]
    return {p.name: digest(p) for p in files}


def baseline(root, verified):
    check = root/"verified/check.json"
    proof = prior.gate(root/"signed", root/"frozen", root/"verified", check, verified)
    seal = inputs.read(root/"signed/sealed.json")
    require(len(seal["tallies"]) == len(inputs.SERIES) and
            all(item["result"] == digest(root/f"signed/offers-{j}.jsonl.gz")
                for j, item in enumerate(seal["tallies"], 1)), "changed signed input")
    jobs, policies = prior.tables(root/"frozen", proof)
    return proof, seal, jobs, policies


def plans(root, policies, counts):
    """Read the old pre-dispatch data only. There is no path to the earlier outcome logs."""
    rows = inputs.records(root/"frozen/opportunities.jsonl.gz")
    known = {}
    for j, series in enumerate(inputs.SERIES, 1):
        for i, item in enumerate(inputs.records(root/f"signed/offers-{j}.jsonl.gz")):
            meta = next(rows)
            counts["opportunities"] += 1
            require((series, i, i, meta["history"]) ==
                    (meta["series"], item["index"], meta["index"], item["observations"]), "wrong prefix")
            plan = item["arms"][0].get("plan") if item["arms"] else None
            if not plan:
                require("contract" not in meta, "spurious plan")
                counts["unplanned"] += 1
                continue
            address = meta["contract"]
            contract = policies[address]
            require(meta["history"] and item["key"][0] in range(1, 7) and
                    inputs.stamp(plan) == meta["plan"] and contract["bindings"] == plan["bindings"]
                    and contract["members"] == plan["members"] and plan["extent"] == contract["extent"]
                    and all(1 <= key[0] <= 6 and key[0] in plan["menu"] for key in plan["bindings"]),
                    "failed plan or legal menu binding")
            h, w = plan["extent"]
            pixels = bytes(plan["reference"][y+x*h] for y in range(h) for x in range(w))
            require(sha256(pixels).hexdigest() == contract["reference"] == item["image"], "wrong public image")
            initial = before(plan)
            require(all(pixels[x+y*w] == initial[k] for k, g in enumerate(contract["members"])
                        for x, y in g), "heterogeneous starting role")
            maps = layout(plan)
            key = (maps, initial)
            counts["plans"] += 1
            if address not in known:
                known[address] = key
                yield address, contract, maps, initial
            else:
                require(known[address] == key, "insufficient diagram key")
    require(next(rows, None) is None and set(known) == set(policies), "unmatched policy")


def schedule(jobs):
    """Keep all earlier controls. Dynamic stopping requires a fresh independent physical arm."""
    seen = set()
    for job in jobs:
        yield job
        if "feedback" in job["labels"]:
            cut = job["series"], job["index"]
            require(cut not in seen, "duplicate comparison")
            seen.add(cut)
            yield dict(job, commands=None, labels=["quotient"], id=job["id"]+".quotient")


def run(args):
    start = time.perf_counter_ns()
    proof, seal, jobs, policies = baseline(args.previous, args.checked_sha256)
    args.output.mkdir(parents=True)
    counts = Counter()
    stats = Counter()
    with inputs.writer(args.output/TABLES[0]) as report, inputs.writer(args.output/TABLES[1]) as record:
        native = model.Diagrams(report)
        native.start(args.gap, args.gap_root, seal["native"]["versions"])
        try:
            for address, packet, ops, values in plans(args.previous, policies, counts):
                nodes = model.compile_model(packet, ops, values, native, stats)
                record(dict(contract=address, nodes=nodes))
                counts["contracts"] += 1
        finally:
            native.finish()
    with inputs.writer(args.output/TABLES[2]) as write:
        for job in schedule(jobs):
            counts.update(sessions=1, added=int(job["labels"] == ["quotient"]),
                          prefix=job["index"]+1, budget=job["budget"])
            write(job)
    require(counts["plans"] == counts["added"] == proof["counts"]["plans"]
            and counts["opportunities"] == proof["counts"]["receipts"]
            and counts["sessions"] == proof["counts"]["sessions"]+counts["added"]
            and native.cost["native"] > 0, "missing original or projected intervention")
    frozen = dict(schema=SCHEMA, protocol=PROTOCOL, source=sources(), previous=args.checked_sha256,
                  origin=proof["origin"], diagrams=native.cost, versions=seal["native"]["versions"],
                  files={f: digest(args.output/f) for f in TABLES}, counts=counts, stats=stats)
    save(args.output/"frozen.json", frozen)
    save(args.output/"resources.json", dict(elapsed_ns=time.perf_counter_ns()-start,
                                           rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                                           children_kib=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss))
    print(digest(args.output/"frozen.json"), counts, stats, native.cost)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--checked-sha256", required=True)
    parser.add_argument("--gap", required=True, type=Path)
    parser.add_argument("--gap-root", required=True)
    run(parser.parse_args())
