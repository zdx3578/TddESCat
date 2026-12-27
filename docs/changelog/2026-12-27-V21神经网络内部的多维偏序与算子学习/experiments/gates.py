"""Differentiable mixture over a chain or incomparable character quotients.

The empirical conditional probability vectors are frozen sparse parameters.
A neural softmax gate learns how much to share by differentiating next-byte loss.
The scoring implementation gathers the observed target coordinate only.
"""
import json
from hashlib import sha256
from pathlib import Path
import sys
from time import perf_counter
import numpy as np
from threadpoolctl import threadpool_limits
import internal_model as base
from refinement import packed


def parameters(contexts, outputs, span, maps, name, alphabet):
    keys = packed(contexts,span,maps,name)
    dictionary, codes, counts = np.unique(keys,return_inverse=True,return_counts=True)
    unique, repetitions = np.unique(codes*alphabet + outputs,return_counts=True)
    addresses = unique//alphabet
    diversity = np.bincount(addresses)
    singletons = np.bincount(addresses,weights=(repetitions == 1))
    most = np.zeros(len(dictionary))
    np.maximum.at(most,addresses,repetitions)
    # Each gate is conditioned solely on properties of the context distribution.
    features = np.stack([np.ones_like(counts), np.log(counts), np.log(diversity),
                         most/counts, singletons/diversity, np.full_like(counts,span)/6],axis=1)
    return dictionary, unique, repetitions/counts[addresses], features


def retrieve(table, contexts, targets, span, maps, name, alphabet):
    dictionary, keys, frequencies, features = table
    query = packed(contexts,span,maps,name)
    address = np.minimum(np.searchsorted(dictionary,query),len(dictionary)-1)
    known = dictionary[address] == query
    # Keys and scores used for selection do not depend on targets.
    activated = features[address]
    wanted = address*alphabet+targets
    location = np.minimum(np.searchsorted(keys,wanted),len(keys)-1)
    probability = np.where((keys[location] == wanted)&known,frequencies[location],0)
    return activated, known, probability


def setup(memory, examples, maps, mode, config, controls, audit=False):
    alphabet = config["alphabet"]
    names = ["raw"] if mode == "chain" else ["raw","next_"+str(controls["classes"]),"prior_"+str(controls["classes"])]
    layers, totals = [], dict(rows=0, stored_probabilities=0, table_bytes=0)
    for span in range(1,config["history"]+1):
        channels = []
        for name in (["raw"] if span==1 else names):
            table = parameters(memory[:,:-1],memory[:,-1],span,maps,name,alphabet)
            totals["rows"] += len(table[0])
            totals["stored_probabilities"] += len(table[1])
            totals["table_bytes"] += sum(block.nbytes for block in table)
            fields = retrieve(table,examples[:,:-1],examples[:,-1],span,maps,name,alphabet)
            if audit:
                altered = retrieve(table,examples[:,:-1],(examples[:,-1]+1)%alphabet,span,maps,name,alphabet)
                assert all(np.array_equal(left,right) for left,right in zip(fields[:2],altered[:2]))
            channels.append(fields)
        layers.append(tuple(np.stack(blocks,axis=1) for blocks in zip(*channels)))
    totals["mapping_bytes"] = sum(maps[name].nbytes for name in names[1:])
    return layers, totals


def forward(weights, layers, alphabet, selection=None, derivative=False):
    amount = len(layers[0][0]) if selection is None else len(selection)
    previous = np.full(amount,1/alphabet)
    records = []
    for features,known,observation in layers:
        if selection is not None:
            features,known,observation = features[selection],known[selection],observation[selection]
        logits = (features*weights[None,:features.shape[1],:]).sum(axis=-1)
        logits[~known] = -np.inf
        logits = np.column_stack((np.zeros(amount),logits))
        factors = np.exp(logits-logits.max(axis=1,keepdims=True))
        gates = factors/factors.sum(axis=1,keepdims=True)
        answers = np.column_stack((previous,observation))
        previous = (gates*answers).sum(axis=1)
        records.append((features,gates,answers,previous))
    loss = -np.log2(previous)
    if not derivative:
        return loss, [gates.mean(axis=0).tolist() for _,gates,_,_ in records]
    gradient = np.zeros_like(weights)
    upstream = -1/(amount*previous)
    for features,gates,answers,prediction in reversed(records):
        residual = upstream[:,None]*gates[:,1:]*(answers[:,1:]-prediction[:,None])
        gradient[:features.shape[1]] += np.einsum("bc,bcd->cd", residual,features)
        upstream *= gates[:,0]
    return gradient


