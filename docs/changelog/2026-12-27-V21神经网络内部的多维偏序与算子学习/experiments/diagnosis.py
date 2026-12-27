"""Retrospective, paired diagnosis of growth.py on its original ASCII corpus.

Run alongside the original growth experiment, with assertions enabled.
Start the original policies and re-ranked controls from each identical
two-epoch state. Evaluation-only ablations never affect checkpoint choice.
"""
import json
import sys
from hashlib import sha256
from pathlib import Path

import numpy as np
from threadpoolctl import threadpool_limits

import growth
import internal_model as base
import refinement
from check_operators import grouped_gradient

HOME = Path(__file__).resolve().parent
VIEWS = ("raw", "next_16", "prior_16")
MODES = ("raw_gradient", "multidimensional", "permuted", "reranked", "reranked_permuted")


def read_settings(name):
    return json.loads((HOME / name).read_text())


def separation(sums, counts, total_sum, total_count):
    centered = sums - counts[:, None] * (total_sum / total_count)
    return np.sum(centered**2, axis=1) / np.maximum(counts*(1-counts/total_count), 1e-9)


def rerank(gradients, keys, unknown, slots):
    """Re-score the original shortlist on the still-unclaimed support."""
    vectors = gradients[unknown].astype(np.float64)
    centered = vectors - vectors.mean(axis=0)
    candidates, incident = [], []
    for name in VIEWS:
        values, labels, counts = np.unique(keys[name][unknown], return_inverse=True, return_counts=True)
        sums = np.zeros((len(counts), centered.shape[1]))
        np.add.at(sums, labels, centered)
        original = np.sum(sums**2, axis=1)/np.maximum(counts*(1-counts/len(labels)), 1e-9)
        order = np.argsort(-original, kind="stable")[:slots]
        ids = np.full(len(counts), -1, dtype=int)
        ids[order] = len(candidates)+np.arange(len(order))
        candidates.extend((name, int(values[pos])) for pos in order)
        incident.append(ids[labels])
    links = np.stack(incident, axis=1)
    memberships = [[] for _ in candidates]
    rows, kinds = np.nonzero(links >= 0)
    for row, kind in zip(rows, kinds):
        memberships[links[row,kind]].append(row)
    memberships = [np.array(rows, dtype=int) for rows in memberships]
    support = np.array([len(rows) for rows in memberships])
    sums = np.array([vectors[rows].sum(axis=0) for rows in memberships])
    available = np.ones(len(vectors), bool)
    total = vectors.sum(axis=0)
    remaining = len(vectors)
    selected = []
    while len(selected) < slots:
        score = separation(sums, support, total, remaining)
        score[(support == 0)|(support >= remaining)] = -np.inf
        best = int(np.argmax(score))
        assert np.isfinite(score[best])
        selected.append(candidates[best])
        indexes = memberships[best]
        removed = indexes[available[indexes]]
        available[removed] = False
        total -= vectors[removed].sum(axis=0)
        remaining -= len(removed)
        affected = links[removed]
        local, kinds = np.nonzero(affected>=0)
        addresses = affected[local,kinds]
        np.add.at(support, addresses, -1)
        np.add.at(sums, addresses, -vectors[removed[local]])
    return selected


def classify(keys, rules):
    """The first matching candidate wins, exactly as in growth.py."""
    fallback = len(rules)+1
    destinations = np.full(len(keys["raw"]), fallback)
    for name in VIEWS:
        subset = [(code, index+1) for index,(view,code) in enumerate(rules) if name==view]
        if subset:
            addresses, slots = np.array(sorted(subset)).T
            destinations = np.minimum(destinations, np.r_[fallback,slots][base.index(keys[name], addresses)])
    destinations[destinations==fallback] = 0
    return destinations


