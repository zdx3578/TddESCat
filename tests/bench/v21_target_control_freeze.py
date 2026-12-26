"""Seal original and newly generated questions together before inspecting any physical outcomes."""

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import resource
import subprocess
import time

from tests.bench import v21_target_control_compile as compiler
from tests.bench.v21_control_cap_inputs import read, records, stamp, writer
from tests.bench.v21_control_protocol import digest, require, save
from tests.bench.v21_cross_control_freeze import atom, native
from tests.bench.v21_cross_control_protocol import PUBLIC
from tests.bench.v21_target_control_query import answer as read_position, commitments


SCHEMA = "prefix-member-control-v1"
BENCH = Path(__file__).resolve().parent
RULES = dict(
    fixed="retain_local_if_covered_else_try_historical_click_else_keep_local",
    cautious="replace_uncovered_old_choice_only_on_full_and_explicit_rival_denial",
    new="derive_restore_and_continue_only_from_previous_observation_before_consulting_candidates",
    distinct="exclude_duplicate_original_goals_and_never_add_new_success_to_the_old_denominator",
    original="original_comparator_unchanged_in_every_question",
    search="preserve_covered_anchor_else_first_full_local_nonrival_then_best_whole_witness",
    negative="discard_disagreed_nearest_contexts_and_conflicting_local_commitments",
    priority="favour_tested_minimal_context_support_count_complete_region_distance_recency_command",
    physical="reuse_only_identical_archived_pairs_else_start_independent_public_session",
    unknown="unknown_never_satisfies_either_hit_or_explicit_miss",
    coverage="retain_nomination_under_shared_hit_and_report_strict_eligibility_separately",
    boundary="never_promote_unknown_or_discontinuous_return_to_control",
    history="one_development_trajectory_per_role_prior_ordinary_steps_only",
)


def sources():
    files = ("v21_target_control_freeze.py", "v21_target_control_members.g", "v21_control_preimages.g",
             "v21_cross_control_freeze.py", "v21_cross_control_protocol.py", "v21_control_protocol.py",
             "v21_control_cap_inputs.py", "v21_cap_stream.py")
    return compiler.sources() | {k: digest(BENCH/k) for k in files}


def native_members(inputs, gap, root, batch_size=256):
    require(inputs and len(inputs) == len(set(inputs)) and batch_size > 0, "empty or redundant requests")
    chunks = [inputs[n:n+batch_size] for n in range(0, len(inputs), batch_size)]
    payload = "".join(" ".join(str(v) for t in chunk for v in t)+"\n" for chunk in chunks)+"end\n"
    cmd = [gap, "-l", root, "-K", "640m", "-o", "576m", "-b", "-q", "-r", "-A", "--quitonbreak",
           "--alwaystrace", BENCH/"v21_target_control_members.g"]
    result = subprocess.run(cmd, input=payload, capture_output=True, text=True, check=True)
    versions, *answers = result.stdout.splitlines()
    require(versions.startswith("native ") and not result.stderr and
            all(len(x) == len(y) for x, y in zip(answers, chunks, strict=True)), "unverified CAP member proof")
    output = "".join(answers)
    for code, (desired, chosen, rival) in zip(output, inputs, strict=True):
        def reply(v):
            return 0 if v < 0 else 1 if v == desired else 2
        require(code == str(3*reply(chosen)+reply(rival)), "native classification changed")
    return dict(inputs=inputs, codes=output, chunks=len(chunks), versions=versions.split()[1:],
                transmitted=len(payload), returned=len(result.stdout))


def candidate_values(issue, target, options):
    screen = bytes.fromhex(issue["before"])
    width = issue["extent"][1]
    encoded = commitments(issue)
    for cmd in issue["commands"]:
        if cmd[0] == 7 or cmd == issue["baseline"]:
            continue
        f = encoded.get(tuple(cmd))
        yield dict(command=cmd, origin="local"), [read_position(screen, f, x+y*width) for x, y, a, b in target]
    for i, record in enumerate(options):
        if "rejected" in record:
            continue
        f = {(x, y): b for x, y, _, b in record["writes"]}
        yield (dict(command=record["command"], origin="history", extra=i),
               [f.get((x, y)) for x, y, a, b in target])


