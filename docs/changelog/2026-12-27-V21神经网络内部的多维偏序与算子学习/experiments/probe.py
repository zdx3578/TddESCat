"""Causal attention probe with one tied key per address, plus a tuned count baseline."""
from pathlib import Path
import sys
import numpy as np
import json
from time import perf_counter
from hashlib import sha256
from threadpoolctl import threadpool_limits
import internal_model as base


def direct(queries, keys, labels, values):
    expanded = keys[labels]
    out = np.empty_like(queries)
    for position, query in enumerate(queries, 1):
        scores = expanded[:position] @ query
        factors = np.exp(scores-scores.max())
        out[position-1] = (factors @ values[:position])/factors.sum()
    return out


def aggregate(queries, keys, labels, values):
    # Count and value sums make the multiplicity correction without logarithms.
    out = np.empty_like(queries)
    counts = np.zeros(len(keys),dtype=queries.dtype)
    totals = np.zeros_like(keys)
    for position, query in enumerate(queries):
        code = labels[position]
        counts[code] += 1
        totals[code] += values[position]
        scores = keys @ query
        factors = np.exp(scores-scores.max())
        out[position] = (factors @ totals)/(factors @ counts)
    return out


def attention(inputs, vectors, config, settings):
    size, width = config["bank_size"], config["width"]
    # A new probe, not a trained attention layer. Only one key table row per bigram address.
    keys = vectors[size:2*size].astype(np.float64)
    labels = inputs[:,1]-size
    values = np.tanh(vectors[inputs].astype(np.float64).sum(axis=1))
    queries = values/np.sqrt(width)
    output = {}
    for length in settings["lengths"]:
        times = {"direct":[], "aggregate":[]}
        args = queries[:length], keys, labels[:length], values[:length]
        order = ["direct","aggregate"]
        for _ in range(settings["repeats"]):
            observed = {}
            for name in order:
                start = perf_counter()
                observed[name] = (direct if name=="direct" else aggregate)(*args)
                times[name].append(perf_counter()-start)
            order.reverse()
        error = float(np.abs(observed["direct"]-observed["aggregate"]).max())
        assert error < 1e-11
        output[length] = dict(active_addresses=len(np.unique(labels[:length])),
                              direct_seconds=float(np.median(times["direct"])),
                              aggregate_seconds=float(np.median(times["aggregate"])), max_error=error)
    return output


def main(corpus):
    config = json.loads(Path(__file__).with_name("settings.json").read_text())
    settings = json.loads(Path(__file__).with_name("probe.json").read_text())
    raw = corpus.read_bytes()
    assert sha256(raw).hexdigest() == config["data_sha256"]
    data = np.frombuffer(raw,np.uint8).astype(np.int64)
    history = config["history"]
    valid = base.windows(data[slice(*config["validation"])],history)
    test = base.windows(data[slice(*config["test"])],history)
    controls = {}
    for length in config["examples"]:
        rows = base.windows(data[:length+history],history)
        scores = {}
        for mass in settings["smoothing"]:
            scores[mass] = base.counts_baseline(rows, valid, dict(config,smooth=mass))["bits"]
        best = min(scores,key=scores.get)
        controls[length] = dict(validation=scores,best=best,
                                test=base.counts_baseline(rows,test,dict(config,smooth=best)))
    kept = {}
    def export(params,encode):
        kept.update(params=params,encode=encode)
    run = base.train(config,"literal",config["seeds"][0],data[:max(config["examples"])+history],
                     valid,test,export=export)
    encode = kept["encode"]
    inputs = encode(test)
    modified = data[slice(*config["test"])].copy()
    boundary = len(modified)//2
    modified[boundary:] = 0
    repeated = encode(base.windows(modified,history))
    assert np.array_equal(inputs[:boundary-history+1],repeated[:boundary-history+1])
    print(json.dumps(dict(tuned_counts=controls, replay_bits=run["bits"], prefix_checks=boundary-history+1,
                          probe=attention(inputs,kept["params"][0],config,settings)),indent=2))


if __name__ == "__main__":
    with threadpool_limits(limits=1):
        main(Path(sys.argv[1]))
