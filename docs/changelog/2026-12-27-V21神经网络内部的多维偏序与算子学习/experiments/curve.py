"""Last independent interval. Fixed 90%, 95%, 98%, full prefixes and paired initializations."""
from pathlib import Path
from hashlib import sha256
import json
import time
import sys
import numpy as np
from threadpoolctl import threadpool_limits
import internal_model as base
import gates
import projection


def main(source):
    home = Path(__file__).parent
    settings = json.loads((home/"curve.json").read_text())
    config = json.loads((home/"settings.json").read_text())
    raw = source.read_bytes()
    assert sha256(raw).hexdigest()==config["data_sha256"]
    history = config["history"]
    assert max(settings["sizes"])+history < settings["holdout"][0] < settings["holdout"][1] <= 400000
    data = np.frombuffer(raw,np.uint8).astype(np.int64)
    held = base.windows(data[slice(*settings["holdout"])],history)
    for size in settings["sizes"]:
        prefix = data[:size+history]
        full = base.windows(prefix,history)
        split = size*4//5
        measure = projection.pack(full)
        for mode in settings["variants"]:
            for seed in config["seeds"]:
                start = time.perf_counter()
                maps = base.projections(prefix[:split+history],config,seed if mode=="randomized" else None)
                fitting,_ = gates.setup(full[:split],full[split:],maps,mode,config,settings)
                weights,error = gates.fit(fitting,config,settings,seed)
                del fitting
                trained = time.perf_counter()
                maps = {label:codes.astype(np.uint8) for label,codes in maps.items()}
                branches = projection.names(mode,settings,history)
                overhead = weights.nbytes+sum(maps[name].nbytes for name in branches if name!="raw")
                testing,expanded = projection.views(full,held,maps,config,settings,measure,mode)
                losses,_ = gates.forward(weights,testing,128)
                del testing
                print(json.dumps(dict(mode=mode,examples=size,seed=seed,bits=float(losses.mean()),
                                     blocks=[float(block.mean()) for block in np.array_split(losses,20)],
                                     weights=weights.tolist(),bytes=overhead+sum(item.nbytes for item in measure),
                                     gradient_error=error,fit_seconds=trained-start,
                                     project_verify_test_seconds=time.perf_counter()-trained)),flush=True)


if __name__ == "__main__":
    with threadpool_limits(limits=1):
        main(Path(sys.argv[1]))