def audit(gradients, keys, unknown, selected, reference):
    """Measure displacement on distinct suffix keys and collision on window instances."""
    vectors = gradients[unknown].astype(np.float64)
    vectors -= vectors.mean(axis=0)
    inputs = {name:values[unknown] for name,values in keys.items()}
    assigned = classify(inputs, selected)
    raw, representatives, labels, counts = np.unique(inputs["raw"], return_index=True,
        return_inverse=True, return_counts=True)
    by_suffix = assigned[representatives]
    assert np.array_equal(by_suffix[labels],assigned)
    destinations, support = np.unique(by_suffix[by_suffix>0],return_counts=True)
    assert len(destinations)==len(selected)
    kinds = np.array(["unmatched"]+[view for view,_ in selected])
    multiplicity = np.r_[0,support]
    coarse = kinds[1:]!="raw"
    rank_keys = np.array([code for name,code in reference])
    remapped = by_suffix[np.searchsorted(raw,rank_keys)]
    # Compare each selected rule's initial and realized support.
    extent = np.zeros(len(assigned),int)
    partial = 0
    for slot,(name,key) in enumerate(selected,1):
        matched = inputs[name]==key
        extent += matched
        partial += int(np.count_nonzero(matched)>np.count_nonzero(assigned==slot))
    # Energy of centered literal means before and after pooling across raw suffixes.
    literal_sum = np.zeros((len(raw),vectors.shape[1]))
    np.add.at(literal_sum,labels,vectors)
    literal_energy = np.sum(literal_sum**2,axis=1)/counts
    row_sum = np.zeros((len(selected)+1,vectors.shape[1]))
    np.add.at(row_sum,by_suffix,literal_sum)
    row_energy = np.sum(row_sum**2,axis=1)/np.maximum(1,np.bincount(assigned))
    merged = multiplicity[by_suffix] > 1
    return dict(unresolved=len(vectors), chosen=len(selected), coarse=int(coarse.sum()),
        coarse_only_one_literal=int(np.sum(coarse & (support==1))),
        coarse_multiple_literals=int(np.sum(coarse & (support>1))),
        distinct_literals_matched=int(support.sum()), windows_matched=int((assigned>0).sum()),
        windows_multi_hit=int((extent>1).sum()), partially_shadowed=partial,
        top_raw_rule_absent=len(reference)-len(set(reference)&set(selected)),
        top_raw_unique_via_coarse=int(((multiplicity[remapped]==1)&(kinds[remapped]!="raw")).sum()),
        top_raw_pooled=int((multiplicity[remapped]>1).sum()),
        top_raw_uncovered=int((remapped==0).sum()),
        merged_literal_energy=float(literal_energy[merged].sum()),
        merged_shared_energy=float(row_energy[multiplicity>1].sum()))


