"""Storage-matched follow-up. All variants share the per-span serialized byte limit."""
import sys
import hashlib
import json
from pathlib import Path
from time import perf_counter
from threadpoolctl import threadpool_limits
import numpy as np
import gates
import internal_model as base


def bytes_of(table):
    return sum(array.nbytes for array in table)


def shrink(tables, counts, allowance):
    # Each record has a 64-bit location, six real-valued features and a variable number
    # of (outcome index, probability) pairs. Equal frequency favours the raw channel.
    costs = []
    for table in tables:
        dictionary, keys, _, _ = table
        outcomes = np.bincount(keys//128, minlength=len(dictionary))
        costs.append(56 + 16*outcomes)
    ordering = np.argsort(-np.concatenate(counts),kind="stable")
    keep = np.zeros(len(ordering),bool)
    cumulative = np.cumsum(np.concatenate(costs)[ordering])
    keep[ordering[cumulative<=allowance]] = True
    output = []
    start = 0
    for dictionary, keys, probabilities, features in tables:
        chosen = keep[start:start+len(dictionary)]
        start += len(dictionary)
        active = chosen[keys//128]
        new_index = np.cumsum(chosen)-1
        translated = new_index[keys[active]//128]*128 + keys[active]%128
        output.append((dictionary[chosen],translated,probabilities[active],features[chosen]))
    assert sum(bytes_of(table) for table in output) <= allowance
    return output


def assemble(memory, examples, maps, mode, config, controls):
    names = ["raw"] if mode=="chain" else ["raw","next_"+str(controls["classes"]),"prior_"+str(controls["classes"])]
    layers = []
    side_bytes = sum(maps[name].nbytes for name in names[1:]) + 48*len(names)
    total = side_bytes
    maximum = 48
    for span in range(1,config["history"]+1):
        views = ["raw"] if span==1 else names
        tables = [gates.parameters(memory[:,:-1],memory[:,-1],span,maps,name,128) for name in views]
        raw_bytes = bytes_of(tables[0])
        maximum += raw_bytes
        if len(views)>1:
            counts = [np.rint(np.exp(table[-1][:,1])).astype(np.int64) for table in tables]
            allowance = raw_bytes - (side_bytes-48 if span==2 else 0)
            tables = shrink(tables,counts,allowance)
        channels = []
        for name,table in zip(views,tables):
            total += bytes_of(table)
            if len(table[0]):
                channels.append(gates.retrieve(table,examples[:,:-1],examples[:,-1],span,maps,name,128))
            else:
                channels.append((np.zeros((len(examples),6)),np.zeros(len(examples),bool),np.zeros(len(examples))))
        layers.append(tuple(np.stack(blocks,axis=1) for blocks in zip(*channels)))
    assert total <= maximum
    return layers,total,maximum


def main(path):
    local = Path(__file__).parent
    config = json.loads((local/"settings.json").read_text())
    controls = json.loads((local/"matched.json").read_text())
    raw = path.read_bytes()
    assert hashlib.sha256(raw).hexdigest()==config["data_sha256"]
    data = np.frombuffer(raw,np.uint8).astype(np.int64)
    history = config["history"]
    assert config["alphabet"] == 128 and history==6
    assert max(config["examples"])+history < controls["holdout"][0] < controls["holdout"][1] <= config["validation"][0]
    held = base.windows(data[slice(*controls["holdout"])],history)
    for size in config["examples"]:
        prefix = data[:size+history]
        full = base.windows(prefix,history)
        boundary = size*4//5
        for mode in controls["variants"]:
            for seed in config["seeds"]:
                start = perf_counter()
                maps = base.projections(prefix[:boundary+history],config,seed if mode=="randomized" else None)
                fitting,_,_ = assemble(full[:boundary],full[boundary:],maps,mode,config,controls)
                weights,error = gates.fit(fitting,config,controls,seed)
                del fitting
                testing,capacity,maximum = assemble(full,held,maps,mode,config,controls)
                losses,gates_used = gates.forward(weights,testing,config["alphabet"])
                del testing
                print(json.dumps(dict(mode=mode,examples=size,seed=seed,bits=float(losses.mean()),
                                     blocks=[float(block.mean()) for block in np.array_split(losses,10)],
                                     weights=weights.tolist(),allocation=gates_used,
                                     stored_bytes=capacity,allowed_bytes=maximum,
                                     gradient_error=error,seconds=perf_counter()-start)),flush=True)


if __name__=="__main__":
    with threadpool_limits(limits=1):
        main(Path(sys.argv[1]))
