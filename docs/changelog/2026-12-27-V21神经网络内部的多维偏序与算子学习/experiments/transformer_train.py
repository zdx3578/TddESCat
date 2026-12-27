"""Tiny causal Transformer. NumPy only, with manually differentiated pre-norm attention and SiLU.
The expansion's observation domain is confined to actual training blocks.
"""
from pathlib import Path
from hashlib import sha256
from time import perf_counter, process_time
import argparse
import json
import numpy as np
from threadpoolctl import threadpool_limits
import transformer_proposal

HOME = Path(__file__).parent
CONFIG = json.loads((HOME/'transformer_settings.json').read_text())


def init(seed, units, config, precision=np.float32):
    vocabulary, width = config["vocabulary"], config["width"]
    random = np.random.default_rng(seed)
    def weight(rows, cols, scale):
        return (random.standard_normal((rows, cols))*scale).astype(precision)
    return dict(token=weight(vocabulary,width,.14), position=weight(config["context"],width,.05),
                qkv=weight(width,3*width,width**-.5), mix=weight(width,width,.5*width**-.5),
                decode=weight(width,vocabulary,width**-.5),
                expand=weight(width,units,width**-.5), offset=np.zeros(units,dtype=precision),
                write=weight(units,width,.5*units**-.5))


def norm(inputs, epsilon):
    inv = (np.mean(inputs*inputs,axis=-1,keepdims=True)+epsilon)**(-.5)
    return inputs*inv,inv


def dnorm(gradient, normalized, inv):
    return (gradient-normalized*np.mean(gradient*normalized,axis=-1,keepdims=True))*inv


def softmax(scores):
    scores -= scores.max(axis=-1,keepdims=True)
    np.exp(scores,out=scores)
    scores /= scores.sum(axis=-1,keepdims=True)
    return scores


def activate(inputs):
    sigmoid = 1/(1+np.exp(-inputs))
    return inputs*sigmoid,sigmoid


def network(weights, blocks, config, stage="eval", addresses=None, capture=None):
    length, heads, width = config["context"],config["heads"],config["width"]
    words = blocks[:,:length]
    examples, channels = words.shape[0], width//heads
    count = examples*length
    epsilon = config["norm_epsilon"]
    state = (weights["token"][words]+weights["position"]).reshape(count,width)
    normalized, inv = norm(state,epsilon)
    query,key,value = (normalized@weights["qkv"]).reshape(examples,length,3,heads,channels).transpose(2,0,3,1,4)
    attn = (query@key.swapaxes(-1,-2))*channels**-.5
    attn[:,:,np.triu(np.ones((length,length),dtype=bool),k=1)] = -np.inf
    softmax(attn)
    message = (attn@value).transpose(0,2,1,3).reshape(count,width)
    residual = state + message@weights["mix"]
    hidden, hinv = norm(residual,epsilon)
    if stage=="hidden":
        return hidden
    logits = hidden@weights["expand"]+weights["offset"]
    features, sig = activate(logits)
    output_state = residual+features@weights["write"]
    if addresses is not None:
        slots=addresses.reshape(count,-1)
        assert slots.min()>=0 and slots.max()<len(weights["effects"])
        selected=weights["effects"][slots[:,0]]
        for column in slots.T[1:]:
            selected += weights["effects"][column]
        gate=np.tanh(hidden*weights["coupling"])
        output_state=output_state+selected*(1+gate)
    final, finv = norm(output_state,epsilon)
    prediction = softmax(final@weights["decode"])
    if stage=="predict":
        return prediction
    target = blocks[:,1:].reshape(-1)
    rows = np.arange(count)
    losses = -np.log(prediction[rows,target])
    if stage=="eval":
        return losses
    prediction[rows,target] -= 1
    if stage=="train":
        prediction /= count
    signal = dnorm(prediction@weights["decode"].T,final,finv)
    if capture is not None:
        assert stage=="train" and capture.shape==signal.shape
        np.multiply(signal,count,out=capture)
    if stage=="observe":
        return hidden,features,signal
    assert stage=="train"
    response = (signal@weights["write"].T)*(sig+features*(1-sig))
    hidden_grad=response@weights["expand"].T
    if addresses is not None:
        gate_change=signal*selected*(1-gate*gate)
        hidden_grad += gate_change*weights["coupling"]
        operator_grad=np.zeros_like(weights["effects"])
        shared_change=signal*(1+gate)
        for column in slots.T:
            np.add.at(operator_grad,column,shared_change)
    incoming = signal + dnorm(hidden_grad,hidden,hinv)
    mixer = (incoming@weights["mix"].T).reshape(examples,length,heads,channels).transpose(0,2,1,3)
    change = mixer@value.swapaxes(-1,-2)
    score = (change-np.sum(change*attn,axis=-1,keepdims=True))*attn*channels**-.5
    dqkv = np.stack((score@key,score.swapaxes(-1,-2)@query,attn.swapaxes(-1,-2)@mixer),
                    axis=1).transpose(0,3,1,2,4).reshape(count,3*width)
    stem = incoming+dnorm(dqkv@weights["qkv"].T,normalized,inv)
    token = np.zeros_like(weights["token"])
    np.add.at(token,words.ravel(),stem)
    gradients = dict(token=token,position=stem.reshape(examples,length,width).sum(axis=0),
                     qkv=normalized.T@dqkv,mix=message.T@incoming,decode=final.T@prediction,
                     expand=hidden.T@response,offset=response.sum(axis=0),write=features.T@signal)
    if addresses is not None:
        gradients.update(effects=operator_grad,coupling=(gate_change*hidden).sum(axis=0))
    return losses.mean(),gradients


