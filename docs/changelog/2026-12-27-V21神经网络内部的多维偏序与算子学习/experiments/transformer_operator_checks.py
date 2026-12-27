"""Validate cached-operator training signals against an independent full-network pass."""
from pathlib import Path
import json
import numpy as np
from threadpoolctl import threadpool_limits
from transformer_scale import create, rotary, model
from transformer_operator import proposals, prepare, evaluate_head, score


def check():
    home=Path(__file__).parent
    setup=json.loads((home/"transformer_operator.json").read_text())
    network=json.loads((home/setup["base_config"]).read_text())
    network.update(width=16,layers=2,heads=2,units=24,vocabulary=32,context=80,
                   attention_chunk=16,decoder_chunk=13)
    setup.update(new_units=4,axes=8)
    random=np.random.default_rng(219)
    weights=create(network,np.float64)
    angles=rotary(network,np.float64)
    layer=network["layers"]-1
    shared=weights["shared"]
    tokens=random.integers(network["vocabulary"],size=network["context"]+1)
    cache=prepare(tokens,weights,angles,network)
    gate,content=np.split(weights[layer,"gate"],2,axis=1)
    old=weights[layer,"write"]
    initial=evaluate_head(cache,weights[layer,"gate"],old)
    loss,signal=score(tokens,initial,shared,network,True)
    values={}
    for kind in setup["variants"]:
        left,right,_=proposals(cache[1],signal,kind,setup)
        joined=np.column_stack((gate,left,content,right))
        expanded=np.vstack((old,np.zeros((setup["new_units"],network["width"]))))
        weights[layer,"gate"]=joined
        weights[layer,"write"]=expanded
        new_loss,gradients=model(tokens,weights,angles,network,True)
        change=abs(loss-new_loss/np.log(2.))
        trial=random.normal(size=expanded[-setup["new_units"]:].shape)
        expected=float((gradients[layer,"write"][-len(trial):]*trial).sum())
        def measured(step):
            current=expanded.copy()
            current[-len(trial):]+=step*trial
            cached=score(tokens,evaluate_head(cache,joined,current),shared,network)
            weights[layer,"write"]=current
            full=model(tokens,weights,angles,network)/np.log(2.)
            assert abs(cached-full)<1e-10
            return cached*np.log(2.)
        finite=(measured(1e-6)-measured(-1e-6))/2e-6
        error=abs(finite-expected)
        assert change<1e-10 and error<1e-7
        values[kind]=dict(zero_change=change,gradient_error=error)
    return values


if __name__=="__main__":
    with threadpool_limits(limits=1):
        print(json.dumps(check()))
