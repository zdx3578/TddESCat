"""Precommit cross-family control choices without importing any intervention outcome."""

import argparse
from collections import Counter
from pathlib import Path
import resource
import subprocess
import time

from tests.bench import v21_cross_control_protocol as protocol
from tests.bench.v21_control_cap_inputs import read, records, stamp, writer
from tests.bench.v21_control_protocol import digest, require, save


SCHEMA = "cross-family-control-v1"
BENCH = Path(__file__).resolve().parent
PREIMAGE = BENCH/"v21_control_preimages.g"
RULES = dict(
    source="ordinary_closed_other_families_only_target_uses_settled_prefix",
    opportunities="all_archived_joint_dispatches_unchanged_comparator_target_and_original_command_order",
    projection="retained_target_members_only_without_conflicting_local_writes",
    baseline="all_original_joint_candidates_protocol41_local_edits_and_witnessed_holds",
    goal="all_original_target_cells_reached_and_no_cell_reached_by_original_comparator",
    choice="retain_covered_anchor_else_complete_substitute_else_original",
    physical="changed_target_values_or_choices_relative_to_local",
    aliases="same_prefix_same_command_only_in_each_opening",
    controls="old_anchor_old_comparator_all_four_choices_and_every_altered_target_command",
    reports="historical_panel_and_fresh_physical_contrasts_separately",
    boundary="action7_or_reset_only_in_replayed_prefix_no_discontinuity_as_success",
)


def dependencies():
    names = ["v21_cross_control_"+s for s in ("public.py", "sources.py", "projection.jl", "protocol.py", "freeze.py")]
    names.extend(["v21_control_preimages.g", "v21_control_protocol.py", "v21_control_cap_inputs.py",
                  "v21_cap_stream.py", "v21_unseen_protocol.py"])
    return {p: digest(BENCH/p) for p in names}


def files(opts):
    locations = dict(public=opts.public/"public.jsonl.gz", exposure=opts.public/"public.json",
                     sources=opts.inputs/"inputs.json", projection=opts.projection/"projection.jsonl.gz",
                     projection_source=opts.projection/"evidence.jsonl.gz", roles=opts.projection/"projection.json",
                     signed=opts.signed, programs=opts.programs)
    return {k: digest(p) for k, p in locations.items()}


def atom(length, hits, rival_no):
    return length, hits, int(rival_no == length)


def native(queries, gap, root):
    """A zero-hit symbol has no negative meaning. Only an explicit complete rival miss permits 5."""
    require(queries, "empty control panel")
    text = " ".join(str(v) for item in queries for v in item)
    cmd = [gap, "-l", root, "-K", "640m", "-o", "576m", "-b", "-q", "-r", "-A",
           "--quitonbreak", "--alwaystrace", PREIMAGE]
    result = subprocess.run(cmd, input=text+"\nend\n", text=True, capture_output=True, check=True)
    versions, symbols = result.stdout.splitlines()
    require(not result.stderr and versions.startswith("native ") and len(symbols) == len(queries),
            "unverified GAP result")
    for symbol, (n, hits, strict_rival) in zip(symbols, queries, strict=True):
        want = ("5" if strict_rival else "1") if n == hits else "2" if hits == 0 else "0"
        require(symbol == want, "different native preimage")
    return dict(versions=versions.split()[1:], symbols=symbols, queries=queries,
                input_bytes=len(text)+5, output_bytes=len(result.stdout))


def measure(issue, test, audit, resources, bank, counters, pool, used):
    projection = protocol.projected(issue, audit, resources, counters)
    signed, forecasts = protocol.actions(issue, test, projection, bank)
    result = dict(game=issue["game"], step=issue["step"], prefix=issue["prefix"], proposal=stamp(test),
                  readings={}, target_changes={}, delta={})
    n = len(issue["target"])
    if not n:
        return result
    anchor = issue["commands"].index(issue["baseline"])
    local = forecasts["local"]
    for arm, rows in forecasts.items():
        answers = protocol.scores(issue, rows)
        result["readings"][arm] = answers
        result["target_changes"][arm] = []
        result["delta"][arm] = []
        for j, (base, trial) in enumerate(zip(local, rows, strict=True)):
            key = atom(n, answers[j]["hit"], answers[anchor]["miss"])
            pool.add(key)
            counters["candidates"] += 1
            fields = signed[arm][j]
            used.update(fields["programs"])
            if trial != base or fields["programs"]:
                result["delta"][arm].append(dict(index=j, forecast=fields))
            if trial.resolved(issue["target"]) != base.resolved(issue["target"]):
                result["target_changes"][arm].append(j)
    return result