def check(config):
    random = np.random.default_rng(9001)
    weights = init(202,config["initial_units"],config,np.float64)
    data = random.integers(config["vocabulary"],size=(4,config["context"]+1))
    cut = config["context"]//2
    perturbed = data.copy()
    perturbed[:,cut:] = (perturbed[:,cut:]+3)%config["vocabulary"]
    def prefix(inputs):
        return network(weights,inputs,config,"predict").reshape(len(data),config["context"],-1)[:,:cut]
    assert np.array_equal(prefix(data),prefix(perturbed))
    _,grad = network(weights,data,config,"train")
    errors = {}
    for name,stored in list(weights.items()):
        direction = random.normal(size=stored.shape)
        def loss(scale):
            weights[name] = stored + scale*direction
            return network(weights,data,config).mean()
        finite = (loss(1e-6)-loss(-1e-6))/2e-6
        weights[name] = stored
        errors[name] = float(abs(finite-np.sum(direction*grad[name])))
    assert max(errors.values()) < 1e-7
    return dict(causal_prefix_unchanged=True,gradient_error=errors)


def centered(matrix):
    return matrix-matrix.mean(axis=0,keepdims=True)


def singular_proposal(observation, shrinkage, count):
    # Residualize hidden coordinates and output gradients on current SiLU features.
    hidden,current,signal = (centered(item.astype(np.float64)) for item in observation)
    both = np.concatenate((hidden,signal),axis=1)
    gram = current.T@current
    ridge = np.eye(len(gram))*shrinkage*np.trace(gram)/len(gram)
    both -= current@np.linalg.solve(gram+ridge,current.T@both)
    inputs,gradients = np.split(both,2,axis=1)
    # Damped whitening accounts for differently scaled input coordinates.
    covariance = inputs.T@inputs/len(inputs)
    spectrum,axes = np.linalg.eigh(covariance)
    whitening = (axes*(spectrum+shrinkage*spectrum.mean())**(-.5))@axes.T
    left,singular,_ = np.linalg.svd(whitening@inputs.T@gradients/len(inputs),full_matrices=False)
    directions = whitening@left[:,:count]
    # Fix sign independently of the gradient before the nonlinear activation.
    pivots = np.argmax(abs(directions),axis=0)
    directions *= np.sign(directions[pivots,np.arange(count)])
    return directions, float((singular[:count]**2).sum()/(singular**2).sum())


