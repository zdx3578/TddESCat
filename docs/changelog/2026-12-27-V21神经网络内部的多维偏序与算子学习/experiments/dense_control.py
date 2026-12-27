"""Stronger size- and data-matched controls for the new small-transformer runs."""
import json
import sys
from pathlib import Path
from hashlib import sha256
import numpy as np
from threadpoolctl import threadpool_limits
import transformer_train as tr

def main(source):
    options=json.loads(Path(__file__).with_name("dense_control.json").read_text())
    raw=source.read_bytes()
    assert sha256(raw).hexdigest()==tr.CONFIG["sha256"]
    sequence=np.frombuffer(raw,np.uint8)
    for size in options["samples"]:
        for seed in tr.CONFIG["seeds"]:
            for units in options["final_widths"]:
                conf=dict(tr.CONFIG,initial_units=units-tr.CONFIG["new_units"]*len(tr.CONFIG["after_epochs"]))
                result=tr.experiment(sequence,size,seed,"dense",conf)
                print(json.dumps(dict(result,final_width=units)),flush=True)

if __name__=="__main__":
    with threadpool_limits(limits=1):
        main(Path(sys.argv[1]))
