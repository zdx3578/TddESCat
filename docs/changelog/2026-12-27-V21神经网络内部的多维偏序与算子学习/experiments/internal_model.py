"""A character language experiment. Only the left context is available at prediction time."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import argparse
import json
import time
import numpy as np
from scipy.cluster.hierarchy import cut_tree, linkage
from threadpoolctl import threadpool_limits


def windows(data, history):
    return np.lib.stride_tricks.sliding_window_view(data, history + 1)


def projections(training, config, shuffle_seed=None):
    # Two unrelated hierarchies. A character is described by its left or right neighbours.
    alphabet = config["alphabet"]
    pairs = np.bincount(training[:-1]*alphabet + training[1:],
                        minlength=alphabet**2).reshape(alphabet, alphabet)
    result = {"raw": np.arange(alphabet, dtype=np.int64)}
    random = np.random.default_rng(shuffle_seed)
    for name, matrix in [("next", pairs), ("prior", pairs.T)]:
        distribution = matrix + 0.05
        geometry = np.sqrt(distribution / distribution.sum(axis=1, keepdims=True))
        tree = linkage(geometry, method="ward")
        permutation = np.arange(alphabet)
        if shuffle_seed is not None:
            permutation = random.permutation(alphabet)
        for size in config["clusters"]:
            result[f"{name}_{size}"] = cut_tree(tree, n_clusters=size).ravel()[permutation]
    return result


def packed(contexts, span, maps, name):
    # The most recent character is always exact. Earlier characters can be quotiented.
    value = contexts[:, -1].copy()
    for offset in range(2, span + 1):
        value = (value << 7) + maps[name][contexts[:, -offset]]
    return value


def dictionary(keys, size):
    values, counts = np.unique(keys, return_counts=True)
    return np.sort(values[np.argsort(-counts, kind="stable")[:size-1]])


def index(keys, addresses):
    positions = np.searchsorted(addresses, keys)
    matches = addresses[np.minimum(positions, len(addresses)-1)] == keys
    return (positions+1)*matches


def interpolate(training, held, training_ids, held_ids, previous, config, unbounded=False):
    # Conditional distributions are a structural proposal score, absent from neural inference.
    alphabet = config["alphabet"]
    mass = config["smooth"]
    table = training_ids*alphabet + training[:, -1]
    queries = held_ids*alphabet + held[:, -1]
    if unbounded:
        unique, counts = np.unique(table, return_counts=True)
        locations = np.searchsorted(unique, queries)
        locations = np.minimum(locations, len(unique)-1)
        observed = (unique[locations] == queries)*counts[locations]
    else:
        observed = np.bincount(table, minlength=(training_ids.max()+1)*alphabet)[queries]
    total = np.bincount(training_ids)[held_ids]
    return np.where(held_ids == 0, previous, (observed+mass*previous)/(total+mass))


def discover(training_bytes, config, mode, seed):
    # Fit only on the training prefix. A chronological inner split scores candidate quotients.
    history = config["history"]
    split = 4*len(training_bytes)//5
    maps = projections(training_bytes[:split], config, seed if mode == "shuffled" else None)
    rows = windows(training_bytes, history)
    fitting = rows[:split-history]
    probing = rows[split-history:]
    probability = np.full(len(probing), 1/config["alphabet"])
    paths, scores = [], []
    for span in range(1, history+1):
        candidates = {}
        choices = ["raw"] if span <= 2 or mode == "literal" else list(maps)
        for name in choices:
            keys = packed(rows[:, :-1], span, maps, name)
            addresses = dictionary(keys[:len(fitting)], config["bank_size"])
            ids = index(keys, addresses)
            estimates = interpolate(fitting, probing, ids[:len(fitting)], ids[len(fitting):],
                                    probability, config)
            candidates[name] = (float(-np.log2(estimates).mean()), estimates)
        winner = min(choices, key=lambda name: candidates[name][0])
        scores.append({name: entry[0] for name, entry in candidates.items()})
        probability = candidates[winner][1]
        addresses = dictionary(packed(rows[:, :-1], span, maps, winner), config["bank_size"])
        paths.append((winner, addresses))
    return paths, maps, scores


def route(contexts, paths, maps, config):
    return np.stack([index(packed(contexts, span, maps, name), addresses)
                     + (span-1)*config["bank_size"]
                     for span, (name, addresses) in enumerate(paths, start=1)], axis=1)


def counts_baseline(training, testing, config):
    probability = np.full(len(testing), 1/config["alphabet"])
    maps = {"raw": np.arange(config["alphabet"])}
    events = []
    for span in range(1, config["history"]+1):
        keys = packed(training[:, :-1], span, maps, "raw")
        values = np.unique(keys)
        ids = index(keys, values)
        testing_ids = index(packed(testing[:, :-1], span, maps, "raw"), values)
        probability = interpolate(training, testing, ids, testing_ids, probability, config, True)
        events.append(len(np.unique(ids*config["alphabet"] + training[:, -1])))
    return {"bits": float(-np.log2(probability).mean()), "events": events}


def initialize(config, mode, seed):
    random = np.random.default_rng(seed)
    width, alphabet = config["width"], config["alphabet"]
    history = config["history"]
    size = config["bank_size"]*history
    def normal(shape, scale):
        return (random.standard_normal(shape)*scale).astype(np.float32)
    if mode.startswith("dense"):
        hidden = width if mode == "dense_small" else round(size*width/(history*width + alphabet + 1))
        return [normal((alphabet, width), 0.1), normal((history*width, hidden), (history*width)**-0.5),
                np.zeros(hidden, np.float32), normal((hidden, alphabet), hidden**-0.5), np.zeros(alphabet, np.float32)]
    return [normal((size, width), 0.1), normal((width, alphabet), width**-0.5), np.zeros(alphabet, np.float32)]


def network(params, inputs, targets, backward=False):
    embedding, output, bias = params[0], params[-2], params[-1]
    if len(params) == 5:
        features = embedding[inputs].reshape(len(targets), -1)
        state = np.tanh(features @ params[1] + params[2])
    else:
        state = np.tanh(embedding[inputs].sum(axis=1))
    logits = state @ output + bias
    logits -= logits.max(axis=1, keepdims=True)
    distribution = np.exp(logits)
    distribution /= distribution.sum(axis=1, keepdims=True)
    row = np.arange(len(targets))
    losses = -np.log2(distribution[row, targets].clip(1e-30))
    if not backward:
        return losses
    # Gradients are in nats. Reports are in bits.
    distribution[row, targets] -= 1
    distribution /= len(targets)
    change = (distribution @ output.T)*(1-state*state)
    extras = []
    if len(params) == 5:
        extras = [features.T @ change, change.sum(axis=0)]
        incoming = (change @ params[1].T).reshape(-1, embedding.shape[1])
    else:
        incoming = np.repeat(change, inputs.shape[1], axis=0)
    gradient = np.zeros_like(embedding)
    np.add.at(gradient, inputs.reshape(-1), incoming)
    return [gradient, *extras, state.T @ distribution, distribution.sum(axis=0)]

def evaluate(params, inputs, targets):
    block = 4096
    return np.concatenate([network(params, inputs[start:start+block], targets[start:start+block])
                           for start in range(0, len(targets), block)])


def train(config, mode, seed, subset, valid, test, discovery=discover, routing=route, step=network, export=None):
    clock = time.perf_counter
    start = clock()
    rows = windows(subset, config["history"])
    if mode.startswith("dense"):
        def encode(data):
            return data[:, :-1]
        trace = {}
    else:
        paths, maps, scores = discovery(subset, config, mode, seed)
        def encode(data):
            return routing(data[:, :-1], paths, maps, config)
        trace = {"choices":[name for name, _ in paths], "inner_bits":scores,
                 "address_count":sum(len(values) for _, values in paths),
                 "route_bytes":sum(values.nbytes for _, values in paths) +
                    sum(maps[name].nbytes for name in {item[0] for item in paths} if name != "raw")}
    inputs, validation_inputs = encode(rows), encode(valid)
    build = clock() - start
    params = initialize(config, mode, seed)
    means = [np.zeros_like(array) for array in params]
    squares = [np.zeros_like(array) for array in params]
    updates, validation, best, best_epoch = 0, [], None, 0
    random = np.random.default_rng(seed + 1)
    start = clock()
    for epoch in range(1, config["epochs"]+1):
        order = random.permutation(len(rows))
        for begin in range(0, len(rows), config["batch"]):
            selection = order[begin:begin+config["batch"]]
            gradients = step(params, inputs[selection], rows[selection, -1], True)
            updates += 1
            rate = config["learning_rate"]*np.sqrt(1-0.999**updates)/(1-0.9**updates)
            for param, first, second, gradient in zip(params, means, squares, gradients):
                first *= 0.9
                first += 0.1*gradient
                second *= 0.999
                second += 0.001*gradient**2
                param -= rate*first/(np.sqrt(second)+1e-8)
        score = float(evaluate(params, validation_inputs, valid[:, -1]).mean())
        if not validation or score < min(validation):
            best = [array.copy() for array in params]
            best_epoch = epoch
        validation.append(score)
    fit = clock() - start
    if export is not None:
        export(best, encode)
    timings = []
    for _ in range(4):
        start = clock()
        losses = evaluate(best, encode(test), test[:, -1])
        timings.append(clock() - start)
    return dict(mode=mode, examples=len(rows), seed=seed, parameters=sum(array.size for array in best),
                validation=validation, epoch=best_epoch, bits=float(losses.mean()),
                blocks=[float(block.mean()) for block in np.array_split(losses, 10)],
                build_seconds=build, training_validation_seconds=fit,
                test_seconds=float(np.median(timings[1:])), **trace)


def check_gradient(config, mode):
    params = [item.astype(np.float64) for item in initialize(config, mode, 202)]
    random = np.random.default_rng(202)
    inputs = random.integers(0, 4, size=(9, config["history"]))
    targets = random.integers(0, 12, size=9)
    gradients = network(params, inputs, targets, True)
    errors = []
    for param, grad in zip(params, gradients):
        direction = random.standard_normal(param.shape)
        def loss(scale):
            copy = [array+scale*direction if array is param else array for array in params]
            return network(copy, inputs, targets).mean()*np.log(2)
        numerical = (loss(1e-5)-loss(-1e-5))/2e-5
        errors.append(float(abs(numerical-(grad*direction).sum())))
    assert max(errors) < 1e-7
    return max(errors)


def experiment(source, configuration, limit):
    config = json.loads(configuration.read_text())
    raw = source.read_bytes()
    if sha256(raw).hexdigest() != config["data_sha256"]:
        raise ValueError("corpus mismatch")
    values = np.frombuffer(raw, np.uint8).astype(np.int64)
    history = config["history"]
    assert max(values) < config["alphabet"] == 128 and history <= 8
    assert max(config["examples"])+history <= config["validation"][0] < config["validation"][1] <= config["test"][0]
    assert config["test"][1] <= len(values)
    valid = windows(values[slice(*config["validation"])], history)
    test = windows(values[slice(*config["test"])], history)
    print(json.dumps({"gradient_error": {name:check_gradient(config, name) for name in ["dense_small","learned"]},
                      "test_examples":len(test)}), flush=True)
    for count in config["examples"]:
        if limit and count != limit:
            continue
        prefix = values[:count + history]
        start = time.perf_counter()
        baseline = counts_baseline(windows(prefix, history), test, config)
        print(json.dumps(dict(mode="counts", examples=count, seconds=time.perf_counter()-start, **baseline)), flush=True)
        modes = ["literal", "learned", "shuffled", "dense_small", "dense_equal"]
        for seed in config["seeds"]:
            for mode in np.random.default_rng(seed).permutation(modes):
                print(json.dumps(train(config, mode, seed, prefix, valid, test)), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("corpus", type=Path)
    parser.add_argument("--size", type=int)
    arguments = parser.parse_args()
    with threadpool_limits(limits=1):
        experiment(arguments.corpus, Path(__file__).with_name("settings.json"), arguments.size)