def expand(weights, moments, training, method, random, config):
    count, width = config["new_units"],config["width"]
    choose = config["proposal_blocks"]
    ids = random.choice(len(training),size=choose+config["audit_blocks"],replace=False)
    proposal, audit = training[ids[:choose]],training[ids[choose:]]
    start = perf_counter()
    details = {}
    if method=="random":
        hidden = network(weights,proposal,config,"hidden")
        directions = np.linalg.qr(random.normal(size=(width,count)))[0]
        fraction = None
    else:
        hidden,features,signal = network(weights,proposal,config,"observe")
        if method in ("permuted","nonlinear_permuted"):
            signal = random.permutation(signal,axis=0)
        if method.startswith("nonlinear"):
            directions,offset,details = transformer_proposal.select((hidden,features,signal),config)
            fraction = None
        else:
            directions,fraction = singular_proposal((hidden,features,signal),config["shrinkage"],count)
    if not method.startswith("nonlinear"):
        directions /= np.std(hidden@directions,axis=0,keepdims=True)
        offset = -hidden.mean(axis=0)@directions
    estimate = perf_counter()-start
    previous = network(weights,audit,config,"predict")
    for group in [weights,*moments]:
        trained = group is weights
        group["expand"] = np.column_stack((group["expand"],directions if trained else np.zeros_like(directions))).astype(np.float32)
        group["offset"] = np.r_[group["offset"],offset if trained else np.zeros_like(offset)].astype(np.float32)
        group["write"] = np.vstack((group["write"],np.zeros((count,width),np.float32))).astype(np.float32)
    error = float(np.max(np.abs(network(weights,audit,config,"predict")-previous)))
    assert error<=1e-6
    # Diagnostics on additional training blocks only. No update from this score.
    _,activation,error_signal = network(weights,audit,config,"observe")
    projected = centered(activation[:,-count:])
    response = projected.T@centered(error_signal)/len(projected)
    score = float(np.linalg.norm(response))
    return dict(proposal_seconds=estimate,unchanged_error=error,learned_energy=fraction,
                independent_gradient_norm=score,**details)


def update(weights, moments, gradient, step, starts, config):
    first,second = moments
    momentum,decay = config["first_moment"],config["second_moment"]
    def scale(age):
        return config["learning_rate"]*np.sqrt(1-decay**age)/(1-momentum**age)
    global_rate = float(scale(step))
    rates = scale(step-starts).astype(np.float32)
    for name,change in gradient.items():
        first[name] *= momentum
        first[name] += (1-momentum)*change
        second[name] *= decay
        second[name] += (1-decay)*change*change
        step_rate = global_rate
        if name in ("expand","offset"):
            step_rate = rates
        elif name=="write":
            step_rate = rates[:,None]
        weights[name] -= step_rate*first[name]/(np.sqrt(second[name])+config["adam_epsilon"])


def blocks(data, config):
    length = config["context"]
    return np.lib.stride_tricks.sliding_window_view(data,length+1)[::length]


def evaluate(weights, dataset, config):
    batch = config["evaluation_batch"]
    return np.concatenate([network(weights,dataset[pos:pos+batch],config) for pos in range(0,len(dataset),batch)])/np.log(2.0)


