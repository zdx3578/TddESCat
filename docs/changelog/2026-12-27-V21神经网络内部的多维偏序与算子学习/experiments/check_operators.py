"""Check three distinct claims: sparse interactions, exact quotient attention and tied gradients."""
import numpy as np
import time
import sys
import json
import hashlib
from pathlib import Path
from threadpoolctl import threadpool_limits
import internal_model as base
import refinement


def subset_sum(coefficients):
    values = coefficients.copy()
    for axis in range(len(coefficients).bit_length()-1):
        width = 1 << axis
        view = values.reshape(-1,2*width)
        view[:,width:] += view[:,:width]
    return values


def capacity():
    axes = 20
    seen = [mask for mask in range(1 << axes) if mask.bit_count() <= 3]
    generator = np.random.default_rng(202)
    coefficients = np.zeros(1 << axes, dtype=np.int64)
    coefficients[seen] = generator.choice([-3,-2,-1,1,2,3],len(seen))
    truth = subset_sum(coefficients)
    # Learn from only the low-order contexts. No access to other target labels.
    recovered = np.zeros_like(coefficients)
    for mask in seen:
        recovered[mask] = truth[mask]
        if mask:
            submask = (mask-1) & mask
            while True:
                recovered[mask] -= recovered[submask]
                if not submask:
                    break
                submask = (submask-1) & mask
    assert np.array_equal(coefficients, recovered)
    predicted = subset_sum(recovered)
    assert np.array_equal(truth, predicted)
    # A single unseen fourth-order feature has exactly the same training labels.
    altered = coefficients.copy()
    altered[15] += 1
    counterexample = subset_sum(altered)
    assert np.array_equal(counterexample[seen],truth[seen])
    failures = np.flatnonzero(counterexample != predicted)
    assert len(failures) == 65536
    # Only for this controlled oracle. Delete present attributes while error survives.
    mask = int(failures[-1])
    for axis in range(axes):
        candidate = mask & ~(1 << axis)
        if counterexample[candidate] != predicted[candidate]:
            mask = candidate
    assert mask == 15
    recovered[mask] += counterexample[mask]-predicted[mask]
    assert np.array_equal(subset_sum(recovered),counterexample)
    return dict(axes=axes,contexts=len(truth),training=len(seen),
                exact_unseen=len(truth)-len(seen),ratio=len(truth)/len(seen),
                errors_fourth_order=len(failures),extra_deletion_tests=axes,
                added_axes=[axis for axis in range(axes) if mask & (1 << axis)],
                errors_after_update=0)


def softmax(scores):
    weights = np.exp(scores-scores.max())
    return weights/weights.sum()


def attention_check():
    random = np.random.default_rng(202)
    length, dimension = 257, 16
    queries = random.normal(size=(length,dimension))
    keys = random.normal(size=(11,dimension))
    membership = random.integers(0,len(keys),size=length)
    values = random.normal(size=(length,dimension))
    counts = np.zeros(len(keys),int)
    sums = np.zeros_like(keys)
    errors, naive = [], []
    for step, query in enumerate(queries):
        group = membership[step]
        counts[group] += 1
        sums[group] += values[step]
        visible = counts > 0
        scores = keys @ query/np.sqrt(dimension)
        literal = softmax(scores[membership[:step+1]]) @ values[:step+1]
        averages = sums[visible]/counts[visible,None]
        compressed = softmax(scores[visible]+np.log(counts[visible])) @ averages
        unweighted = softmax(scores[visible]) @ averages
        errors.append(float(np.max(np.abs(literal-compressed))))
        naive.append(float(np.max(np.abs(literal-unweighted))))
    assert max(errors)<1e-12 and max(naive)>0.01
    return dict(prefixes=length, classes=len(keys), max_error=max(errors), without_log_count=max(naive))