def train_epoch(bundle,inputs,targets,order,config,settings,epoch):
    params, means, squares = bundle
    size = len(targets)
    batch = settings["batch"]
    assert size%batch==0
    for position in range(0,size,batch):
        choice = order[position:position+batch]
        directions = grouped_gradient(params,inputs[choice],targets[choice])[2]
        updates = epoch*(size//batch)+position//batch+1
        rate = config["learning_rate"]*np.sqrt(1-0.999**updates)/(1-0.9**updates)
        for param,first,second,gradient in zip(params,means,squares,directions):
            first *= 0.9
            first += 0.1*gradient
            second *= 0.999
            second += 0.001*gradient**2
            param -= rate*first/(np.sqrt(second)+1e-8)


def initial_inputs(rows, projections, anchors, width):
    return np.stack([base.index(refinement.packed(rows[:,:-1],span,projections,"raw"),anchor)
                     +width*(span-1) for span,anchor in enumerate(anchors,1)],axis=1)


def encode(rows, projections, anchors, rules, width, seen):
    inputs = initial_inputs(rows,projections,anchors,width)
    off_support = np.zeros_like(inputs,dtype=bool)
    for span,chosen in enumerate(rules,3):
        unknown = inputs[:,span-1]==width*(span-1)
        keys = {name:refinement.packed(rows[:,:-1],span,projections,name) for name in VIEWS}
        destinations = classify(keys,chosen)
        matched = unknown & (destinations>0)
        inputs[matched,span-1] += len(anchors[span-1])+destinations[matched]
        off_support[matched,span-1] = base.index(keys["raw"][matched],seen[span-3])==0
    return inputs,off_support


def optimize(bundle, gradients, training, valid, config, settings, orders, original, anchors, projections, seen):
    width = config["bank_size"]
    rules = {mode:[] for mode in MODES}
    audits = {mode:[] for mode in MODES}
    for span in range(3,config["history"]+1):
        offset = width*(span-1)
        unknown = original[:,span-1]==offset
        slots = width-len(anchors[span-1])-1
        for mode in MODES:
            keys = {name:refinement.packed(training[:,:-1],span,projections[mode],name) for name in VIEWS}
            if mode.startswith("reranked"):
                selected = rerank(gradients,keys,unknown,slots)
            else:
                names = ["raw"] if mode=="raw_gradient" else VIEWS
                selected = growth.propose(gradients,keys,unknown,names,mode,slots)
            rules[mode].append(selected)
            audits[mode].append(audit(gradients, keys, unknown, selected, rules["raw_gradient"][-1]))
        for group in bundle:
            group[0][offset+width-slots:offset+width] = group[0][offset]
    checkpoints, metrics = {}, {}
    for mode in MODES:
        inputs,missing = encode(training,projections[mode],anchors,rules[mode],width,seen)
        validation,_ = encode(valid,projections[mode],anchors,rules[mode],width,seen)
        assert not missing.any()
        current = [[array.copy() for array in group] for group in bundle]
        params = current[0]
        assert np.array_equal(params[0][inputs].sum(axis=1),params[0][original].sum(axis=1))
        scores = []
        for epoch in range(settings["warmup"],config["epochs"]):
            train_epoch(current,inputs,training[:,-1],orders[epoch],config,settings,epoch)
            loss = float(base.evaluate(params,validation,valid[:,-1]).mean())
            if not scores or min(scores)>loss:
                checkpoints[mode] = [array.copy() for array in params]
            if mode.startswith("reranked") and epoch+1==metrics["raw_gradient"]["best_epoch"]:
                checkpoints[mode+"_matched"] = [array.copy() for array in params]
            scores.append(loss)
        metrics[mode] = dict(validation=scores,best_epoch=int(np.argmin(scores))+settings["warmup"]+1)
    return checkpoints,rules,metrics,audits


def evaluate(rows, projections, anchors, rules, checkpoints, width, seen):
    losses = {}
    inputs_by_mode = {}
    for mode in MODES:
        inputs,off = encode(rows,projections[mode],anchors,rules[mode],width,seen)
        inputs_by_mode[mode] = inputs
        losses[mode] = base.evaluate(checkpoints[mode],inputs,rows[:,-1])
        if mode.startswith("reranked"):
            losses[mode+"_matched"] = base.evaluate(checkpoints[mode+"_matched"],inputs,rows[:,-1])
        if mode=="multidimensional":
            never = off.any(axis=1)
            known_only = np.where(off, np.arange(len(anchors))*width,inputs)
            losses["restrict_to_seen"] = base.evaluate(checkpoints[mode],known_only,rows[:,-1])
    delta = losses["multidimensional"].astype(float)-losses["raw_gradient"]
    raw = inputs_by_mode["raw_gradient"][:,2:] % width
    mapped = inputs_by_mode["multidimensional"][:,2:] % width
    dropped = ((raw>=width//2)&(mapped==0)).any(axis=1)
    extended = ((raw==0)&(mapped>=width//2)).any(axis=1)
    cases = np.where(dropped,"lost",np.where(extended,"extra","other"))
    groups = {}
    for name in ("lost","extra","other"):
        mask = cases==name
        groups[name] = dict(count=int(mask.sum()),delta_per_all=float(delta[mask].sum()/len(delta)))
    return dict(targets=len(rows),bits={name:float(values.mean()) for name,values in losses.items()},
                cross_support_targets=int(never.sum()), cases=groups)


def run(data,config,settings,seed,prior):
    size = max(settings["sizes"])
    width,history = config["bank_size"],config["history"]
    assert (width,history)==(512,6)
    prefix = data[:size+history]
    training = base.windows(prefix,history)
    valid = base.windows(data[slice(*config["validation"])],history)
    projections = base.projections(prefix,config)
    anchors = [base.dictionary(refinement.packed(training[:,:-1],span,projections,"raw"),
                              width if span<3 else width//2) for span in range(1,history+1)]
    seen = [np.unique(refinement.packed(training[:,:-1],span,projections,"raw"))
            for span in range(3,history+1)]
    original = initial_inputs(training,projections,anchors,width)
    params = base.initialize(config,"literal",seed)
    bundle = [params]+[[np.zeros_like(param) for param in params] for _ in range(2)]
    random = np.random.default_rng(seed+1)
    orders = [random.permutation(size) for _ in range(config["epochs"])]
    for epoch in range(settings["warmup"]):
        train_epoch(bundle,original,training[:,-1],orders[epoch],config,settings,epoch)
    gradients = growth.hidden_gradients(params,original,training[:,-1])
    randomized = base.projections(prefix,config,seed)
    projections = {mode: randomized if mode.endswith("permuted") else projections for mode in MODES}
    checkpoints,rules,metrics,audits = optimize(bundle,gradients,training,valid,config,settings,
        orders,original,anchors,projections,seen)
    segments = {name:read_settings(name+".json")["holdout"] for name in ["growth","curve","gates","projection"]}
    segments.update(refinement=read_settings("refinement.json")["test"],initial=config["test"])
    evaluation = {}
    for name,(start,stop) in segments.items():
        assert start>=len(prefix) and (stop<=config["validation"][0] or start>=config["validation"][1])
        block = base.windows(data[start:stop],history)
        evaluation[name] = evaluate(block,projections,anchors,rules,checkpoints,width,seen)
    for mode in MODES[:3]:
        original_row, = [row for row in prior if row["seed"]==seed and row["examples"]==size and row["mode"]==mode]
        assert np.allclose(metrics[mode]["validation"],original_row["validation"][settings["warmup"]:],atol=1e-6,rtol=0)
        assert abs(evaluation["growth"]["bits"][mode]-original_row["bits"])<1e-6
    return dict(seed=seed,examples=size,validation=metrics,audit=audits,evaluation=evaluation)


def main(source):
    config, settings = read_settings("settings.json"),read_settings("growth.json")
    raw = source.read_bytes()
    assert sha256(raw).hexdigest()==config["data_sha256"]
    prior = [json.loads(row) for row in (HOME/"growth.jsonl").read_text().splitlines()]
    data = np.frombuffer(raw,np.uint8).astype(np.int64)
    for seed in config["seeds"]:
        print(json.dumps(run(data,config,settings,seed,prior)),flush=True)


if __name__=="__main__":
    if not __debug__:
        raise ValueError("Assertions must be enabled")
    with threadpool_limits(limits=1):
        main(Path(sys.argv[1]))
