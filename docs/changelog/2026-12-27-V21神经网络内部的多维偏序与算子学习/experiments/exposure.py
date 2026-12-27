"""Fixed update count, no checkpoint selection. Use replication.json passages."""
import json
import sys
from time import process_time, perf_counter
from threadpoolctl import threadpool_limits
import numpy as np
import frontier
import neural_train as table
import transformer_train as network
import operator_train as operator


def run(data, conf, seed, method, size, rounds):
    start = process_time()
    elapsed = perf_counter()
    dense = method == "dense"
    units = conf["control_units"] if dense else conf["initial_units"]
    weights = network.init(seed, units, conf)
    moments = [{name: np.zeros_like(value) for name, value in weights.items()} for _ in range(2)]
    starts = np.zeros(units, np.int64)
    train = network.blocks(data[:size+1], conf)
    count = conf["blocks_per_batch"]
    shuffle = np.random.default_rng(seed+1)
    updates = 0
    programs, growth, training_loss = [], [], []
    labels = signals = None
    assert len(train) % count == 0 and len(train)*conf["context"] == size
    for epoch in range(rounds):
        if not dense and epoch in conf["after_epochs"]:
            before = process_time()
            labels, details = operator.new_branch(weights, moments, train, labels,
                        programs, seed, method, conf, operator.OPTIONS, signals)
            growth.append(dict(cpu=process_time()-before, **details))
        capture = method == "online" and epoch+1 in conf["after_epochs"]
        signals = np.full((len(train), conf["context"], conf["width"]),
                          np.nan, np.float32) if capture else None
        epoch_loss = 0.0
        for use in shuffle.permutation(len(train)).reshape(-1, count):
            observed = np.empty((len(use)*conf["context"], conf["width"]),
                                np.float32) if capture else None
            loss, gradients = network.network(weights, train[use], conf, "train",
                        None if dense or labels is None else labels[use], observed)
            epoch_loss += float(loss)*len(use)
            if capture:
                signals[use] = observed.reshape(len(use), conf["context"], conf["width"])
            updates += 1
            network.update(weights, moments, gradients, updates, starts, conf)
        training_loss.append(epoch_loss / len(train) / np.log(2))
    fit_seconds = perf_counter()-elapsed
    fit_cpu = process_time()-start
    assert updates == conf["updates"]
    assert len(programs) == (0 if dense else 2)
    test = network.blocks(data[slice(*conf["test"])], conf)
    scoring = process_time()
    addresses = operator.assign(test, programs, method, operator.OPTIONS)
    losses = operator.evaluate(weights, test, addresses, conf)
    test_cpu = process_time()-scoring
    assert np.isfinite(losses).all()
    routing = sum(len(program)*9 for program in programs) if method == "literal" else sum(
        part.nbytes for program in programs for part in program)
    return dict(seed=seed, method=method, size=size, rounds=rounds, updates=updates,
            targets=rounds*size, extra_observed=0 if dense or method=="online" else size*len(programs),
            train_bpb=training_loss, cpu=fit_cpu, seconds=fit_seconds, test_cpu=test_cpu,
            discovery=growth, parameters=sum(item.size for item in weights.values()),
            routing_bytes=routing, bits=float(losses.mean(dtype=np.float64)),
            sections=[float(part.mean(dtype=np.float64)) for part in np.array_split(losses, 20)])


def main(domain):
    spec = table.read("replication.json")
    settings = table.read("exposure.json")
    windows = spec["windows"][domain]
    offset = windows["start"]
    data = table.corpus(domain, table.read("induction_settings.json"))[offset:]
    conf = dict(network.CONFIG, vocabulary=128 if domain=="shakespeare" else 256,
                test=[point-offset for point in windows["test"]], **settings)
    assert 0 not in data and data.max() < conf["vocabulary"]
    assert max(arm[1]+1 for arm in settings["arms"]) < windows["validation"][0]-offset
    assert windows["validation"][1] <= windows["test"][0] and conf["test"][1] <= len(data)
    now = perf_counter()
    frontier.compile_kernel(conf["width"])
    compile_seconds = perf_counter()-now
    for seed in spec["seeds"]:
        for choice in np.random.default_rng(seed+offset).permutation(len(settings["arms"])):
            result = run(data, conf, seed, *settings["arms"][choice])
            result.update(dataset=domain, compile_seconds=compile_seconds)
            print(json.dumps(result, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    with threadpool_limits(limits=1):
        main(sys.argv[1])
