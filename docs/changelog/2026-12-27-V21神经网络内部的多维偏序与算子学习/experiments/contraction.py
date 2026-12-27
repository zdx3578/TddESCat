"""Post-training operator tests. Validation contracts branches. Test and extra text never select them."""
from pathlib import Path
import json, sys
from hashlib import sha256
import numpy as np
from threadpoolctl import threadpool_limits
import transformer_train as tr
import operator_train as op
import frontier
import induction


def replay(data,record):
    config=tr.CONFIG
    train=tr.blocks(data[:record['size']+1],config)
    seed=record['seed']
    width=config['initial_units']
    model=tr.init(seed,width,config)
    moments=[{key:np.zeros_like(value) for key,value in model.items()} for _ in range(2)]
    rng=np.random.default_rng(seed+1)
    starts=np.zeros(width,np.int64)
    programs=[]
    labels=None
    steps=0
    for epoch in range(record["best_epoch"]):
        if epoch in config["after_epochs"]:
            labels,_=op.new_branch(model,moments,train,labels,programs,seed,record["method"],config,op.OPTIONS)
        order=rng.permutation(len(train))
        for pos in range(0,len(order),config["blocks_per_batch"]):
            use=order[pos:pos+config["blocks_per_batch"]]
            _,gradient=tr.network(model,train[use],config,"train",None if labels is None else labels[use])
            steps+=1
            tr.update(model,moments,gradient,steps,starts,config)
    return model,programs,train,labels


