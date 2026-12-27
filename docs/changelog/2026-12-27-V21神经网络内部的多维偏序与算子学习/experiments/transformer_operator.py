"""Full-size last-layer expansion with fixed cached states after one all-network step.
Observe another training block, insert gated directions with zero outgoing weights,
then update the new output rows from the true loss signal. No held labels guide selection.
"""
from pathlib import Path
from time import perf_counter
from hashlib import sha256
import argparse
import resource
import json
import numpy as np
from threadpoolctl import threadpool_limits
import transformer_scale as base


def rms(array):
    return np.mean(array**2,dtype=np.float64)**.5


def centered(array):
    return array-array.mean(axis=0,keepdims=True)


def normalize_columns(hidden, directions):
    return directions/(np.mean((hidden@directions)**2,axis=0,keepdims=True)+1e-12)**.5


def gated(hidden, gate, content):
    return base.activate(hidden@gate)[0]*(hidden@content)


def proposals(hidden, signal, kind, config):
    # First half generates candidate operators, second half only evaluates the directions.
    random=np.random.default_rng(config["seed"])
    size=config["new_units"]
    axes=config["axes"]
    boundary=len(hidden)//2
    inputs, observed=hidden[:boundary],signal[:boundary]
    if kind=="permuted":
        observed=random.permutation(observed,axis=0)
    if kind.startswith("random"):
        gate,content=[np.linalg.qr(random.normal(size=(inputs.shape[1],axes*2)))[0].astype(inputs.dtype)
                      for _ in range(2)]
        gate=normalize_columns(inputs,gate)
    else:
        # Maximize the centered alignment and obtain a paired output direction.
        left,_,right=np.linalg.svd(centered(inputs).T@centered(observed),full_matrices=False)
        principal=left[:,:axes]
        gate=normalize_columns(inputs,np.column_stack((principal,-principal)))
        output_axes=np.tile(right[:axes].T,(1,2))
        # Given each gate and output direction, estimate the complementary content readout.
        content=inputs.T@(base.activate(inputs@gate)[0]*(centered(observed)@output_axes))
    content=normalize_columns(inputs,content)
    if kind=="random":
        return gate[:,:size],content[:,:size],{}
    later_signal=signal[boundary:]
    if kind=="permuted":
        later_signal=random.permutation(later_signal,axis=0)
    activations=gated(hidden,gate,content)
    folds=[]
    for features,error in [(activations[:boundary],observed),(activations[boundary:],later_signal)]:
        projected=centered(features)
        folds.append((projected.T@projected,projected.T@centered(error)))
    selected,criteria=[],[]
    damping=config["ridge"]*boundary
    for _ in range(size):
        directions=[cross/(np.diag(gram)[:,None]+damping)**.5 for gram,cross in folds]
        merit=np.sum(directions[0]*directions[1],axis=1)/boundary
        merit[selected]=-np.inf
        best=int(merit.argmax())
        selected.append(best)
        criteria.append(float(merit[best]))
        for gram,cross in folds:
            column=gram[:,best].copy()
            scale=column/(column[best]+damping)
            cross-=scale[:,None]*cross[best].copy()
            gram-=np.outer(scale,column)
    return gate[:,selected],content[:,selected],dict(first_merit=criteria[0],last_merit=criteria[-1],
             positive_count=sum(value>0 for value in criteria),candidate_indices=selected)


def prepare(tokens,weights,angles,model):
    state=weights["shared"][tokens[:-1]]
    for layer in range(model["layers"]-1):
        state=base.block(state,layer,weights,angles,model)
    layer=model["layers"]-1
    normalized,_=base.norm(state,model["norm_epsilon"])
    message=base.attention(normalized@weights[layer,"read"],angles,model)
    residual=state+message@weights[layer,"mix"]
    hidden,_=base.norm(residual,model["norm_epsilon"])
    return residual,hidden


def evaluate_head(cache, gate, write):
    residual,hidden=cache
    branch,content=np.split(hidden@gate,2,axis=1)
    return residual+(base.activate(branch)[0]*content)@write


def score(tokens,state,shared,model,return_signal=False):
    final,scale=base.norm(state,model["norm_epsilon"])
    if return_signal:
        incoming=np.empty_like(state)
    total=0.
    for first in range(0,len(state),model["decoder_chunk"]):
        last=min(len(state),first+model["decoder_chunk"])
        outputs=base.softmax(final[first:last]@shared.T)
        rows=np.arange(last-first)
        true=tokens[first+1:last+1]
        total-=float(np.log(outputs[rows,true]).sum(dtype=np.float64))
        if return_signal:
            outputs[rows,true]-=1
            incoming[first:last]=outputs@shared
    loss=total/len(state)/np.log(2.)
    if return_signal:
        return loss,base.dnorm(incoming,final,scale)
    return loss


