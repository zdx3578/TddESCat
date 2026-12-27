"""Two rounds of gradient-induced discrete operator growth inside a causal Transformer."""
import json, sys
from pathlib import Path
from time import perf_counter,process_time
import numpy as np
from threadpoolctl import threadpool_limits
from hashlib import sha256
import transformer_train as tr
import induction
import frontier

HOME=Path(__file__).parent
OPTIONS=json.loads((HOME/"operator_settings.json").read_text())


def history(rows,length):
    # The first byte of each block uses only itself. Zero is reserved for absent history.
    return np.ascontiguousarray(np.lib.stride_tricks.sliding_window_view(
        np.pad(rows[:,:-1],((0,0),(length-1,0))),length,axis=1).reshape(-1,length),dtype=np.uint8)


def raw_program(context,gradient,choices):
    packed=np.zeros(len(context),np.int64)
    proposed=[]
    for offset,column in enumerate(context.T[::-1],1):
        packed=packed*256+column
        if offset<2:
            continue
        values,lookup,counts=np.unique(packed,return_counts=True,return_inverse=True)
        totals=induction.aggregate(lookup,gradient,len(counts))
        totals-=counts[:,None]*gradient.mean(axis=0)
        scores=(totals**2).sum(axis=1)/np.maximum(counts*(1-counts/len(context)),1.e-9)
        for which in np.argsort(-scores,kind="stable")[:choices]:
            proposed.append((float(scores[which]),offset,int(values[which])))
    # Reserve one learned action for all unselected combinations.
    return sorted(proposed,reverse=True)[:choices-1]


def raw_route(context,program):
    packed=np.zeros(len(context),np.int64)
    choice=np.full(len(context),len(program),dtype=np.int16)
    for offset,column in enumerate(context.T[::-1],1):
        packed=packed*256+column
        for slot,(_,size,key) in enumerate(program):
            if offset==size:
                choice=np.minimum(choice,np.where(packed==key,np.int16(slot),np.int16(len(program))))
    return choice


def assign(rows,programs,method,options):
    if not programs:
        return None
    data=history(rows,options["history"])
    parts=[]
    for index,program in enumerate(programs):
        if method=="literal":
            labels=raw_route(data,program)
        else:
            labels=frontier.route(data,program)
            data=np.column_stack((data,labels.astype(np.uint8)))
        parts.append(labels+index*options["leaves"])
    return np.stack(parts,axis=1).reshape(len(rows),rows.shape[1]-1,len(parts))


def observe(weights,rows,labels,conf):
    signals=[]
    amount=conf["evaluation_batch"]
    for pos in range(0,len(rows),amount):
        chunk=slice(pos,pos+amount)
        _,_,signal=tr.network(weights,rows[chunk],conf,"observe",None if labels is None else labels[chunk])
        signals.append(signal)
    return np.vstack(signals).astype(np.float64)


def evaluate(weights,rows,labels,conf):
    losses=[]
    amount=conf["evaluation_batch"]
    for pos in range(0,len(rows),amount):
        chunk=slice(pos,pos+amount)
        loss=tr.network(weights,rows[chunk],conf,"eval",None if labels is None else labels[chunk])
        losses.append(loss)
    return np.concatenate(losses)/np.log(2)


def new_branch(weights,moments,rows,labels,programs,seed,method,conf,options,signals=None):
    if method=='online':
        assert signals is not None and np.isfinite(signals).all()
        gradient=signals.reshape(-1,conf['width']).astype(np.float64)
    else:
        gradient=observe(weights,rows,labels,conf)
    if method=="shuffled":
        gradient=np.random.default_rng(seed+17*len(programs)).permutation(gradient,axis=0)
    data=history(rows,options["history"])
    if method=="literal":
        program=raw_program(data,gradient,options['leaves'])
        details=dict(records=len(program))
    else:
        if labels is not None:
            previous=labels.reshape(len(data),-1)%options["leaves"]
            data=np.column_stack((data,previous.astype(np.uint8)))
        program,assigned,details=frontier.grow_tree(data,gradient,options,
                                         "quick" if method=="individual" else "checked")
        assert np.array_equal(assigned,induction.route_tree(data,program))
        if labels is not None:
            details['relation']=induction.relation(previous[:,0],assigned)
    amount=conf['audit_blocks']
    before=tr.network(weights,rows[:amount],conf,'predict',None if labels is None else labels[:amount])
    programs.append(program)
    labels=assign(rows,programs,method,options)
    for group in [weights,*moments]:
        if 'coupling' not in group:
            group['coupling']=np.zeros(conf['width'],np.float32)
            group['effects']=np.empty((0,conf['width']),np.float32)
        group['effects']=np.vstack((group['effects'],np.zeros((options['leaves'],conf['width']),np.float32)))
    after=tr.network(weights,rows[:amount],conf,'predict',labels[:amount])
    details['functional_error']=float(np.max(abs(after-before)))
    assert details['functional_error']<=1e-6
    return labels,details