def cache_head(model,rows):
    config=tr.CONFIG
    length,heads,width=config["context"],config["heads"],config["width"]
    chunks=[]
    for pos in range(0,len(rows),config["evaluation_batch"]):
        batch=rows[pos:pos+config["evaluation_batch"]]
        state=(model["token"][batch[:,:-1]]+model["position"]).reshape(-1,width)
        normalized=tr.norm(state,config["norm_epsilon"])[0]
        query,key,value=(normalized@model["qkv"]).reshape(len(batch),length,3,heads,width//heads).transpose(2,0,3,1,4)
        attention=(query@key.swapaxes(-1,-2))*(width//heads)**(-.5)
        attention[:,:,np.triu(np.ones((length,length),dtype=bool),k=1)]=-np.inf
        message=(tr.softmax(attention)@value).transpose(0,2,1,3).reshape(-1,width)
        residual=state+message@model["mix"]
        hidden=tr.norm(residual,config["norm_epsilon"])[0]
        features=tr.activate(hidden@model["expand"]+model["offset"])[0]
        chunks.append((residual+features@model["write"],1+np.tanh(hidden*model["coupling"])))
    return tuple(np.concatenate(parts) for parts in zip(*chunks))+(rows[:,1:].reshape(-1),)


def losses(model,cache,labels):
    base,gate,targets=cache
    result=[]
    for pos in range(0,len(labels),2048):
        pick=slice(pos,pos+2048)
        activation=base[pick]+gate[pick]*model["effects"][labels[pick]].sum(axis=1)
        prediction=tr.softmax(tr.norm(activation,tr.CONFIG["norm_epsilon"])[0]@model["decode"])
        result.append(-np.log2(prediction[np.arange(len(prediction)),targets[pick]]))
    return np.concatenate(result)


def compact(program,aliases):
    columns,members,jump,labels=[part.copy() for part in program]
    labels[labels>=0]=aliases[labels[labels>=0]]
    for index in range(len(labels)-1,-1,-1):
        if labels[index]>=0:
            continue
        first=jump[index]
        if labels[first]>=0 and labels[first]==labels[first+1]:
            labels[index]=labels[first]
    # Rebuild a topological, contiguous representation with both children adjacent.
    nodes=[0]
    for node in nodes:
        if labels[node]<0:
            start=jump[node]
            jump[node]=len(nodes)
            nodes.extend((start,start+1))
    return tuple(part[nodes] for part in (columns,members,jump,labels))


def test_contractions(model,programs,train,train_ids,valid):
    leaf_count=op.OPTIONS['leaves']
    aliases=[np.arange(leaf_count,dtype=np.int16) for _ in programs]
    cache=cache_head(model,valid)
    original=op.assign(valid,programs,'checked',op.OPTIONS).reshape(-1,2)
    word=op.history(valid,op.OPTIONS["history"])
    labels=original.copy()
    loss=losses(model,cache,labels)
    first=float(loss.mean(dtype=np.float64))
    decisions=[]
    for dimension in [1,0]:
        _,_,jump,leaf=programs[dimension]
        mass=np.bincount(train_ids[:,:,dimension].ravel()%leaf_count,minlength=leaf_count)
        descendants={}
        for node in range(len(jump)-1,-1,-1):
            if leaf[node]>=0:
                descendants[node]=[leaf[node]]
                continue
            left=jump[node]
            family=descendants[left]+descendants[left+1]
            descendants[node]=family
            if len(set(aliases[dimension][family]))!=2:
                continue
            representative=int(family[np.argmax(mass[family])])
            use=np.flatnonzero(np.isin(original[:,dimension]%leaf_count,family))
            if not len(use):
                continue
            changed=labels[use].copy()
            changed[:,dimension]=dimension*leaf_count+representative
            if dimension==0:
                # The previously discovered class can be queried by the second program.
                features=np.column_stack((word[use],changed[:,0].astype(np.uint8)))
                changed[:,1]=leaf_count+aliases[1][frontier.route(features,programs[1])]
            reduced=tuple(field[use] for field in cache)
            revised=losses(model,reduced,changed)
            delta=float((revised-loss[use]).sum(dtype=np.float64))
            accept=delta<=0
            decisions.append(dict(dimension=dimension,node=node,validation_support=len(use),change_bits=delta,contract=accept))
            if accept:
                aliases[dimension][family]=representative
                labels[use]=changed
                loss[use]=revised
    compacted=[compact(program,alias) for program,alias in zip(programs,aliases)]
    assigned=op.assign(valid,compacted,'checked',op.OPTIONS).reshape(-1,2)
    assert np.array_equal(assigned,labels)
    assert np.allclose(losses(model,cache,assigned),loss,atol=1.e-5)
    return compacted,dict(changes=decisions,initial_valid=first,revised_valid=float(loss.mean(dtype=np.float64)),
                          retained=[int((program[-1]>=0).sum()) for program in compacted],
                          route_bytes=sum(a.nbytes for program in compacted for a in program))


def witness(labels,actions,side):
    by_class={}
    for pos,code in enumerate(labels[:,side]):
        other=by_class.setdefault(int(code),pos)
        if not np.array_equal(actions[pos],actions[other]):
            return dict(positions=[other,pos],bindings=[labels[other].tolist(),labels[pos].tolist()])
    return None


def operate(data,item,settings):
    model,programs,training,train_ids=replay(data,item)
    valid=tr.blocks(data[slice(*tr.CONFIG["validation"])],tr.CONFIG)
    compressed,review=test_contractions(model,programs,training,train_ids,valid)
    assert abs(review["initial_valid"]-item["validation_bits"])<1.e-5
    scores={}
    for name,interval in [('test',tr.CONFIG["test"]),('additional',settings['additional'])]:
        rows=tr.blocks(data[slice(*interval)],tr.CONFIG)
        pair=op.assign(rows,programs,"checked",op.OPTIONS)
        small=op.assign(rows,compressed,"checked",op.OPTIONS)
        old=op.evaluate(model,rows,pair,tr.CONFIG)
        new=op.evaluate(model,rows,small,tr.CONFIG)
        if name=='test':
            assert abs(float(old.mean(dtype=np.float64))-item['bits'])<1e-6
        labels=pair.reshape(-1,2)
        keys,first,codes=np.unique(labels,axis=0,return_index=True,return_inverse=True)
        effects=model["effects"][labels].sum(axis=1)
        joint=model["effects"][keys].sum(axis=1)
        assert np.array_equal(effects,joint[codes])
        assert np.array_equal(labels,keys[codes])
        assert abs(float(losses(model,cache_head(model,rows),labels).mean(dtype=np.float64))-float(old.mean(dtype=np.float64)))<1e-5
        scores[name]=dict(original=float(old.mean(dtype=np.float64)),compressed=float(new.mean(dtype=np.float64)),
                          unique_operators=len(keys),members=len(labels),
                          left_witness=witness(labels,effects,0),right_witness=witness(labels,effects,1))
    return dict(size=item["size"],seed=item["seed"],scores=scores,**review)


def main(filename,which,parts):
    raw=Path(filename).read_bytes()
    assert sha256(raw).hexdigest()==tr.CONFIG["sha256"]
    data=np.frombuffer(raw,np.uint8)
    home=Path(__file__).parent
    settings=json.loads((home/"contraction.json").read_text())
    assert settings['additional'][0]>=tr.CONFIG['test'][1] and settings['additional'][1]<=tr.CONFIG["validation"][0]
    frontier.compile_kernel(tr.CONFIG['width'])
    jobs=[item for path in sorted(home.glob('joins[0-9].jsonl')) for item in map(json.loads,path.read_text().splitlines())
          if item["method"]=="checked" and item["size"] in settings["sizes"]]
    assert len(jobs)==len(settings["sizes"])*len(tr.CONFIG["seeds"])
    for number,item in enumerate(jobs):
        if number%parts==which:
            print(json.dumps(operate(data,item,settings)),flush=True)


if __name__=="__main__":
    with threadpool_limits(limits=1):
        main(sys.argv[1],int(sys.argv[2]),int(sys.argv[3]))