def register(issue, proposal, indexes, totals):
    require(all(issue[k] == proposal[k] for k in ("game", "stream", "step", "prefix")), "changed issue")
    questions = []
    for q in proposal["queries"]:
        required = q["target"]
        choices = []
        for origin, values in candidate_values(issue, required, q["extra"]):
            witnesses = []
            for member, v, u in zip(required, values, q["rival"], strict=True):
                triple = member[3], -1 if v is None else v, -1 if u is None else u
                witnesses.append(indexes.setdefault(triple, len(indexes)))
            choices.append(dict(**origin, members=witnesses))
            totals["members"] += len(witnesses)
            totals["candidates"] += 1
        questions.append(dict(kind=q["kind"], size=len(required), target=stamp(required), candidates=choices))
        totals["queries"] += 1
    return dict(stream=issue["stream"], step=issue["step"], proof=stamp(proposal), queries=questions)


def coverage(question, proof):
    n = question["size"]
    for candidate in question["candidates"]:
        values = Counter(proof["codes"][i] for i in candidate["members"])
        hit = sum(values[k] for k in "345")
        opposed = sum(values[k] for k in "678")
        other = sum(values[k] for k in "147")
        denied = sum(values[k] for k in "258")
        yield dict(hit=hit, opposed=opposed, unknown=n-hit-opposed, rival_hit=other,
                   rival_miss=denied, common=values["4"], unique=values["5"], both_unknown=values["0"])


def choose(issue, q, question, proof, preimages):
    require(q["kind"] == question["kind"] and stamp(q["target"]) == question["target"],
            "mixed control goals")
    candidates = question["candidates"]
    n = question["size"]
    scores = list(coverage(question, proof))
    flags = "".join(preimages[atom(n, s["hit"], s["rival_miss"])] for s in scores)
    direct, inferred = [], []
    for i, c in enumerate(candidates):
        require(c["command"] != issue["baseline"], "counterfactual equals comparator")
        if flags[i] in "15":
            if c["origin"] == "local":
                direct.append(i)
            else:
                inferred.append(i)
    active = issue["local"]["selected"] or issue["action"]
    if direct:
        index = next((j for j in direct if candidates[j]["command"] == active), direct[0])
        reason = "local"
    elif inferred:
        index = min(inferred, key=lambda j: q["extra"][candidates[j]["extra"]]["rank"])
        reason = q["extra"][candidates[index]["extra"]]["method"]
    elif q["kind"] == "fixed":
        index = next(i for i, c in enumerate(candidates) if c["command"] == active and c["origin"] == "local")
        reason = "fallback"
    else:
        index, reason = None, "unresolved"
    require([candidates[j]["command"] for j in direct] == q["local"] and
            all(c["origin"] == "local" or i in inferred for i, c in enumerate(candidates)),
            "different historical or direct coverage")
    entry = dict(kind=q["kind"], target=question["target"], selected=index, reason=reason, preimages=flags,
                 complete=direct+inferred, scores=scores)
    if index is None:
        return dict(**entry, command=None, strict="unknown")
    answer = scores[index]
    strict = "supported" if flags[index] == "5" else (
        "opposed" if answer["opposed"] or answer["rival_hit"] else "unknown")
    require((strict == "supported") == (answer["unique"] == n), "unearned distinctness")
    result = dict(**entry, command=candidates[index]["command"], strict=strict)
    if q["kind"] == "fixed":
        result["cautious"] = result["command"] if strict == "supported" else issue["local"]["selected"]
    return result


def contracts(issue, proposal, predicates, members, preimages):
    require(predicates["proof"] == stamp(proposal), "different question schedule")
    answers = []
    demand = defaultdict(list)
    old = set(map(tuple, issue["commands"])) if issue["target"] else set()
    for q, p in zip(proposal["queries"], predicates["queries"], strict=True):
        result = choose(issue, q, p, members, preimages)
        kind = q["kind"]
        answers.append(result)
        if result["command"] is None:
            continue
        demand[tuple(result["command"])].append(kind+".active")
        demand[tuple(issue["baseline"])].append(kind+".rival")
        if kind == "fixed":
            demand[tuple(issue["local"]["selected"])].append("fixed.local")
            demand[tuple(result["cautious"])].append("fixed.cautious")
    branches = [dict(command=c, roles=roles, original=c in old) for c, roles in sorted(demand.items())]
    return dict(game=issue["game"], step=issue["step"], stream=issue["stream"], prefix=issue["prefix"],
                predicates=stamp(predicates), answers=answers, branches=branches)