def check():
    conf=tr.CONFIG
    rng=np.random.default_rng(202)
    weights=tr.init(202,conf["initial_units"],conf,np.float64)
    weights['effects']=rng.standard_normal((64,conf['width']))*.05
    weights['coupling']=rng.standard_normal(conf["width"])*.1
    rows=rng.integers(1,conf['vocabulary'],(5,conf['context']+1))
    labels=rng.integers(0,32,(len(rows),conf["context"],2))+np.array([0,32])
    _,grads=tr.network(weights,rows,conf,'train',labels)
    errors={}
    for name,value in list(weights.items()):
        direction=rng.standard_normal(value.shape)
        def objective(scale):
            weights[name]=value+scale*direction
            return tr.network(weights,rows,conf,'eval',labels).mean()
        difference=(objective(1.e-6)-objective(-1.e-6))/2.e-6
        weights[name]=value
        errors[name]=float(abs(difference-(grads[name]*direction).sum()))
    assert max(errors.values())<1e-7
    return errors


def fit(data,size,seed,method,conf,options):
    tick=perf_counter()
    cpu=process_time()
    train=tr.blocks(data[:size+1],conf)
    valid=tr.blocks(data[slice(*conf['validation'])],conf)
    test=tr.blocks(data[slice(*conf['test'])],conf)
    assert train.shape[0]*conf['context']==size and size+1<conf["test"][0] and 0 not in data
    weights=tr.init(seed,conf['initial_units'],conf)
    moments=[{name:np.zeros_like(value) for name,value in weights.items()} for _ in range(2)]
    shuffle=np.random.default_rng(seed+1)
    starts=np.zeros(conf['initial_units'],np.int64)
    programs=[]
    labels=validation_labels=None
    selected=None
    evolution=[]
    growth=[]
    steps=0
    signals=None
    captured=0
    for epoch in range(conf['epochs']):
        if epoch in conf['after_epochs']:
            marking=perf_counter()
            labels,details=new_branch(weights,moments,train,labels,programs,seed,method,conf,options,signals)
            validation_labels=assign(valid,programs,method,options)
            growth.append(dict(seconds=perf_counter()-marking,**details))
        tap=method=='online' and epoch+1 in conf['after_epochs']
        signals=np.full((len(train),conf['context'],conf['width']),np.nan,np.float32) if tap else None
        order=shuffle.permutation(len(train))
        count=conf['blocks_per_batch']
        for start in range(0,len(train),count):
            use=order[start:start+count]
            observer=np.empty((len(use)*conf['context'],conf['width']),np.float32) if tap else None
            loss,directions=tr.network(weights,train[use],conf,'train',None if labels is None else labels[use],observer)
            if tap:
                signals[use]=observer.reshape(len(use),conf['context'],conf['width'])
                captured+=len(observer)
            steps+=1
            tr.update(weights,moments,directions,steps,starts,conf)
        quality=float(evaluate(weights,valid,validation_labels,conf).mean(dtype=np.float64))
        if epoch>=max(conf['after_epochs']) and (selected is None or quality<selected[0]):
            selected=(quality,epoch+1,{name:value.copy() for name,value in weights.items()})
        evolution.append(dict(valid=quality,seconds=perf_counter()-tick))
    elapsed=perf_counter()-tick
    cpu_seconds=process_time()-cpu
    quality,epoch,model=selected
    tests=[]
    for _ in range(conf["test_repeats"]):
        begin=perf_counter()
        slots=assign(test,programs,method,options)
        losses=evaluate(model,test,slots,conf)
        tests.append(perf_counter()-begin)
    changed=test[:64].copy()
    boundary=conf["context"]//2
    changed[:,boundary:]=1
    changed_labels=assign(changed,programs,method,options)
    assert np.array_equal(changed_labels[:,:boundary],slots[:64,:boundary])
    def prefix(inputs,bindings):
        return tr.network(model,inputs,conf,"predict",bindings).reshape(len(inputs),conf["context"],-1)[:,:boundary]
    assert np.array_equal(prefix(test[:64],slots[:64]),prefix(changed,changed_labels))
    removed={**model,'effects':np.zeros_like(model["effects"])}
    disabled=float(evaluate(removed,test,slots,conf).mean(dtype=np.float64))
    bytes_used=sum(len(program)*9 for program in programs) if method=="literal" else sum(
                    part.nbytes for program in programs for part in program)
    return dict(size=size,method=method,seed=seed,captured=captured,params=sum(array.size for array in model.values()),
                routing_bytes=bytes_used,best_epoch=epoch,validation_bits=quality,fit_seconds=elapsed,
                cpu_fit_seconds=cpu_seconds,score_seconds=float(np.median(tests)),test_targets=len(losses),
                bits=float(losses.mean(dtype=np.float64)),disabled=disabled,epochs=evolution,growth=growth,
                test_sections=[float(item.mean(dtype=np.float64)) for item in np.array_split(losses,20)])


if __name__=="__main__":
    with threadpool_limits(limits=1):
        if sys.argv[1]=="check":
            print(json.dumps(check()))
        else:
            raw=Path(sys.argv[1]).read_bytes()
            assert sha256(raw).hexdigest()==tr.CONFIG['sha256']
            data=np.frombuffer(raw,dtype=np.uint8)
            frontier.compile_kernel(tr.CONFIG['width'])
            for size in tr.CONFIG["train_targets"]:
                for index,seed in enumerate(tr.CONFIG["seeds"]):
                    if index%int(sys.argv[3])!=int(sys.argv[2]):
                        continue
                    for method in np.random.default_rng(seed+size).permutation(OPTIONS["methods"]):
                        print(json.dumps(fit(data,size,seed,str(method),tr.CONFIG,OPTIONS)),flush=True)
