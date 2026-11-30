"""Audit program-interface repair from held-out HTTP command receipts and public predictions."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from tddesc_tools.isolation import environment_server
from tddesc_tools import public_run
from tddesc_tools.public_run import supervise
from tddesc_tools.run import append_assertion, read_task, runtime_paths, write_json
from tests.bench.check_composition import collect_training
from tests.bench.check_online import online_config
from tests.bench.measurement_audit import receipts

FIXTURE = """
import numpy as np
from arcengine import ARCBaseGame, Camera, Level, Sprite

class Fixture(ARCBaseGame):
    def __init__(self, seed=0):
        self.x = 9 + (seed + ORIGIN) % 3
        self.y = 8 + (seed + ORIGIN) % 5
        self.open = VARIANT != 'switch'
        self.first = True
        self.stalled = False
        self.verified_moves = 0
        self.ticks = 0
        frame = np.zeros((64, 64), dtype=np.int8)
        frame[self.y:self.y+3,self.x:self.x+3] = 3
        frame[31:34,41:44] = 7 if self.open else 6
        super().__init__(GAME, [Level(sprites=[Sprite(frame,name="board")])],
            camera=Camera(width=64,height=64),available_actions=[1,2,3],seed=seed)

    def step(self):
        action = self.action.id.value
        self.ticks += 1
        # Leave the successful local receipt intact before advancing the
        # public game on the next command. The referee only sees raw replies.
        if VARIANT == 'held' and self.verified_moves >= 2:
            self.next_level()
            self.complete_action()
            return
        if VARIANT == 'held' and self.ticks > 27:
            self.lose()
            self.complete_action()
            return
        board = self.current_level.get_sprites_by_name("board")[0].pixels
        board[self.y:self.y+3,self.x:self.x+3] = 0
        if action == 1:
            self.x = min(56,self.x+2)
            if VARIANT == 'held' and self.first:
                self.open = False
                self.first = False
        if action == 2:
            if self.open:
                self.y = min(54,self.y+2)
                self.verified_moves += int(self.stalled)
            else:
                self.stalled = True
        if action == 3 and (VARIANT != 'held' or self.stalled):
            self.open = True
        board[self.y:self.y+3,self.x:self.x+3] = 3
        board[31:34,41:44] = 7 if self.open else 6
        self.complete_action()
