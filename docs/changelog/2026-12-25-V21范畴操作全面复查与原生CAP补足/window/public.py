"""Translate public events, keeping dispatch strictly ahead of the outcome."""
from pathlib import Path
import sys, json, gzip
import numpy as np
for path in sorted(Path(sys.argv[1]).glob("*.jsonl.gz")):
    print("game",path.name.split(".")[0])
    pending=None
    with gzip.open(path) as stream:
        for item in map(json.loads,stream):
            kind,number,value=item["kind"],item["number"],item["value"]
            if kind in ("dispatch","reset"):
                assert pending is None
                action=[0,-1,-1] if kind=="reset" else value["action"]
                print("send",number,*action)
                pending=(number,action)
            if kind=="receipt":
                echo=value["action_input"]
                assert pending==(number,[echo["id"],echo["data"].get("x",-1),echo["data"].get("y",-1)])
                print("reply",value["levels_completed"],value["state"],len(value["frame"]),*value["available_actions"])
                for frame in value["frame"]:
                    grid=np.asarray(frame,dtype=np.uint8)
                    print(*grid.shape,grid.tobytes().hex())
                pending=None
    assert pending is None