def count(issue, agenda, totals, groups, scope):
    totals.update(issues=1, isolated=int(issue["action"][0] == 7), old_targets=int(bool(issue["target"])),
                  branches=len(agenda["branches"]))
    for branch in agenda["branches"]:
        totals.update(roles=len(branch["roles"]))
        if branch["original"]:
            totals["reused"] += 1
        else:
            totals.update(sessions=1, extra_click=int(branch["command"][0] == 6),
                          prior_pair=int(bool(issue["target"])), prefix_floor=issue["step"])
            scope[issue["game"]] += 1
    for answer in agenda["answers"]:
        key = answer["kind"]
        c = groups[key]
        c.update(goals=1, nominated=int(answer["command"] is not None),
                 signals=len(answer["complete"]), strict=int(answer["strict"] == "supported"))
        c["reason_"+answer["reason"]] += 1
        c["claim_"+answer["strict"]] += 1
        if key == "fixed":
            c["cautious_change"] += int(answer["cautious"] != issue["local"]["selected"])
        if answer["command"]:
            c["outside_original_candidates"] += int(answer["command"] not in issue["commands"])
            c["click"] += int(answer["command"][0] == 6)
            c["no_old_target"] += int(not issue["target"])


def freeze(args):
    start = time.perf_counter_ns()
    meta = read(args.queries/"index.json")
    compiled = args.queries/"questions.jsonl.gz"
    require(digest(args.history) == PUBLIC == meta["history"] and meta["artifact"] == digest(compiled)
            and meta["source"] == compiler.sources(), "unregistered compile source")
    output = args.output
    output.mkdir(parents=True)
    totals, groups, scope = Counter(), defaultdict(Counter), Counter()
    ids = {}
    predicates = output/"predicates.jsonl.gz"
    with writer(predicates) as emit:
        for issue, proposal in zip(records(args.history), records(compiled), strict=True):
            emit(register(issue, proposal, ids, totals))
    members = native_members(list(ids), args.gap, args.gap_root)
    save(output/"members.json", members)
    all_atoms = set()
    for packet in records(predicates):
        for question in packet["queries"]:
            n = question["size"]
            all_atoms.update(atom(n, c["hit"], c["rival_miss"]) for c in coverage(question, members))
    proof = native(sorted(all_atoms), args.gap, args.gap_root)
    require(members["versions"] == proof["versions"], "changed CAP process")
    save(output/"preimages.json", proof)
    table = dict(zip(proof["queries"], proof["symbols"], strict=True))
    agenda = output/"agenda.jsonl.gz"
    with writer(agenda) as emit:
        frames = records(args.history), records(compiled), records(predicates)
        for issue, proposal, bindings in zip(*frames, strict=True):
            schedule = contracts(issue, proposal, bindings, members, table)
            count(issue, schedule, totals, groups, scope)
            emit(schedule)
    require(digest(args.history) == PUBLIC and meta["artifact"] == digest(compiled), "changed input")
    result = dict(schema=SCHEMA, rules=RULES, source=sources(), history=PUBLIC,
                  proposals=digest(args.queries/"index.json"), native=members["versions"],
                  member_atoms=len(ids), group_atoms=len(all_atoms), totals=totals, groups=groups, scope=scope,
                  files={f.name: digest(f) for f in (predicates, agenda, output/"members.json", output/"preimages.json")})
    save(output/"frozen.json", result)
    save(output/"cost.json", dict(elapsed_ns=time.perf_counter_ns()-start,
                                  rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss))
    print(totals, groups, digest(output/"frozen.json"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("history", "queries", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--gap", required=True)
    parser.add_argument("--gap-root", required=True)
    freeze(parser.parse_args())