def decide(issue, table, lookup):
    require((issue["game"], issue["step"], issue["prefix"]) ==
            (table["game"], table["step"], table["prefix"]), "unbound control readings")
    size = len(issue["target"])
    result = dict(game=issue["game"], step=issue["step"], prefix=issue["prefix"], table=stamp(table),
                  target=stamp(issue["target"]), choices={}, branches=[], changed=False, changed_choice=False)
    if not size:
        require(not table["readings"], "new target without authorization")
        return result
    commands = issue["commands"]
    rival = commands.index(issue["baseline"])
    selected = []
    for name in protocol.ARMS:
        scores = table["readings"][name]
        flags = [lookup[atom(size, row["hit"], scores[rival]["miss"])] for row in scores]
        answer = protocol.select(issue, scores, flags)
        answer.pop("scores")
        result["choices"][name] = answer
        selected.append(commands.index(answer["selected"]))
    require(selected[0] == commands.index(issue["local"]["selected"]), "changed local selection")
    result["changed_choice"] = len(set(selected)) > 1
    result["changed"] = any(table["target_changes"].values()) or result["changed_choice"]
    if result["changed"]:
        owners = [[] for _ in commands]
        owners[commands.index(issue["action"])].append("original")
        owners[rival].append("baseline")
        for name, choice in zip(protocol.ARMS, selected, strict=True):
            owners[choice].append(name)
            for j in table["target_changes"][name]:
                owners[j].append("changed."+name)
        result["branches"] = [dict(command=c, roles=r) for c, r in zip(commands, owners, strict=True) if r]
    return result


def freeze(opts):
    started = time.perf_counter_ns()
    source = files(opts)
    observations = protocol.catalogue(opts.public, opts.inputs)
    bank = protocol.program_manifest(records(opts.programs), observations)
    projections = protocol.prior_projection(opts.projection, opts.inputs, observations)
    opts.output.mkdir(parents=True)
    counts = Counter(programs=len(bank))
    scope = Counter()
    queries = set()
    used = set()
    public = opts.public/"public.jsonl.gz"
    proposals = records(opts.signed)
    readings = opts.output/"readings.jsonl.gz"
    with writer(readings) as write:
        for row, packet, legacy in zip(records(public), proposals,
                                       records(opts.projection/"projection.jsonl.gz"), strict=True):
            table = measure(row, packet, legacy, projections, bank, counts, queries, used)
            write(table)
            counts.update(dispatch=1, targets=int(bool(row["target"])), isolated=int(row["action"][0] == 7))
    counts["unused_programs"] = len(set(bank)-used)
    require(used <= bank.keys() and counts["role_queries"] == read(opts.projection/"projection.json")["stats"]["role_queries"],
            "incorrect transfer support")
    answer = native(sorted(queries), opts.gap, opts.gap_root)
    save(opts.output/"preimages.json", answer)
    lookup = dict(zip(sorted(queries), answer["symbols"], strict=True))
    agenda = opts.output/"agenda.jsonl.gz"
    with writer(agenda) as write:
        for row, table in zip(records(public), records(readings), strict=True):
            decision = decide(row, table, lookup)
            write(decision)
            if decision["changed"]:
                counts.update(affected=1, switched=int(decision["changed_choice"]),
                              sessions=len(decision["branches"]))
                scope[row["game"]] += 1
            for arm in protocol.ARMS:
                changes = table["target_changes"].get(arm, [])
                counts[arm+"_changed"] += len(changes)
                counts[arm+"_affected"] += bool(changes)
    require(source == files(opts), "source changed while freezing")
    manifest = dict(schema=SCHEMA, rules=RULES, submitted=source, source=dependencies(), totals=counts,
                    scope=scope, atoms=len(queries), native=answer["versions"],
                    output={p.name: digest(p) for p in (readings, agenda, opts.output/"preimages.json")})
    save(opts.output/"frozen.json", manifest)
    save(opts.output/"resources.json", dict(elapsed_ns=time.perf_counter_ns()-started,
                                           rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                                           children_kib=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss))
    print(digest(opts.output/"frozen.json"), counts, len(queries), scope)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("public", "inputs", "projection", "signed", "programs", "output"):
        parser.add_argument(field, type=Path)
    parser.add_argument("--gap", type=Path, required=True)
    parser.add_argument("--gap-root", required=True)
    freeze(parser.parse_args())