"""


def load(path):
    return json.loads(path.read_bytes())


def color_support(frame, color):
    return {(x, y) for y, row in enumerate(frame) for x, v in enumerate(row) if v == color}


def assert_consumed_claims(public, event, predictions):
    before = event["before_ref"]
    claim = load(public / "predictions" / (event["command_ref"] + ".json"))
    assert claim["created_before_command"] == {"command_id":event["command_ref"],"sequence":event["sequence"]}
    assert before in claim["event_reads"]
    for q in predictions:
        assert q["query"] in claim["query_scope"]
        assert claim["predicted_values"][q["query"]] == q["expected"]


def audit_program(public):
    trace = receipts(public)
    assert len(trace) <= 29, "Interface repair exceeded the held-out episode horizon"
    for ref, (event, reply) in trace.items():
        if not event["action"]["id"]:
            continue
        decision = load(public / "decisions" / (event["command_ref"] + ".json"))
        feedback = load(public / "checks" / (event["command_ref"] + ".json")).get("program") or {}
        revision = feedback.get("interface_revision")
        if not revision or event["action"]["id"] != 2:
            continue
        before = trace[event["before_ref"]][1]["frame"][-1]
        assert feedback["feedback"] == "effect_refuted" and revision["event"] == ref
        assert all(c["query"] in revision["rejected_queries"] for c in feedback["query_judgments"] if c["result"] == "refuted")
        assert_consumed_claims(public, event, feedback["query_judgments"])
        assert color_support(before,3) == color_support(reply["frame"][-1],3)
        assert color_support(before,6) and not color_support(before,7)
        prior = [(e,b) for e,b in trace.values() if 0 < e["sequence"] < event["sequence"]]
        local = []
        for e,b in prior:
            if e["action"]["id"] != 1:
                continue
            receipt = load(public / "checks" / (e["command_ref"] + ".json")).get("program") or {}
            if receipt.get("definition") != feedback["definition"] or receipt.get("feedback") != "advance":
                continue
            if receipt["index"] + 1 != feedback["index"]:
                continue
            previous = trace[e["before_ref"]][1]["frame"][-1]
            if {(x+2,y) for x,y in color_support(previous,3)} == color_support(b["frame"][-1],3):
                assert_consumed_claims(public, e, receipt["query_judgments"])
                local.append((e,b))
        assert local
        for repair, fixed in trace.values():
            if repair["sequence"] <= event["sequence"]:
                continue
            selected = load(public / "decisions" / (repair["command_ref"] + ".json"))
            note = selected.get("policy") or {}
            if note.get("operation") != "repair_program_interface" or note["scope"] != revision["scope"]:
                continue
            prior_frame = trace[repair["before_ref"]][1]["frame"][-1]
            assert ref in note["event_reads"]
            assert selected["task_arbitration"]["choice"]["action"] == repair["action"]
            assert any(p["source"] == "public_goal" and p["action"] == repair["action"]
                       for p in selected["task_arbitration"]["candidates"])
            assert color_support(prior_frame,6) and color_support(fixed["frame"][-1],7)
            for success, after in trace.values():
                if success["sequence"] <= repair["sequence"]:
                    continue
                record = load(public / "checks" / (success["command_ref"] + ".json")).get("program") or {}
                if (record.get("repaired_interface") or {}).get("scope") != revision["scope"]:
                    continue
                assert record["definition"] == feedback["definition"]
                parent = trace[success["before_ref"]][1]["frame"][-1]
                assert success["action"] == event["action"] and color_support(parent,7)
                assert {(x,y+2) for x,y in color_support(parent,3)} == color_support(after["frame"][-1],3)
                assert all(c["result"] == "supported" for c in record["query_judgments"])
                assert_consumed_claims(public, success, record["query_judgments"])
                return dict(local=local[-1][0]["event_id"],conflict=ref,repair=repair["event_id"],
                            established=success["event_id"],scope=revision["scope"],definition=feedback["definition"],
                            before_versions=decision.get("mechanism_version"),reopened=revision,
                            action=repair["action"],witness=record["query_judgments"])
    raise AssertionError("No independently observed failed interface, chosen repair and successful reuse")


def exercise_program_control(root,runtime,environment,run):
    run.mkdir(parents=True,exist_ok=True)
    games = run/"private/games"
    training = []
    interventions = {}
    for i in range(15):
        game = f"vp{i:02d}-{i+734:08x}"
        variant = "train" if i < 11 else "switch" if i < 14 else "held"
        folder = games/game
        folder.mkdir(parents=True)
        write_json(folder/"metadata.json",dict(game_id=game,class_name="Fixture"))
        (folder/"fixture.py").write_text(f"GAME = {game!r}\nVARIANT = {variant!r}\nORIGIN = {i}\n{FIXTURE}")
        scene = SimpleNamespace(public_id=game)
        if variant == "held":
            held = scene
        else:
            actions = [1,2,1,2] if variant == "train" else [3]
            interventions[game] = actions
            training.append((scene,len(actions)+1))
    public = run/"public"
    public.mkdir()
    with environment_server(root,runtime,environment,games,run/"private/server",run/"environment.log",
                            startup_timeout=120) as (url,_):
        prior = public/"prior"
        collect_training(root,runtime,url,prior,training,interventions=interventions)
        config = public/"agent.toml"
        # The held-out game has a 27-command horizon. The asynchronous
        # solver returns with its remaining finite-budget work recorded.
        online_config(config,root,url,held,prior=prior,adapt=True,sequences=True,planning=True,
                      budget=28,batch=28,background_search=True,connect_timeout=15,request_timeout=60)
        config.write_text(config.read_text()+"relation_goals = true\n")
        # Exercise the standard supervised entry, isolation and workers. Lower
        # Julia optimization reduces first-run compilation for this short case.
        original = public_run.julia_command
        def short_run(*args):
            command = original(*args)
            command[1:1] = ["--compiled-modules=existing", "-O0"]
            return command
        with patch.object(public_run,"julia_command",short_run):
            assert supervise(root,config,public) == 0,(public/"solver.log").read_text()
    result = audit_program(public)
    backlog = load(public/"learning/deferred-tail.json")
    trace = receipts(public)
    assert backlog["event"] == next(reversed(trace)) and backlog["sequence_sources"] == list(trace)
    assert backlog["status"] == "deferred" and (public/"learning/sequence-corpus.json").is_file()
    result["deferred_learning"] = {"cutoff":backlog["event"],"pending_events":backlog["pending_events"],
                                   "jobs":backlog["jobs"],"unsubmitted_cohorts":backlog["unsubmitted_cohorts"]}
    write_json(public/"v14-program-interface.json",result)
    return public,result


def main(config,run):
    root = Path.cwd()
    (run/"grade").mkdir(parents=True,exist_ok=True)
    public,_ = exercise_program_control(root,runtime_paths(root),read_task(config)["environment_config"],run/"program")
    append_assertion(run,"public_program_interface_repair",True,
                     [(public/"v14-program-interface.json").relative_to(run).as_posix()])
    return 0


if __name__ == "__main__":
    raise SystemExit(main(*(Path(a).resolve() for a in sys.argv[1:])))