def fit(layers, config, controls, seed):
    random = np.random.default_rng(seed)
    weights = np.zeros((layers[-1][0].shape[1],6))
    weights[:,0] = -2
    weights[:,1] = 0.5
    sample = np.arange(100)
    direction = random.normal(size=weights.shape)
    gradient = forward(weights,layers,config["alphabet"],sample,True)
    def loss(scale):
        return forward(weights+scale*direction,layers,config["alphabet"],sample)[0].mean()*np.log(2)
    error = abs((loss(1e-5)-loss(-1e-5))/2e-5 - np.sum(direction*gradient))
    assert error < 1e-7
    first,second = np.zeros_like(weights),np.zeros_like(weights)
    for update in range(1,controls["updates"]+1):
        selection = random.integers(len(layers[0][0]),size=controls["minibatch"])
        gradient = forward(weights,layers,config["alphabet"],selection,True)
        first = 0.9*first+0.1*gradient
        second = 0.999*second+0.001*gradient**2
        weights -= controls["rate"]*(first/(1-0.9**update))/(np.sqrt(second/(1-0.999**update))+1e-8)
    return weights,float(error)


def main(source):
    local = Path(__file__).parent
    config = json.loads((local/"settings.json").read_text())
    controls = json.loads((local/"gates.json").read_text())
    raw = source.read_bytes()
    assert sha256(raw).hexdigest()==config["data_sha256"]
    values = np.frombuffer(raw,np.uint8).astype(np.int64)
    history = config["history"]
    assert max(config["examples"])+history < controls["holdout"][0] < controls["holdout"][1] <= config["validation"][0]
    held = base.windows(values[slice(*controls["holdout"])],history)
    validation = base.windows(values[slice(*config["validation"])],history)
    for size in config["examples"]:
        prefix = values[:size+history]
        full = base.windows(prefix,history)
        boundary = size*4//5
        scores = {mass:base.counts_baseline(full,validation,dict(config,smooth=mass))["bits"]
                  for mass in controls["smoothing"]}
        best = min(scores,key=scores.get)
        print(json.dumps(dict(mode="counts",examples=size,smooth=best,
              **base.counts_baseline(full,held,dict(config,smooth=best)))),flush=True)
        for mode in controls["variants"]:
            for seed in config["seeds"]:
                start = perf_counter()
                maps = base.projections(prefix[:boundary+history],config,seed if mode=="randomized" else None)
                fitting,_ = setup(full[:boundary],full[boundary:],maps,mode,config,controls)
                weights,error = fit(fitting,config,controls,seed)
                del fitting
                trained = perf_counter()
                testing,capacity = setup(full,held,maps,mode,config,controls,audit=(seed==config["seeds"][0]))
                losses,gates = forward(weights,testing,config["alphabet"])
                del testing
                print(json.dumps(dict(mode=mode,examples=size,seed=seed,bits=float(losses.mean()),
                                     blocks=[float(block.mean()) for block in np.array_split(losses,10)],
                                     weights=weights.tolist(),allocation=gates,capacity=capacity,
                                     gradient_error=error,fit_seconds=trained-start,
                                     rebuild_and_score_seconds=perf_counter()-trained)),flush=True)


if __name__ == "__main__":
    with threadpool_limits(limits=1):
        main(Path(sys.argv[1]))
