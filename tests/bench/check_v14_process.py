"""Reconstruct V14 decisions from the isolated public HTTP exchange."""
import json
import sys
from pathlib import Path

from tddesc_tools.run import append_assertion, julia_command, julia_environment, read_task, runtime_paths, write_json
import subprocess
from tests.bench.check_unified_relations import capture, observed_steps

FIXTURE = """
import numpy as np
from arcengine import ARCBaseGame, Camera, Level, Sprite

class Fixture(ARCBaseGame):
    def __init__(self, seed=0):
        rng = np.random.default_rng(seed + 71)
        self.x = int(rng.integers(6, 20))
        self.y = int(rng.integers(7, 26))
        self.color = int(rng.integers(2, 9))
        self.width = 3
        self.interventions = 0
        frame = np.zeros((64, 64), dtype=np.int8)
        frame[self.y:self.y+3, self.x:self.x+self.width] = self.color
        super().__init__(GAME, [Level(sprites=[Sprite(frame, name="board")])],
            camera=Camera(width=64,height=64), available_actions=[1], seed=seed)

    def step(self):
        if self.action.id.value:
            self.interventions += 1
        if self.interventions == 2:
            self._available_actions = [1, 2]
        if self.action.id.value == 1:
            board = self.current_level.get_sprites_by_name("board")[0].pixels
            self.width = min(self.width+2, 25)
            board[self.y:self.y+3, self.x:self.x+self.width] = self.color
        self.complete_action()
"""


def load(path):
    return json.loads(path.read_bytes())


def color_box(frame, color):
    points = [(x, y) for y, row in enumerate(frame) for x, v in enumerate(row) if v == color]
    if not points:
        return None
    xs, ys = zip(*points)
    box = [min(xs), min(ys), max(xs), max(ys)]
    assert len(points) == (box[2]-box[0]+1)*(box[3]-box[1]+1)
    return box


def endpoint_counterfactual(rule, box):
    edge = rule["edge"] - 1
    if any(value != box[i] for i,value in enumerate(rule["fixed"]) if i != edge):
        return None
    if "delta" in rule:
        value = box[edge] + rule["delta"]
    else:
        expression = rule.get("expression", {})
        if "coefficient" not in expression:
            return None
        value = expression["coefficient"] * box[edge] + expression["offset"]
    result = tuple(value if i == edge else x for i,x in enumerate(box))
    return result if min(result)>=0 and max(result)<64 and result[0]<=result[2] and result[1]<=result[3] else None


def audit_discrimination(public):
    rows = list(observed_steps(public))
    for i, (event, parent, reply, task, feedback) in enumerate(rows[:-1]):
        if not task or not task.get("transitions"):
            continue
        command = event["command_ref"] + ".json"
        prediction = load(public / "predictions" / command)
        decision = load(public / "decisions" / command)
        checks = {c["key"]: c for c in feedback["feedback"]["transition_checks"]}
        claims = []
        for test in task["transitions"]:
            claim = prediction["predicted_values"].get("endpoint-" + test["key"])
            if not claim or "box" not in claim or "frame_index" in claim:
                continue
            assert color_box(parent["frame"][-1], claim["color"]) == claim["source"]
            measured = color_box(reply["frame"][-1], claim["color"])
            verdict = "established" if measured == claim["box"] else "refuted"
            assert checks[test["key"]]["status"] == verdict
            claims.append((test["key"], verdict, claim["box"]))
        if {v for _, v, _ in claims} != {"established", "refuted"}:
            continue
        sources = {c["key"]: c for _, _, _, _, prior in rows[:i]
                   for c in prior["transition_observations"]}
        if not {key for key, _, _ in claims} <= sources.keys():
            continue
        assert decision["task_arbitration"]["choice"]["action"] == event["action"]
        following = rows[i+1][0]
        assert following["before_ref"] == event["event_id"]
        next_decision = load(public / "decisions" / (following["command_ref"] + ".json"))
        if following["action"] == event["action"]:
            continue
        actual = next_decision["task_arbitration"]
        offers = actual["candidates"]
        assert any(p["action"] == following["action"] for p in offers)
        if actual["round"] <= decision["task_arbitration"]["round"]:
            continue
        # Freeze the successor observation, all other offers and the new
        # service round. Evaluate the old rules independently on this input.
        # A strictly larger worst-case elimination forces the earlier action
        # even if every secondary score ties against it.
        stale = []
        for key,_,_ in claims:
            rule = sources[key]["rule"]
            current_box = color_box(reply["frame"][-1], rule["color"])
            if current_box is not None:
                value = endpoint_counterfactual(rule,current_box)
                if value is not None:
                    stale.append(value)
        separating = len(stale) - max((stale.count(x) for x in set(stale)),default=0)
        strongest = max(p["separation"] for p in offers if p["question"] in actual["ready"])
        if event["action"]["id"] not in reply["available_actions"] or separating <= strongest:
            continue
        return dict(source=[p[0]["event_id"] for p in rows[:i]], experiment=event["event_id"],
                    predictions=claims, successor=following["event_id"], action=event["action"],
                    next_action=following["action"], competition=decision["task_arbitration"],
                    following=next_decision["task_arbitration"],counterfactual_boxes=stale,
                    unrevised_separation=separating,actual_best_separation=strongest)
    raise AssertionError("No frozen competing predictions followed by independent revision and a changed dispatch")