def run(path, repetition):
    home=Path(__file__).parent
    config=json.loads((home/"transformer_operator.json").read_text())
    model=json.loads((home/config["base_config"]).read_text())
    if repetition:
        model["seed"] = config["seed"] = config["additional_seeds"][repetition-1]
    raw=path.read_bytes()
    assert model["source_format"]=="bytes" and sha256(raw).hexdigest()==model["sha256"]
    sequence=np.frombuffer(raw,dtype=np.uint8)
    length=model["context"]
    origin,end=model["train_span"]
    assert origin+2*(length+1)<=end<=model["test_span"][0]<model["validation_span"][0]
    warm=sequence[origin:origin+length+1]
    blocks={name:sequence[start:start+length+1] for name,start in
            [("training",origin+length+1),("validation",model["validation_span"][0]),("test",model["test_span"][0])]}
    layer=model["layers"]-1
    size=config["new_units"]
    start=perf_counter()
    weights=base.create(model,np.float32)
    # Keep the last 16 units absent from the initial all-layer update.
    oldgate,oldcontent=np.split(weights[layer,"gate"],2,axis=1)
    weights[layer,"gate"]=np.column_stack((oldgate[:,:-size],oldcontent[:,:-size]))
    weights[layer,"write"]=weights[layer,"write"][:-size].copy()
    del oldgate,oldcontent
    angles=base.rotary(model,np.float32)
    first,second=({key:np.zeros_like(param) for key,param in weights.items()} for _ in range(2))
    loss,gradients=base.model(warm,weights,angles,model,True)
    magnitude=base.optimize(weights,gradients,first,second,1,model)
    del first,second
    initial=sum(item.size for item in weights.values())
    print(json.dumps(dict(phase="warm",seconds=perf_counter()-start,warm_loss_bits=loss/np.log(2.),
                          gradient_norm=magnitude,initial_params=initial,context=length)),flush=True)
    cache_clock=perf_counter()
    cache={name:prepare(tokens,weights,angles,model) for name,tokens in blocks.items()}
    baseline={name:evaluate_head(item,weights[layer,"gate"],weights[layer,"write"]) for name,item in cache.items()}
    train_loss,signal=score(blocks["training"],baseline["training"],weights["shared"],model,True)
    original=dict(training=train_loss)
    for name in ["validation","test"]:
        original[name]=score(blocks[name],baseline[name],weights["shared"],model)
    print(json.dumps(dict(phase="cached_input",seconds=perf_counter()-cache_clock,bits=original,
                          peak_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)),flush=True)
    hidden=cache["training"][1]
    parent_gate,parent_content=np.split(weights[layer,"gate"],2,axis=1)
    for kind in config["variants"]:
        timer=perf_counter()
        gate,content,details=proposals(hidden,signal,kind,config)
        proposed=perf_counter()-timer
        # Physically insert the new columns and output rows in the final feedforward layer.
        joined=np.column_stack((parent_gate,gate,parent_content,content))
        write=np.vstack((weights[layer,"write"],np.zeros((size,model["width"]),dtype=np.float32)))
        parameters=initial-weights[layer,"gate"].size-weights[layer,"write"].size+joined.size+write.size
        zero_error=max(float(np.max(abs(evaluate_head(item,joined,write)-baseline[name]))) for name,item in cache.items())
        assert zero_error<1e-5
        activated=gated(hidden,gate,content)
        covariance=activated.T@activated/length
        derivative=activated.T@signal/length
        ridge=config["ridge"]*covariance.trace()/size
        correction=-np.linalg.solve(covariance+np.eye(size,dtype=activated.dtype)*ridge,derivative)
        # Same RMS of training-state change, all variants. No line search or validation tuning.
        correction *= config["relative_update"]*rms(baseline["training"])/rms(activated@correction)
        write[-size:]=correction
        assert (correction*derivative).sum()<0
        updated={name:evaluate_head(item,joined,write) for name,item in cache.items()}
        shift={name:rms(item-baseline[name])/rms(baseline[name]) for name,item in updated.items()}
        assert abs(shift["training"]-config["relative_update"])<1e-5
        activated_check=float(np.max(abs(updated["training"]-(baseline["training"]+activated@correction))))
        assert activated_check<1e-5
        fitting=perf_counter()-timer
        observed={name:score(blocks[name],item,weights["shared"],model) for name,item in updated.items()}
        assert all(np.isfinite(value) for value in observed.values())
        print(json.dumps(dict(phase="operator",kind=kind,params=parameters,units=write.shape[0],
                              proposal_seconds=proposed,fit_checks_seconds=fitting,
                              total_seconds=perf_counter()-timer,zero_output_change=zero_error,
                              gradient_norm=float(np.linalg.norm(derivative)),correction_norm=float(np.linalg.norm(correction)),
                              relative_state_change=shift,active_error=activated_check,bits=observed,
                              **details)),flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("corpus",type=Path)
    parser.add_argument("--repetition",type=int,choices=[0,1,2],default=0)
    args=parser.parse_args()
    with threadpool_limits(limits=1):
        run(args.corpus,args.repetition)
