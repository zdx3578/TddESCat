"""Follow-up after global selection. The earlier test set is not used here."""
from pathlib import Path
import argparse
import json
from hashlib import sha256
from threadpoolctl import threadpool_limits
import numpy as np
import internal_model as base


def packed(contexts, span, maps, name):
    # A nested exception partition. Distinct raw addresses for common strings.
    # All other strings are grouped on their oldest symbol only.
    value = contexts[:, -1].copy()
    for offset in range(2, span+1):
        codes = maps[name] if offset == span else maps["raw"]
        value = (value << 7) + codes[contexts[:, -offset]]
    return value


def prepare(keys, projected, rows, mode):
    if mode == "full" or np.array_equal(keys, projected):
        return base.dictionary(keys, rows)
    common = base.dictionary(keys, rows//2+1)
    restricted = base.index(keys,common) == 0
    if not restricted.any():
        return common
    cells = base.dictionary(projected[restricted], rows-len(common))
    # Store markers directly in unused high bits. Each token uses at most 42 bits.
    return np.concatenate((common, cells+(1 << 48)))


def lookup(keys, projected, bank):
    cut = np.searchsorted(bank, 1 << 48)
    fine = base.index(keys, bank[:cut])
    if cut == len(bank):
        return fine
    coarse = base.index(projected+(1 << 48), bank[cut:])
    return np.where(fine != 0, fine, np.where(coarse != 0, coarse+cut, 0))


def discover(training_bytes, config, mode, seed):
    history = config["history"]
    boundary = 4*len(training_bytes)//5
    maps = base.projections(training_bytes[:boundary], config, seed if mode == "permuted" else None)
    rows = base.windows(training_bytes, history)
    contexts = rows[:, :-1]
    fitting, inner = rows[:boundary-history], rows[boundary-history:]
    probability = np.full(len(inner), 1/config["alphabet"])
    paths, traces = [], []
    for span in range(1,history+1):
        fine = packed(contexts,span,maps,"raw")
        choices = ["raw"] if span < 3 or mode == "full" else [name for name in maps if name != "raw"]
        if mode == "select" and span >= 3:
            choices = ["raw"] + choices
        candidates = {}
        for name in choices:
            projected = packed(contexts,span,maps,name)
            bank = prepare(fine[:len(fitting)],projected[:len(fitting)],config["bank_size"],mode)
            addresses = lookup(fine,projected,bank)
            estimates = base.interpolate(fitting,inner,addresses[:len(fitting)],addresses[len(fitting):],
                                         probability,config)
            candidates[name] = (float(-np.log2(estimates).mean()), estimates)
        winner = min(choices, key=lambda name:candidates[name][0])
        traces.append({name:entry[0] for name,entry in candidates.items()})
        probability = candidates[winner][1]
        addresses = prepare(fine,packed(contexts,span,maps,winner),config["bank_size"],mode)
        paths.append((winner,addresses))
    return paths, maps, traces


def route(contexts, paths, maps, config):
    blocks = []
    for span,(name,bank) in enumerate(paths, start=1):
        fine = packed(contexts,span,maps,"raw")
        projected = fine if name == "raw" else packed(contexts,span,maps,name)
        blocks.append(lookup(fine,projected,bank)+(span-1)*config["bank_size"])
    return np.stack(blocks,axis=1)


def main(source, settings):
    config = json.loads(settings.read_text())
    raw = source.read_bytes()
    assert sha256(raw).hexdigest() == config["data_sha256"]
    data = np.frombuffer(raw,np.uint8).astype(np.int64)
    history = config["history"]
    assert history == 6 and config["alphabet"] == 128 and max(data)<128
    assert max(config["examples"])+history < config["validation"][0]
    assert config["validation"][1] <= config["test"][0] < config["test"][1] <= len(data)
    valid = base.windows(data[slice(*config["validation"])],history)
    test = base.windows(data[slice(*config["test"])],history)
    for count in config["examples"]:
        for seed in config["seeds"]:
            for mode in np.random.default_rng(seed).permutation(["full","hierarchy","permuted","select"]):
                result = base.train(config, mode, seed, data[:count+history], valid, test,
                                    discovery=discover, routing=route)
                print(json.dumps(result), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("corpus",type=Path)
    with threadpool_limits(limits=1):
        main(parser.parse_args().corpus,Path(__file__).with_name("refinement.json"))