def audit_coverage(public):
    checked, hypotheses = [], set()
    for event, before, after, task, _ in observed_steps(public):
        command = event["command_ref"] + ".json"
        decision = load(public/"decisions"/command)
        check = load(public/"checks"/command)
        ledger = check["coverage"]
        assert ledger["intervention"] == event["event_id"] and ledger["before"] == event["before_ref"]
        assert ledger["action"] == event["action"] and ledger["domain"]["available"] == sorted(before["available_actions"])
        assert ledger["domain"]["parameter_count"] == sum(4096 if a == 6 else 1 for a in before["available_actions"])
        assert ledger["ordered_frames"] == [
            {"ordinal": n, "blob": event["response_blob"], "shape": [len(frame),len(frame[0])]}
            for n,frame in enumerate(after["frame"])]
        assert ledger["decision_source"] == decision["task_arbitration"]["choice"]["source"]
        assert ledger["served_questions"] == decision["task_arbitration"]["served"]
        assert (decision.get("state_definition") is None) == (ledger["learned_history"] is None)
        assert ledger["learned_history"] is None or all(ledger["learned_history"][k] == value
            for k,value in decision["state_definition"].items())
        contracts = (task or {}).get("transitions", [])
        rows = {(x["definition"], x["version"]): x for x in ledger["transition_queries"]}
        assert len(rows) == len(contracts)
        actual = ((check.get("public_relation_feedback") or {}).get("feedback") or {}).get("transition_checks", [])
        by_key = {(x["key"],x["version"]):x for x in actual}
        for claim in contracts:
            key = claim["key"],claim["version"]
            row, result = rows[key], by_key.get(key)
            assert row["expected"] == claim["expected"] and row["reads"] == claim["reads"]
            assert row["verdict"] == (result.get("query_status",result["status"]) if result else "unknown")
            assert event["event_id"] not in row["reads"]
            hypotheses.add(key)
        checked.append(event["event_id"])
    assert checked and len(hypotheses) >= 2
    return {"events": checked, "transition_definitions": len(hypotheses)}


def main(config, run):
    root = Path.cwd()
    task = read_task(config)
    if task["kind"] == "v14_program_process":
        from tests.bench.v14_program_audit import exercise_program_control
        public, result = exercise_program_control(root, runtime_paths(root), task["environment_config"], run/"case")
        output = run/"public/v14-program.json"
        write_json(output, result)
        append_assertion(run, "public_program_revision", True, [str(output.relative_to(run))])
        return 0
    public = capture(root, runtime_paths(root), task["environment_config"], run/"case",
                     "causal-boundary", 944, fixture=FIXTURE, budget=11)
    witness = audit_discrimination(public)
    witness["coverage"] = audit_coverage(public)
    save = run/"public/v14-discrimination.json"
    write_json(save, witness)
    append_assertion(run, "public_effect_discrimination", True,
                     [save.relative_to(run).as_posix(), "case/public/public-run.json"])
    runtime = runtime_paths(root)
    recovery = run/"public/v14-recovery.json"
    log = run/"grade/v14-recovery.log"
    cmd = julia_command(root, runtime, root/"tests/julia/v14_recovery.jl", str(public),
                        str(run/"private/recovery"), str(recovery))
    cmd.insert(1, "--compiled-modules=existing")
    with log.open("wb") as stream:
        result = subprocess.run(cmd, env=julia_environment(runtime, writable_depot=run/"private/julia-depot"), stdout=stream, stderr=subprocess.STDOUT)
    append_assertion(run, "restored_scientific_state", result.returncode == 0,
                     ["grade/v14-recovery.log", *(["public/v14-recovery.json"] if recovery.exists() else [])])
    return int(result.returncode != 0)


if __name__ == "__main__":
    raise SystemExit(main(*(Path(arg).resolve() for arg in sys.argv[1:])))
