"""Independent public-frame audit of one count-domain and measurement revision."""
import json
import subprocess
from pathlib import Path

from tests.bench.check_unified_relations import capture
from tests.bench.measurement_audit import receipts
from tddesc_tools.run import append_assertion, julia_command, julia_environment, read_task, runtime_paths, write_json

FIXTURE = """
import numpy as np
from arcengine import ARCBaseGame, Camera, Level, Sprite

class Fixture(ARCBaseGame):
    def __init__(self, seed=0):
        self.n = 0
        self.v = 10
        self.tokens = 2
        self.rx = 6 + int(seed % 6)
        board = np.zeros((64,64),dtype=np.int8)
        self.draw(board)
        super().__init__(GAME,[Level(sprites=[Sprite(board,name="board")])],
            camera=Camera(width=64,height=64),available_actions=[2],seed=seed)

    def draw(self,board):
        board[:,:] = 0
        board[5:8,self.rx-1:self.rx+11] = 8
        board[6,self.rx:self.rx+10] = 1
        board[6,self.rx:self.rx+self.v] = 3
        for x in (20,28)[:self.tokens]:
            board[34,x:x+2] = 3
        board[45:47,36:39] = 9

    def step(self):
        if self.action.id.value:
            self.n += 1
            self.v = (2,5,4,7,2,5,4,7)[(self.n-1)%8]
            if self.n == 2:
                self.tokens = 1
            self._available_actions = [1 if self.n%2 else 2]
            self.draw(self.current_level.get_sprites_by_name("board")[0].pixels)
        self.complete_action()
"""


def strips(frame):
    """Enumerate exact two-cell pigment components directly from the frame."""
    pending = {(x,y) for y,row in enumerate(frame) for x,c in enumerate(row) if c == 3}
    matches = []
    while pending:
        start = min(pending)
        pending.remove(start)
        part, work = {start}, [start]
        while work:
            x, y = work.pop()
            for p in ((x-1,y),(x+1,y),(x,y-1),(x,y+1)):
                if p in pending:
                    pending.remove(p)
                    part.add(p)
                    work.append(p)
        points = sorted(part)
        if len(points)==2 and points[1]==(points[0][0]+1,points[0][1]):
            matches.append(points)
    return matches


def exercise_domain_coordination(root, runtime, environment, run):
    root,run = Path(root),Path(run)
    run.mkdir(parents=True,exist_ok=True)
    public = capture(root,runtime,environment,run/"episode","domain-revision",948,
                     fixture=FIXTURE,budget=7)
    return public, audit_domain_capture(root,runtime,public,run)


def audit_domain_capture(root,runtime,public,run):
    evidence = receipts(public)
    ordered = [(e,r) for e,r in evidence.values() if e["action"]["id"]]
    assert len(ordered)>=4
    source,reply = ordered[1]
    before = evidence[source["before_ref"]][1]["frame"][-1]
    after = reply["frame"][-1]
    # The border identifies the public measurement window independently of
    # recognition by Julia. A discrete token deliberately shares its pigment
    # and its exact two-cell outline with the current instrument reading.
    rims = [(x,y) for y,row in enumerate(before) for x,c in enumerate(row) if c==8]
    x0,x1 = min(x for x,_ in rims)+1,max(x for x,_ in rims)-1
    y0 = min(y for _,y in rims)+1
    meter = lambda frame: sum(c==3 for c in frame[y0][x0:x1+1])
    discrete = lambda frame: [s for s in strips(frame) if not all(y==y0 and x0<=x<=x1 for x,y in s)]
    unrelated = lambda frame: {(x,y) for y,row in enumerate(frame) for x,c in enumerate(row) if c==9}
    assert source["action"]["id"]==1 and (meter(before),meter(after))==(2,5)
    assert len(strips(before)) == len(discrete(before))+1
    assert (len(discrete(before)),len(discrete(after)))==(2,1)
    assert unrelated(before)==unrelated(after) and unrelated(before)
    repeated,second = ordered[3]
    second_before=evidence[repeated["before_ref"]][1]["frame"][-1]
    assert repeated["action"]["id"]==1 and (meter(second_before),meter(second["frame"][-1]))==(4,7)
    # The competing constant, translation and reflected integer effects are
    # enumerated from the first pair, then filtered independently by the second.
    models=[(a,5-2*a) for a in (-1,0,1)]
    earlier = sorted({4*a+b for a,b in models if 0<=4*a+b<=10})
    surviving=[(a,b) for a,b in models if 4*a+b==7]
    later=sorted({4*a+b for a,b in surviving})
    runlog=run/"domain-replay.log"
    report=run/"domain-consumers.json"
    cmd=julia_command(root,runtime,root/"tests/julia/v14_domain_replay.jl",str(public),str(report))
    with runlog.open("w") as f:
        subprocess.run(cmd,env=julia_environment(runtime,writable_depot=run/"private/julia-depot"),check=True,stdout=f,stderr=subprocess.STDOUT)
    data=json.loads(report.read_bytes())
    assert data["source"]==source["event_id"] and data["revision"]==repeated["event_id"]
    assert data["raw_count"]==len(strips(before)) and data["learning_count"]==len(discrete(before))
    assert data["prediction_count"]==data["program_count"]==len(discrete(before))
    assert data["verified_count"]==len(discrete(after)) and data["missing_meter"]=="unknown"
    assert data["untouched"]==len(unrelated(before))
    assert data["prediction_before"]==data["resource_before"]==earlier
    assert data["prediction_after"]==data["resource_after"]==later
    assert data["separation_before"]>0 and data["separation_after"]==0
    assert data["program_meter"]==2 and data["scoped_instances"]==1
    return dict(consumers=data,public_meter=[2,5,4,7],independent_models=models,
                       surviving_models=surviving,raw_matched_tokens=len(strips(before)))


def main(config,run):
    root = Path.cwd()
    task = read_task(config)
    _, result = exercise_domain_coordination(root,runtime_paths(root),task["environment_config"],run/"case")
    output = run/"public/v14-domain.json"
    write_json(output,result)
    append_assertion(run,"public_domain_revision",True,[str(output.relative_to(run)),"case/episode/public/public-run.json"])
    return 0


if __name__=="__main__":
    import sys
    raise SystemExit(main(*(Path(a) for a in sys.argv[1:])))
