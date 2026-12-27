"""Supervised partitions induced from per-example *neural* gradients, not class labels."""
import heapq
import numpy as np


def sums(codes, vectors, size):
    result = np.zeros((size, vectors.shape[1]),dtype=vectors.dtype)
    np.add.at(result,codes,vectors)
    return result


def aggregate(codes, vectors, size):
    order = np.argsort(codes,kind='stable')
    sorted_codes = codes[order]
    starts = np.r_[0, np.flatnonzero(np.diff(sorted_codes))+1]
    total = np.zeros((size,vectors.shape[1]),dtype=vectors.dtype)
    total[sorted_codes[starts]] = np.add.reduceat(vectors[order],starts,axis=0)
    return total


def best_split(observations,backward,minimum,ridge,mode):
    """Optimize a split on arbitrary observed columns via the leading gradient covariance.
    Each candidate cut is scored by *all* components of the backward vector.
    """
    count = len(observations)
    if count<2*minimum:
        return None
    center = backward.mean(axis=0)
    winner = None
    high = 0.
    for position,values in enumerate(observations.T):
        freq = np.bincount(values,minlength=256)
        seen = np.flatnonzero(freq)
        if len(seen)<2:
            continue
        amount = freq[seen]
        grouped = aggregate(values,backward,len(freq))[seen]
        contrast = grouped - amount[:,None]*center
        norms = (contrast**2).sum(axis=1)
        factor = 1/(amount+ridge)+1/(count-amount+ridge)
        scores = np.where((amount>=minimum)&(count-amount>=minimum),norms*factor,0.)
        single = int(np.argmax(scores))
        if scores[single]>high:
            high = float(scores[single])
            winner = (position,seen[single:single+1],high,False)
        if mode=="singleton" or len(seen)<4:
            continue
        # Power iteration for the leading eigenvector of the normalized between-value scatter.
        scatter = contrast.T @ (contrast/(amount[:,None]+ridge))
        vector = scatter[np.argmax(np.diag(scatter))]
        for _ in range(5):
            vector = scatter @ vector
            vector = vector/max(1e-18,np.linalg.norm(vector))
        ranks = np.argsort((contrast@vector)/(amount+ridge),kind='stable')
        sizes = np.cumsum(amount[ranks])[:-1]
        total = np.cumsum(contrast[ranks],axis=0)[:-1]
        scores = np.sum(total**2,axis=1)*(1/(sizes+ridge)+1/(count-sizes+ridge))
        scores[(sizes<minimum)|(count-sizes<minimum)] = 0
        cut = int(scores.argmax())
        if scores[cut] > high*(1+1e-10):
            high = float(scores[cut])
            winner = (position,seen[ranks[:cut+1]],high,cut>0 and cut+2<len(seen))
    return winner


def grow_tree(contexts,gradients,options,mode):
    queue, leaves, rules = [],{},{}
    def propose(node,examples):
        leaves[node]=examples
        best = best_split(contexts[examples],gradients[examples],options['minimum'],options['ridge'],mode)
        if best is not None:
            heapq.heappush(queue,(-best[2],node,best))
    propose(0,np.arange(len(contexts)))
    while queue and len(leaves)<options['leaves']:
        _,node,(column,subset,gain,novel) = heapq.heappop(queue)
        indices = leaves.pop(node)
        mask = np.zeros(256,bool)
        mask[subset]=True
        side = mask[contexts[indices,column]]
        if side.sum()>len(side)//2:
            mask = np.bincount(contexts[indices[~side],column],minlength=256)>0
            side = ~side
        # New values are routed toward the larger child.
        child = 2*len(rules)+1
        rules[node]=(column,mask,child,gain,novel)
        propose(child,indices[side])
        propose(child+1,indices[~side])
    finish = {node:slot for slot,node in enumerate(sorted(leaves))}
    assert len(finish)==options['leaves']
    # Materialize the routing program. Leaves have distinct operator row numbers.
    nodes = len(leaves)+len(rules)
    columns = np.zeros(nodes,np.uint8)
    members = np.zeros((nodes,256),np.uint8)
    jump = np.zeros(nodes,np.int16)
    labels = np.full(nodes,-1,np.int16)
    assigned = np.zeros(len(contexts),np.int16)
    for node,(column,mask,child,_,_) in rules.items():
        columns[node]=column
        members[node]=mask
        jump[node]=child
    for node,slot in finish.items():
        labels[node]=slot
        assigned[leaves[node]]=slot
    trace = dict(split_columns=np.bincount([r[0] for r in rules.values()],minlength=contexts.shape[1]).tolist(),
                 multi_value_splits=int(sum(r[4] for r in rules.values())),
                 root_column=int(columns[0]),root_set=np.flatnonzero(members[0]).tolist(),
                 first_multi_value=next((dict(column=int(column),values=np.flatnonzero(mask).tolist(),gain=float(gain))
                     for column,mask,_,gain,multi in rules.values() if multi),None))
    return (columns,np.packbits(members,axis=1,bitorder='little'),jump,labels),assigned,trace


def route_tree(contexts,program):
    columns,members,jump,labels=program
    reached=np.zeros(len(contexts),np.int16)
    waiting=np.arange(len(contexts))
    while len(waiting):
        node=reached[waiting]
        value=contexts[waiting,columns[node]]
        active=(members[node,value>>3]>>(value&7))&1
        reached[waiting]=jump[node]+(1-active)
        waiting=waiting[labels[reached[waiting]]<0]
    return labels[reached]


def relation(a,b):
    """On observed support, a refines b iff (a,b) has as many values as a."""
    first,second = int(a.max())+1,int(b.max())+1
    joint = np.bincount(a.astype(np.int32)*second+b,minlength=first*second).reshape(first,second)
    distinct = int(np.count_nonzero(joint))
    rows = int(np.count_nonzero(joint.sum(axis=1)))
    columns = int(np.count_nonzero(joint.sum(axis=0)))
    return dict(joint=distinct,left=rows,right=columns,left_refines=distinct==rows,
                right_refines=distinct==columns, incomparable=distinct>max(rows,columns))


def induce(contexts, gradients, options, mode, seed):
    residual = gradients.astype(np.float64)
    if mode in ("permuted","quick_permuted","checked_permuted"):
        residual = residual[np.random.default_rng(seed+100).permutation(len(contexts))]
    programs,labels,trace = [],[],[]
    features = contexts
    tree_function=grow_tree
    if options.get('native'):
        from frontier import grow_tree as tree_function
    for index in range(options["trees"]):
        program,assigned,details = tree_function(features,residual,options,mode)
        assert np.array_equal(assigned,route_tree(features,program))
        totals=aggregate(assigned,residual,options['leaves'])
        mass=np.bincount(assigned,minlength=options['leaves'])
        explained = totals/(mass[:,None]+options['ridge'])
        energy = float(np.square(residual).sum())
        residual -= explained[assigned]
        details.update(explained_fraction=float(1-np.square(residual).sum()/energy),min_support=int(mass.min()))
        programs.append(program)
        labels.append(assigned)
        trace.append(details)
        if mode in ("compose","checked","checked_permuted"):
            features=np.column_stack((features,assigned.astype(np.uint8)))
    orders = [dict(first=left,second=right,**relation(labels[left],labels[right]))
              for left in range(len(labels)) for right in range(left)]
    return programs, np.stack(labels,axis=1),dict(trees=trace,relations=orders)
