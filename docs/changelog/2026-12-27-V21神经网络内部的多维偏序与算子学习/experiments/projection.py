"""A single integer measure induces all prefix and quotient tables by pushforward."""
import sys
import json
import hashlib
from pathlib import Path
from time import perf_counter
import numpy as np
from threadpoolctl import threadpool_limits
import internal_model as base
import gates


def pack(data):
    # Oldest character occupies the lowest seven context bits. Target occupies the final seven bits.
    encoded = data[:, -2].copy()
    for position in range(3, data.shape[1]+1):
        encoded = encoded*128 + data[:, -position]
    keys,counts = np.unique(encoded*128+data[:,-1],return_counts=True)
    assert counts.max() < 2**32
    return keys,counts.astype(np.uint32)


def marginal(measure, depth, mapping=None):
    keys, counts = measure
    projected = keys >> (7*depth+7)
    if mapping is not None:
        projected = (projected//128)*128 + mapping[projected%128]
    encoded = projected*128 + keys%128
    order = np.argsort(encoded,kind="stable")
    ordered = encoded[order]
    starts = np.r_[0,np.flatnonzero(ordered[1:]!=ordered[:-1])+1]
    sums = np.add.reduceat(counts[order],starts,dtype=np.uint64)
    assert sums.max() < 2**32 and sums.sum()==counts.sum()
    return ordered[starts],sums.astype(np.uint32)


def expand(measure,span):
    keys, values = measure
    unique, codes, diversity = np.unique(keys//128,return_inverse=True,return_counts=True)
    sums = np.bincount(codes,weights=values)
    top = np.zeros(len(unique))
    np.maximum.at(top,codes,values)
    singletons = np.bincount(codes,weights=(values==1))
    features = np.stack([np.ones_like(sums),np.log(sums),np.log(diversity),
                         top/sums,singletons/diversity,np.full_like(sums,span)/6],axis=1)
    return unique,codes*128+keys%128,values/sums[codes],features


def views(training, test, maps, config, controls, measure, mode):
    width = config["history"]
    layers = []
    footprint = 0
    for span in range(1,width+1):
        channels = []
        for name in names(mode,controls,span):
            projection = None if name=="raw" else maps[name].astype(np.int64)
            compressed = marginal(measure,width-span,projection)
            footprint += sum(array.nbytes for array in compressed)
            table = expand(compressed,span)
            # Check every address and every conditional probability against direct counting.
            direct = gates.parameters(training[:,:-1],training[:,-1],span,maps,name,128)
            assert all(np.array_equal(left,right) for left,right in zip(direct,table))
            channels.append(gates.retrieve(table,test[:,:-1],test[:,-1],span,maps,name,128))
        layers.append(tuple(np.stack(blocks,axis=1) for blocks in zip(*channels)))
    return layers,footprint


def names(mode, controls, span):
    if span == 1 or mode == "chain":
        return ["raw"]
    return ["raw","next_"+str(controls["classes"]),"prior_"+str(controls["classes"])]


def read_one(measure, history, context, maps, mode, controls):
    keys, counts = measure
    prefix = 0
    result, scanned = [],0
    for span in range(1,history+1):
        # At a given length all oldest-letter alternatives share one contiguous suffix range.
        oldest = int(context[-span])
        depth = history-span
        shift = (depth+1)*7
        span_names = names(mode,controls,span)
        if len(span_names)>1:
            lower = (prefix*128) << shift
            upper = ((prefix+1)*128) << shift
        else:
            lower = (prefix*128+oldest) << shift
            upper = lower+(1<<shift)
        begin,end = np.searchsorted(keys,(lower,upper))
        scanned += int(end-begin)
        included = keys[begin:end]
        letters = (included >> shift)%128
        targets = included%128
        for name in span_names:
            selected = maps[name][letters] == maps[name][oldest]
            result.append(np.bincount(targets[selected],weights=counts[begin:end][selected],minlength=128))
        prefix = prefix*128+oldest
    return np.stack(result),scanned


def online(measure, test, maps, mode, config, controls, settings, layers):
    # No future tokens and no materialized intermediate views in this measurement.
    count = settings["queries"]
    elapsed = []
    for repeat in range(settings["repeats"]):
        visited = 0
        start = perf_counter()
        for row in test[:count]:
            histograms,scanned = read_one(measure,config["history"],row[:-1],maps,mode,controls)
            visited += scanned
        elapsed.append((perf_counter()-start)/count)
    for position,row in enumerate(test[:count]):
        histograms,_ = read_one(measure,config["history"],row[:-1],maps,mode,controls)
        total = histograms.sum(axis=1)
        expected = np.concatenate([observed[position] for _,_,observed in layers])
        assert np.array_equal(histograms[:,row[-1]]/np.maximum(total,1), expected)
    return dict(microseconds_per_context=1e6*float(np.median(elapsed)),
                mean_records_scanned=visited/count, checked_contexts=count)


def main(path):
    local = Path(__file__).parent
    config = json.loads((local/"settings.json").read_text())
    controls = json.loads((local/"gates.json").read_text())
    settings = json.loads((local/"projection.json").read_text())
    raw = path.read_bytes()
    assert hashlib.sha256(raw).hexdigest()==config["data_sha256"]
    values = np.frombuffer(raw,np.uint8).astype(np.int64)
    saved = [json.loads(line) for line in (local/settings["source"]).read_text().splitlines()]
    assert len(saved)==30
    history = config["history"]
    assert history==6 and config["alphabet"]==128
    assert max(config["examples"])+history < settings["holdout"][0] < settings["holdout"][1] <= config["validation"][0]
    test = base.windows(values[slice(*settings["holdout"])],history)
    for size in config["examples"]:
        prefix = values[:size+history]
        training = base.windows(prefix,history)
        measure = pack(training)
        for mode in controls["variants"]:
            for seed in config["seeds"]:
                entry, = [entry for entry in saved if entry["mode"]==mode and entry["examples"]==size and entry.get("seed")==seed]
                maps = base.projections(prefix[:size*4//5+history],config,seed if mode=="randomized" else None)
                maps = {name: codes.astype(np.uint8) for name,codes in maps.items()}
                active = names(mode,controls,history)
                weights = np.array(entry["weights"],dtype=np.float64)
                overhead = sum(maps[name].nbytes for name in active if name!="raw")+weights.nbytes
                # The raw identity is a formula; its explicit array is only an implementation convenience.
                layers,expanded = views(training,test,maps,config,controls,measure,mode)
                loss,allocation = gates.forward(weights,layers,128)
                timing = {}
                if size==max(config["examples"]) and seed==config["seeds"][0]:
                    timing = online(measure,test,maps,mode,config,controls,settings,layers)
                del layers
                print(json.dumps(dict(examples=size,mode=mode,seed=seed,bits=float(loss.mean()),
                                     blocks=[float(chunk.mean()) for chunk in np.array_split(loss,10)],
                                     serialized_arrays=sum(block.nbytes for block in measure)+overhead,
                                     expanded_counts=expanded+overhead, overhead=overhead,
                                     **timing)),flush=True)


if __name__=="__main__":
    with threadpool_limits(limits=1):
        main(Path(sys.argv[1]))
