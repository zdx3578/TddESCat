"""Precommit every direct experiment's short open-loop comparison, including no opportunity."""
import numpy as np

from scripts.v22_forks import file_digest, read, timeline
from scripts.v22_generated_routes import paired_request
from scripts.v22_operational import digest, require
from scripts.v22_route_scope import bound
from tests.bench.v22_dispatch_paths import path_at
from tests.bench.v22_dispatch_probes import branch_key, prior_probes
from tests.bench.v22_dispatch_readers import reconcile, summary
from tests.bench.v22_dispatch_sources import screen
from tests.bench.v22_purpose_followers import series


def align(source, actual):
    require(source["direct"] and source["service"] == "served" and actual["kind"] == "experiment"
            and actual["served"] and actual["direct"] and actual["changed"] and not actual["companion"]
            and actual["proposed"] == actual["selected"] == source["command"] != actual["without"]
            and actual["pair"] and actual["pair"]["direct"]
            and len(actual["pair"]["proofs"]) == len({p["sha256"] for p in actual["pair"]["proofs"]}) == 2,
            "not a paid direct experiment with both original wires")


def appointments(history, index, segment):
    path = []
    for i, row in enumerate(segment, 1):
        paid = history[index+i]
        require(paid["event"] == row["event"] and row["action"] == list(paid["action"])
                and all(row[k] == paid[k] for k in ("step", "decision", "prefix")), "different or interrupted plan")
        path.append({k: row[k] for k in ("event", "step", "action", "decision", "prefix")})
    return path


def propose(public, game, rows, history, index, source, wires):
    row = rows[source["step"]-1]
    actual = row["request"]
    align(source, actual)
    name, tail = path_at(source, rows)
    command = row["command"]
    path = public/"decisions"/(command+".json")
    require(file_digest(path) == source["issue"] == row["decision"] and source["event"] == row["event"]
            and history[index]["prefix"] == source["prefix"], "wrong original command")
    decision = read(path)
    issue = decision["generated_route"]
    tables = {tuple(t["command"]): {e["id"]: e for e in t["effects"]} for t in issue["predictions"]}
    event = dict(command_ref=command, dispatch=dict(decision_sha256=row["decision"]))
    initial = np.asarray(history[index-1]["response"]["frame"][-1])
    plan = paired_request(event, issue, initial, tables, source["step"], row["prefix"])
    scope = bound(decision, plan, initial)
    require(plan["id"] == actual["pair_id"] and digest(scope) == actual["contract"]
            and plan["selected"] == source["command"] and plan["without"] == actual["without"]
            and plan["alternative"] == plan["without"] and plan["generated_arm"] == "selected"
            and issue["offer"]["effect"] == source["effect"], "changed comparison or protection")
    arms = {}
    for label, proof in zip(("selected", "alternative"), actual["pair"]["proofs"], strict=True):
        key = branch_key(game, row["prefix"], plan[label])
        require(key in wires and proof == wires[key][2], "missing, duplicated, or changed prior payment")
        arms[label] = dict(key=key, action=plan[label], proof=proof, seal=wires[key][1])
    return dict(game=game, step=row["step"], index=index, question=source, scope=scope, plan=plan,
                category=name, continuation=appointments(history, index, tail), arms=arms,
                remaining=decision["task_arbitration"]["remaining_actions"], reads=issue["reads"])


def attest(folder, digest_sha):
    path = folder/"summary.json"
    require(file_digest(path) == digest_sha, "different archived report")
    return read(path)


def freeze(root, build, official_review, expected, readers, original, earlier):
    source, _, _ = screen(root, build, preview=True)
    dispatch = attest(official_review, expected)
    registered = attest(readers, original)
    require(source == registered["source"] == dispatch["source"] and not source["formal"]
            and set(source["games"]) == dispatch["games"].keys() == registered["games"].keys()
            and not dispatch["new_control_grant"] and not dispatch["changed_public_score"],
            "not the same precommitted diagnostic population")
    wires, prior = prior_probes(earlier)
    require(any(s["commit"] == dispatch["comparison"]["seal"] and s["summary"] == dispatch["comparison"]["summary"]
                for s in prior), "different prefixes for original payments")
    jobs, streams = [], {}
    for game in source["games"]:
        table, links = dispatch["games"][game], registered["games"][game]
        route = official_review/(game+".json")
        verified = readers/(game+".json")
        require(file_digest(route) == table["rows"] and file_digest(verified) == links["report"], "changed member")
        rows = read(route)["rows"]
        public = root/"captures"/game/game/"public"
        stream = streams[game] = timeline(public, game)
        index = {r["event"]: i for i, r in enumerate(stream)}
        saved = read(verified)
        current = series(public, rows, stream)
        reconcile(rows, current["experiments"])
        require(all(v == saved[k] for k, v in current.items()) and summary(current) == links["summary"]
                and saved["game"] == game and saved["commitment"] == table["commitment"]
                and saved["prefix"] == table["prefix"], "different original opportunity")
        jobs.extend(propose(public, game, rows, stream, index[entry["event"]], entry, wires)
                    for entry in current["experiments"] if entry["direct"])
    require(len(jobs) == len({(j["game"], j["step"]) for j in jobs})
            == registered["totals"]["counts"]["direct"], "missing direct trial")
    return dict(schema=1, rule="first_paid_same_members_else_same_command_else_none",
                original_credit=False, controls=False, build=build, population=source,
                dispatch=expected, readers=original, earlier=prior, jobs=jobs), streams, wires