def grouped_gradient(params, inputs, targets):
    embedding, output, bias = params
    packed = np.zeros(len(targets),np.int64)
    for column in inputs.T:
        packed = (packed << 9) | (column & 511)
    unique, first, inverse, totals = np.unique(packed, return_index=True, return_inverse=True, return_counts=True)
    grouped = inputs[first]
    alphabet = len(bias)
    histogram = np.bincount(inverse*alphabet+targets,
                            minlength=len(first)*alphabet).reshape(-1,alphabet).astype(embedding.dtype)
    state = np.tanh(embedding[grouped].sum(axis=1))
    logits = state @ output + bias
    probability = np.exp(logits-logits.max(axis=1,keepdims=True))
    probability /= probability.sum(axis=1,keepdims=True)
    losses = -np.log2(probability[inverse,targets].clip(1e-30))
    delta = (probability*totals[:,None].astype(embedding.dtype)-histogram)/len(targets)
    incoming = (delta @ output.T)*(1-state*state)
    gradient = np.zeros_like(embedding)
    np.add.at(gradient,grouped.reshape(-1),np.repeat(incoming,inputs.shape[1],axis=0))
    return len(unique),losses,[gradient,state.T @ delta,delta.sum(axis=0)]


def benchmark(rows, config, mode):
    params = base.initialize(config,mode,202)
    if mode == "literal":
        paths,maps,_ = base.discover(rows,config,mode,202)
        encode = base.route
    else:
        paths,maps,_ = refinement.discover(rows,config,mode,202)
        encode = refinement.route
    training = base.windows(rows,config["history"])
    inputs = encode(training[:,:-1],paths,maps,config)
    # Route identity is built before timing for both variants, within each batch.
    assert inputs.shape[1]==6 and config["bank_size"]==512
    random = np.random.default_rng(202)
    order = random.permutation(len(inputs))
    result = {}
    for size in [512,4096,16384]:
        ratios, direct_times, grouped_times, differences = [],[],[],[]
        for start in range(0, min(len(order),size*32), size):
            subset = order[start:start+size]
            batch, targets = inputs[subset], training[subset,-1]
            if start==0:
                precise = [array.astype(np.float64) for array in params]
                direct = base.network(precise,batch,targets,True)
                count, losses, tied = grouped_gradient(precise,batch,targets)
                assert np.allclose(losses,base.network(precise,batch,targets),atol=1e-12,rtol=0)
                difference = max(float(np.abs(left-right).max()) for left,right in zip(direct,tied))
                assert difference < 1e-10
            for kind in random.permutation(["direct","grouped"]):
                tick = time.perf_counter()
                if kind=="direct":
                    direct = base.network(params,batch,targets,True)
                    direct_times.append(time.perf_counter()-tick)
                else:
                    count,losses,tied = grouped_gradient(params,batch,targets)
                    grouped_times.append(time.perf_counter()-tick)
            ratios.append(count/size)
            differences.append(max(float(np.abs(left-right).max()) for left,right in zip(direct,tied)))
        assert max(differences)<1e-5
        result[size] = dict(batches=len(ratios), unique_fraction=float(np.mean(ratios)),
                            first_float64_error=difference, worst_float32_error=max(differences),
                            direct_seconds=float(np.median(direct_times)),
                            grouped_seconds=float(np.median(grouped_times)))
    return result


def main(source):
    config = json.loads(Path(__file__).with_name("settings.json").read_text())
    binary = source.read_bytes()
    assert hashlib.sha256(binary).hexdigest()==config["data_sha256"]
    rows = np.frombuffer(binary,np.uint8).astype(np.int64)[:max(config["examples"])+config["history"]]
    print(json.dumps(dict(capacity=capacity(), attention=attention_check(),
                          gradient={mode:benchmark(rows,config,mode) for mode in ["literal","hierarchy"]}),
                     indent=2,sort_keys=True))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Please enable assertions")
    with threadpool_limits(limits=1):
        main(Path(sys.argv[1]))