def experiment(data, size, seed, method, config):
    start, cpu = perf_counter(),process_time()
    train = blocks(data[:size+1],config)
    valid = blocks(data[slice(*config["validation"])],config)
    test = blocks(data[slice(*config["test"])],config)
    assert len(train)*config["context"]==size
    units = config["initial_units"]
    if method=="dense":
        units += len(config["after_epochs"])*config["new_units"]
    weights = init(seed,units,config)
    moments = [{name:np.zeros_like(array) for name,array in weights.items()} for _ in range(2)]
    batch = config["blocks_per_batch"]
    shuffle = np.random.default_rng(seed+1)
    steps = 0
    starts = np.zeros(units,dtype=np.int64)
    training_seconds = discovery_seconds = 0.
    epoch_history,discovery = [],[]
    chosen = None
    for epoch in range(config["epochs"]):
        if method not in ("dense","narrow") and epoch in config["after_epochs"]:
            grow = perf_counter()
            observation = expand(weights,moments,train,method,np.random.default_rng(seed+epoch*10),config)
            starts = np.r_[starts,np.full(config["new_units"],steps,dtype=np.int64)]
            discovery_seconds += perf_counter()-grow
            discovery.append(observation)
        random_order = shuffle.permutation(len(train))
        run = perf_counter()
        train_sum = 0.
        for pos in range(0,len(train),batch):
            inputs = train[random_order[pos:pos+batch]]
            loss,grad = network(weights,inputs,config,"train")
            steps += 1
            update(weights,moments,grad,steps,starts,config)
            train_sum += float(loss)*len(inputs)
        training_seconds += perf_counter()-run
        quality = float(evaluate(weights,valid,config).mean())
        assert np.isfinite(quality)
        # Select among fully grown epochs in all groups.
        if epoch>=max(config["after_epochs"]) and (chosen is None or quality<chosen[0]):
            chosen = (quality,epoch+1,{name:array.copy() for name,array in weights.items()})
        epoch_history.append(dict(epoch=epoch+1,units=len(starts),train_bits=train_sum/len(train)/np.log(2.),
                                  validation_bits=quality,seconds=perf_counter()-start,cpu_seconds=process_time()-cpu))
    fit, cpu_fit = perf_counter()-start,process_time()-cpu
    best_score,best_epoch,model = chosen
    timed = []
    for _ in range(config["test_repeats"]):
        tick=perf_counter()
        losses = evaluate(model,test,config)
        timed.append(perf_counter()-tick)
    return dict(size=size,seed=seed,method=method,params=sum(array.size for array in model.values()),
                best_epoch=best_epoch,validation_bits=best_score,bits=float(losses.mean()),
                valid_targets=valid.size-len(valid),test_targets=len(losses),
                test_sections=[float(values.mean()) for values in np.array_split(losses,20)],
                fit_seconds=fit,cpu_fit_seconds=cpu_fit,training_seconds=training_seconds,
                growth_seconds=discovery_seconds,score_seconds=float(np.median(timed)),
                epochs=epoch_history,growth=discovery)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('corpus',type=Path)
    parser.add_argument('--shard',type=int,default=0)
    parser.add_argument('--parts',type=int,default=1)
    parser.add_argument('--check',action='store_true')
    parser.add_argument('--refined',action='store_true')
    args=parser.parse_args()
    assert 0<=args.shard<args.parts
    config=CONFIG
    assert config["width"]%config["heads"]==0 and config["new_units"]<=config["width"]
    assert max(config["train_targets"])+1 <= 262150 <= config["test"][0]
    assert config["test"][1]<=config["validation"][0]
    raw=args.corpus.read_bytes()
    assert sha256(raw).hexdigest()==config["sha256"]
    data=np.frombuffer(raw,dtype=np.uint8)
    assert data.max()<config["vocabulary"]
    if args.check:
        print(json.dumps(check(config)))
        return
    variants = config["refined_variants"] if args.refined else config["variants"]
    index=0
    for size in config["train_targets"]:
        for seed in config["seeds"]:
            for method in np.random.default_rng(seed+size).permutation(variants):
                if index%args.parts==args.shard:
                    print(json.dumps(experiment(data,size,seed,method,config)),flush=True)
                index+=1


if __name__=="__main__":
    with threadpool_limits(limits=1):
        main()
