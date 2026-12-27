"""One growth event inside a neural language model, selected by hidden gradients."""
from pathlib import Path
from hashlib import sha256
import time
import sys
import json
import numpy as np
from threadpoolctl import threadpool_limits
import internal_model as base
import refinement
from check_operators import grouped_gradient


def hidden_gradients(params, inputs, targets):
    vectors, decoder, bias = params
    blocks = []
    for start in range(0,len(inputs),4096):
        selected = slice(start,start+4096)
        hidden = np.tanh(vectors[inputs[selected]].sum(axis=1))
        logits = hidden@decoder+bias
        mass = np.exp(logits-logits.max(axis=1,keepdims=True))
        mass /= mass.sum(axis=1,keepdims=True)
        mass[np.arange(len(mass)),targets[selected]] -= 1
        blocks.append((mass@decoder.T)*(1-hidden**2))
    return np.concatenate(blocks)


def propose(gradients, keys, unresolved, names, mode, room):
    # Score each prospective binary split of the unknown parent.
    gradients = gradients[unresolved].astype(np.float64)
    amount = len(gradients)
    if amount < 2:
        return []
    centered = gradients-gradients.mean(axis=0)
    alternatives = []
    for name in names:
        values,labels,counts = np.unique(keys[name][unresolved],return_inverse=True,return_counts=True)
        reduced = np.zeros((len(values),centered.shape[1]))
        np.add.at(reduced,labels,centered)
        score = np.sum(reduced**2,axis=1)/np.maximum(counts*(1-counts/amount),1e-9)
        if mode == "frequency":
            score = counts
        order = np.argsort(-score,kind="stable")[:room]
        alternatives.extend((float(score[pos]),name,int(values[pos])) for pos in order)
    alternatives.sort(key=lambda item:-item[0])
    # Priority resolves overlaps. Keep only candidates with nonempty support.
    available = np.ones(amount,bool)
    active = {name:keys[name][unresolved] for name in names}
    selected = []
    for _,name,key in alternatives:
        mask = (active[name]==key)&available
        if mask.any():
            selected.append((name,key))
            available[mask] = False
            if len(selected)==room:
                break
    return selected


def run(data, config, settings, size, seed, mode):
    start = time.perf_counter()
    width,history = config["bank_size"],config["history"]
    prefix = data[:size+history]
    training = base.windows(prefix,history)
    valid = base.windows(data[slice(*config["validation"])],history)
    test = base.windows(data[slice(*settings["holdout"])],history)
    maps = base.projections(prefix,config,seed if mode=="permuted" else None)
    names = ["raw"] if mode in ("raw_gradient","frequency") else ["raw","next_16","prior_16"]
    paths = []
    for span in range(1,history+1):
        anchor = width if span<3 else width//2
        keys = refinement.packed(training[:,:-1],span,maps,"raw")
        paths.append((base.dictionary(keys,anchor),[]))

    def encode(rows):
        columns = []
        for span,(literal,rules) in enumerate(paths,1):
            column = base.index(refinement.packed(rows[:,:-1],span,maps,"raw"),literal)
            left = column==0
            preferred = np.full(len(rows),width)
            for name in names:
                kept = [(key,position+1+len(literal)) for position,(kind,key) in enumerate(rules) if kind==name]
                if kept:
                    addresses,slots = np.array(sorted(kept)).T
                    proposed = refinement.packed(rows[:,:-1],span,maps,name)
                    chosen = np.r_[width,slots][base.index(proposed,addresses)]
                    preferred = np.minimum(preferred,chosen)
            used = left&(preferred<width)
            column[used] = preferred[used]
            columns.append(column+(span-1)*width)
        return np.stack(columns,axis=1)

    inputs = encode(training)
    params = base.initialize(config,"literal",seed)
    means = [np.zeros_like(param) for param in params]
    squares = [np.zeros_like(param) for param in params]
    random = np.random.default_rng(seed+1)
    updates = 0
    losses = []
    selected_epoch = None
    for epoch in range(config["epochs"]):
        if epoch == settings["warmup"]:
            gradients = hidden_gradients(params,inputs,training[:,-1])
            before = params[0][inputs].sum(axis=1)
            for span in range(3,history+1):
                literal,rules = paths[span-1]
                offset = (span-1)*width
                unresolved = inputs[:,span-1]==offset
                keys = {name:refinement.packed(training[:,:-1],span,maps,name) for name in names}
                rules.extend(propose(gradients,keys,unresolved,names,mode,width-len(literal)-1))
                for bundle in [params,means,squares]:
                    begin = offset+len(literal)+1
                    bundle[0][begin:begin+len(rules)] = bundle[0][offset]
            inputs = encode(training)
            assert np.array_equal(before,params[0][inputs].sum(axis=1))
            assert np.max(np.abs(params[0][encode(valid)].sum(axis=1)-initial_valid))==0
        order = random.permutation(size)
        for position in range(0,size,settings["batch"]):
            choice = order[position:position+settings["batch"]]
            directions = grouped_gradient(params,inputs[choice],training[choice,-1])[2]
            updates += 1
            rate = config["learning_rate"]*np.sqrt(1-0.999**updates)/(1-0.9**updates)
            for param,first,second,gradient in zip(params,means,squares,directions):
                first *= 0.9
                first += 0.1*gradient
                second *= 0.999
                second += 0.001*gradient**2
                param -= rate*first/(np.sqrt(second)+1e-8)
        if epoch+1==settings["warmup"]:
            initial_valid = params[0][encode(valid)].sum(axis=1)
        loss = float(base.evaluate(params,encode(valid),valid[:,-1]).mean())
        losses.append(loss)
        if epoch>=settings["warmup"] and (selected_epoch is None or loss<losses[selected_epoch]):
            selected_epoch = epoch
            best = [p.copy() for p in params]
    evaluated = base.evaluate(best,encode(test),test[:,-1])
    selected = {name:sum(kind==name for _,entries in paths for kind,_ in entries) for name in names}
    return dict(mode=mode,examples=size,seed=seed,selected=selected,validation=losses,
                best_epoch=selected_epoch+1,parameters=sum(p.size for p in params),
                seconds=time.perf_counter()-start,bits=float(evaluated.mean()),
                blocks=[float(chunk.mean()) for chunk in np.array_split(evaluated,10)])


def main(filename):
    home = Path(__file__).parent
    config = json.loads((home/"settings.json").read_text())
    settings = json.loads((home/"growth.json").read_text())
    raw = filename.read_bytes()
    assert sha256(raw).hexdigest()==config["data_sha256"]
    data = np.frombuffer(raw,np.uint8).astype(np.int64)
    assert max(settings["sizes"])+config["history"] <= settings["holdout"][0]<settings["holdout"][1]<=270000
    for size in settings["sizes"]:
        for seed in config["seeds"]:
            for mode in np.random.default_rng(seed).permutation(settings["variants"]):
                print(json.dumps(run(data,config,settings,size,seed,mode)),flush=True)


if __name__=="__main__":
    with threadpool_limits(limits=1):
        main(Path(sys.argv[1]))
