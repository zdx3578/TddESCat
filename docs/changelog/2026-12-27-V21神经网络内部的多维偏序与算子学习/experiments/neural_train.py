"""Neural growth with gradient-induced axes. Test sets are scored after training only."""
import json
import sys
import time
from pathlib import Path
from hashlib import sha256
import numpy as np
from threadpoolctl import threadpool_limits
import internal_model as base
from growth import hidden_gradients
import induction

home=Path(__file__).parent
read=lambda name:json.loads((home/name).read_text())
clock=time.perf_counter


def corpus(name,settings):
    record=read("corpus_sources.json").get(name,settings['shakespeare'])
    data=Path(record["filename"]).read_bytes()
    assert sha256(data).hexdigest()==record["sha256"]
    return np.frombuffer(data,dtype=np.uint8)


def addresses(contexts):
    code=np.zeros(len(contexts),np.int64)
    for column in contexts.T[::-1]:
        code=code*256+column
        yield code


def make_dictionary(contexts,width):
    return [base.dictionary(keys,width if index<2 else width//2) for index,keys in enumerate(addresses(contexts))]


def encoded(contexts,dictionaries,width):
    return np.stack([base.index(keys,table)+span*width for span,(keys,table) in enumerate(zip(addresses(contexts),dictionaries))],axis=1).astype(np.int16)


def distinct(inputs):
    value=np.ascontiguousarray(inputs)
    keys=value.view(np.dtype((np.void, value.dtype.itemsize*value.shape[1]))).ravel()
    _,first,codes=np.unique(keys,return_index=True,return_inverse=True)
    return value[first],codes


def prediction(params,inputs):
    state=np.tanh(params[0][inputs].sum(axis=1))
    logits=state@params[1]+params[2]
    logits-=logits.max(axis=1,keepdims=True)
    mass=np.exp(logits)
    return mass/mass.sum(axis=1,keepdims=True),state


def score(params,inputs,targets):
    # No target information participates in equivalence or routing.
    unique,codes=distinct(inputs)
    distribution=np.concatenate([prediction(params,unique[start:start+4096])[0] for start in range(0,len(unique),4096)])
    return -np.log2(distribution[codes,targets].clip(1e-30))


def step(params,active,codes,targets):
    unique,inverse,count=np.unique(codes,return_inverse=True,return_counts=True)
    routed=active[unique]
    prob,state=prediction(params,routed)
    classes=prob.shape[1]
    histogram=np.bincount(inverse*classes+targets,minlength=len(unique)*classes).reshape(prob.shape)
    output=(prob*count[:,None].astype(prob.dtype)-histogram.astype(prob.dtype))/len(codes)
    back=(output@params[1].T)*(1-state*state)
    grad=np.zeros_like(params[0])
    for row in routed.T:
        np.add.at(grad,row,back)
    return [grad,state.T@output,output.sum(axis=0)],len(unique)


def literal_rules(gradient,contexts,encoded_train,options,mode):
    selected=[]
    for span,keys in enumerate(addresses(contexts)):
        if span<2:
            continue
        missing=encoded_train[:,span]==span*options["bank_size"]
        unseen=keys[missing]
        values,ids,counts=np.unique(unseen,return_inverse=True,return_counts=True)
        if mode=="frequency":
            scores=counts
        else:
            current=gradient[missing].astype(np.float64)
            totals=induction.aggregate(ids,current,len(values))
            totals-=counts[:,None]*current.mean(axis=0)
            scores=np.sum(totals**2,axis=1)/np.maximum(counts*(1-counts/len(unseen)),1.e-9)
        selected.append(np.sort(values[np.argsort(-scores,kind="stable")[:options["leaves"]]]))
    return selected


def new_rows(options):
    return np.arange(2,6)*options['bank_size']+options['bank_size']//2


def grow(params,means,squares,inputs,rows,options,mode,seed):
    contexts=rows[:,:-1]
    gradient=hidden_gradients(params,inputs,rows[:,-1])
    before=params[0][inputs].sum(axis=1)
    bases=new_rows(options)
    info={}
    if mode in ("raw","frequency"):
        selected=literal_rules(gradient,contexts,inputs,options,mode)
        for group,origin in enumerate(bases):
            for bundle in [params,means,squares]:
                bundle[0][origin:origin+options['leaves']]=bundle[0][origin-options['leaves']]
        def route(raw,initial):
            result=initial.copy()
            for column,keys in enumerate(addresses(raw)):
                if column<2:
                    continue
                chosen=base.index(keys,selected[column-2])
                use=(chosen>0)&(initial[:,column]==column*options["bank_size"])
                result[use,column]=bases[column-2]+chosen[use]-1
            return result
        info["extra_bytes"]=sum(table.nbytes for table in selected)
    else:
        evaluate_tree=induction.route_tree
        if options.get("native"):
            from frontier import route as evaluate_tree
        programs,assigned,info=induction.induce(contexts,gradient,options,mode,seed)
        for start in bases:
            params[0][start:start+options['leaves']]=0
        def route(raw,initial):
            parts=[initial]
            features=raw
            for bank,program in enumerate(programs):
                address=evaluate_tree(features,program)
                parts.append((address+bases[bank]).astype(np.int16)[:,None])
                if mode in ("compose","checked","checked_permuted"):
                    features=np.column_stack((features,address.astype(np.uint8)))
            return np.concatenate(parts,axis=1)
        info["extra_bytes"]=sum(item.nbytes for program in programs for item in program)
    after=route(contexts,inputs)
    assert np.array_equal(before,params[0][after].sum(axis=1))
    return route,after,info


def train(data,name,size,seed,mode,options,callback=None):
    layout=options["intervals"][name]
    valid,test=layout["validation"],layout["test"]
    history=options['history']
    width=options['bank_size']
    assert history==6 and width==512 and options["leaves"]==256 and options["trees"]==4
    assert size+history<=valid[0]<valid[1]<=test[0]<test[1]<=len(data)
    assert max(data)<options["alphabet"]
    rows=base.windows(data[:size+history],history)
    validation=base.windows(data[slice(*valid)],history)
    final=base.windows(data[slice(*test)],history)
    start=clock()
    start_cpu=time.process_time()
    anchors=make_dictionary(rows[:,:-1],width)
    initial=encoded(rows[:,:-1],anchors,width)
    inputs=initial
    check=encoded(validation[:,:-1],anchors,width)
    params=base.initialize(options,"literal",seed)
    means=[np.zeros_like(item) for item in params]
    squares=[np.zeros_like(item) for item in params]
    random=np.random.default_rng(seed+1)
    active,lookup=distinct(inputs)
    validation_curve=[]
    train_rows=[]
    elapsed=[]
    epoch_cost=[]
    best=None
    updates=0
    for epoch in range(options["epochs"]):
        if epoch==options["warmup"]:
            tick=clock()
            frozen=params[0][check].sum(axis=1)
            route,inputs,info=grow(params,means,squares,initial,rows,options,mode,seed)
            check=route(validation[:,:-1],check)
            assert np.array_equal(frozen,params[0][check].sum(axis=1))
            active,lookup=distinct(inputs)
            induction_seconds=clock()-tick
        order=random.permutation(size)
        current=0
        tick=clock()
        for position in range(0,size,options['batch']):
            chosen=order[position:position+options["batch"]]
            gradients,distinct_rows=step(params,active,lookup[chosen],rows[chosen,-1])
            updates+=1
            current+=distinct_rows
            rate=options["learning_rate"]*np.sqrt(1-0.999**updates)/(1-0.9**updates)
            for param,first,second,delta in zip(params,means,squares,gradients):
                first*=0.9
                first+=0.1*delta
                second*=0.999
                second+=0.001*delta**2
                param-=rate*first/(np.sqrt(second)+1e-8)
        epoch_cost.append(clock()-tick)
        train_rows.append(current)
        value=float(score(params,check,validation[:,-1]).mean(dtype=np.float64))
        validation_curve.append(value)
        if epoch>=options["warmup"] and (best is None or value<best_loss):
            best=[item.copy() for item in params]
            best_epoch=epoch+1
            best_loss=value
        elapsed.append(clock()-start)
    cpu_seconds=time.process_time()-start_cpu
    def infer(contexts):
        return route(contexts,encoded(contexts,anchors,width))
    tests=[]
    for _ in range(options["evaluation_repeats"]):
        tick=clock()
        final_input=infer(final[:,:-1])
        losses=score(best,final_input,final[:,-1])
        tests.append(clock()-tick)
    # Causal invariant: appending or altering future observations cannot change old addresses.
    halfway=len(final)//2
    assert np.array_equal(final_input[:halfway],infer(final[:halfway,:-1]))
    if callback is not None:
        callback(best,infer,inputs,final_input,rows,final)
    output=dict(dataset=name,size=size,seed=seed,method=mode,parameters=sum(item.size for item in best),
                parameter_bytes=sum(item.nbytes for item in best),routing_bytes=sum(item.nbytes for item in anchors)+info["extra_bytes"],
                best_epoch=best_epoch,valid=validation_curve,bits=float(losses.mean(dtype=np.float64)),
                blocks=[float(part.mean(dtype=np.float64)) for part in np.array_split(losses,20)],
                train_seconds=elapsed[-1],cpu_seconds=cpu_seconds,elapsed=elapsed,
                induction_seconds=induction_seconds,update_seconds=epoch_cost,
                infer_us=1e6*float(np.median(tests))/len(losses),train_unique=train_rows,
                tested=len(losses),train_paths=len(active))
    return output,info


def check_gradient(options):
    rng=np.random.default_rng(4)
    params=[item.astype(np.float64) for item in base.initialize(options,"literal",202)]
    batch=rng.integers(0,128,(20,10))
    codes=rng.integers(0,len(batch),512)
    targets=rng.integers(0,options['alphabet'],len(codes))
    exact=base.network(params,batch[codes],targets,True)
    result,_=step(params,batch,codes,targets)
    worst=max(float(np.max(abs(a-b))) for a,b in zip(exact,result))
    assert worst<1e-12
    return worst


def main(settings,partition,total):
    options=read(settings)
    if options.get('native'):
        from frontier import compile_kernel
        compile_kernel()
    check_gradient(options)
    jobs=[(name,size,seed) for name in options["datasets"] for size in options["sizes"] for seed in options["seeds"]]
    for serial,(name,size,seed) in enumerate(jobs):
        if serial%total!=partition:
            continue
        data=corpus(name,options)
        for method in np.random.default_rng(seed+size).permutation(options['methods']):
            output,info=train(data,name,size,seed,str(method),options)
            if options.get("traces") and size==max(options["sizes"]) and seed==options["seeds"][0]:
                (home/("trace_"+name+"_"+str(method)+".json")).write_text(json.dumps(info,indent=2))
            print(json.dumps(output),flush=True)


if __name__=="__main__":
    with threadpool_limits(limits=1):
        main(sys.argv[1],int(sys.argv[2]),int(sys.argv[3]))
