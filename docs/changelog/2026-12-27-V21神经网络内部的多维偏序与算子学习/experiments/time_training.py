"""Matched full training, original data, architecture and seed per pair."""
from pathlib import Path
import sys
import json
import time
from hashlib import sha256
import numpy as np
from threadpoolctl import threadpool_limits
import internal_model as base
from check_operators import grouped_gradient


def step(params, inputs, targets, backward):
    assert backward
    return grouped_gradient(params, inputs, targets)[2]


def main(path):
    config = json.loads(Path(__file__).with_name("settings.json").read_text())
    paired = json.loads(Path(__file__).with_name("timing.json").read_text())
    raw = path.read_bytes()
    assert sha256(raw).hexdigest() == config["data_sha256"]
    values = np.frombuffer(raw,np.uint8).astype(np.int64)
    history = config["history"]
    assert config["bank_size"]==512 and history==6
    valid = base.windows(values[slice(*config["validation"])],history)
    test = base.windows(values[slice(*config["test"])],history)
    subset = values[:max(config["examples"])+history]
    for batch in paired["batches"]:
        config["batch"] = batch
        for seed in config["seeds"]:
            for engine in np.random.default_rng(seed+batch).permutation(["direct", "grouped"]):
                start = time.perf_counter()
                result = base.train(config,"literal",seed,subset,valid,test,
                                    step=step if engine=="grouped" else base.network)
                result.update(batch=batch,engine=engine,all_seconds=time.perf_counter()-start)
                print(json.dumps(result),flush=True)


if __name__ == "__main__":
    with threadpool_limits(limits=1):
        main(Path(sys.argv[1]))
