"""Single-stream causal decoder. Layer recomputation, tiled masks and tied loss.
Float32 one-step smoke profile on byte IDs, or repeated training on pretokenized data.
"""
import argparse
from hashlib import sha256
from pathlib import Path
from time import perf_counter, process_time
import json
import resource
import numpy as np
from threadpoolctl import threadpool_limits
from transformer_train import activate, norm, dnorm, softmax


def create(config, dtype):
    draw = np.random.default_rng(config["seed"])
    width, units, layers = (config[key] for key in ("width","units","layers"))
    def matrix(rows, columns, scale):
        return draw.standard_normal((rows,columns),dtype=dtype)*dtype(scale)
    weights = {"shared":matrix(config["vocabulary"],width,.02)}
    for layer in range(layers):
        scale = (2*layers)**(-.5)
        weights[layer,"read"] = matrix(width,3*width,width**(-.5))
        weights[layer,"mix"] = matrix(width,width,width**(-.5)*scale)
        weights[layer,"gate"] = matrix(width,2*units,width**(-.5))
        weights[layer,"write"] = matrix(units,width,units**(-.5)*scale)
    return weights


def rotary(config,dtype):
    channels = config["width"]//config["heads"]
    assert channels%2==0 and channels*config["heads"]==config["width"]
    positions = np.arange(config["context"])
    angles = np.outer(positions,config["rotary_base"]**(-np.arange(0,channels,2)/channels))
    return np.cos(angles).astype(dtype),np.sin(angles).astype(dtype)


def rotate(inputs,angles,reverse=False):
    cosine,sine = angles
    if reverse:
        sine = -sine
    even,odd = inputs[:,:,::2],inputs[:,:,1::2]
    result = np.empty_like(inputs)
    result[:,:,::2] = even*cosine-odd*sine
    result[:,:,1::2] = even*sine+odd*cosine
    return result


def attention(vectors,angles,config,upstream=None):
    length, heads = config["context"],config["heads"]
    query,key,value = vectors.reshape(length,3,heads,-1).transpose(1,2,0,3)
    query,key = rotate(query,angles),rotate(key,angles)
    scale = query.shape[2]**(-.5)
    backward = upstream is not None
    if backward:
        incoming = upstream.reshape(length,heads,-1).transpose(1,0,2)
        dquery,dkey,dvalue = (np.zeros_like(query) for _ in range(3))
    else:
        result = np.empty_like(query)
    for first in range(0,length,config["attention_chunk"]):
        stop=min(first+config["attention_chunk"],length)
        scores = (query[:,first:stop]@key[:,:stop].swapaxes(1,2))*scale
        scores[:,:,first:stop][:,np.triu(np.ones((stop-first,stop-first),bool),k=1)] = -np.inf
        weights = softmax(scores)
        if backward:
            change = incoming[:,first:stop]
            dvalue[:,:stop] += weights.swapaxes(1,2)@change
            weighted = change@value[:,:stop].swapaxes(1,2)
            update = (weighted-(weighted*weights).sum(axis=-1,keepdims=True))*weights*scale
            dkey[:,:stop] += update.swapaxes(1,2)@query[:,first:stop]
            dquery[:,first:stop] = update@key[:,:stop]
        else:
            result[:,first:stop] = weights@value[:,:stop]
    if backward:
        packed = np.stack((rotate(dquery,angles,True),rotate(dkey,angles,True),dvalue),axis=0)
        return packed.transpose(2,0,1,3).reshape(length,-1)
    return result.transpose(1,0,2).reshape(length,-1)


def block(state,layer,weights,angles,config,upstream=None,gradients=None):
    normalized, initial_scale = norm(state,config["norm_epsilon"])
    vectors = normalized@weights[layer,"read"]
    message = attention(vectors,angles,config)
    residual = state+message@weights[layer,"mix"]
    hidden,hidden_scale = norm(residual,config["norm_epsilon"])
    gate,content = np.split(hidden@weights[layer,"gate"],2,axis=1)
    activation,sigmoid = activate(gate)
    if upstream is None:
        return residual+(activation*content)@weights[layer,"write"]
    gradients[layer,"write"] = (activation*content).T@upstream
    write_gradient = upstream@weights[layer,"write"].T
    pair = np.column_stack((write_gradient*content*(sigmoid+activation*(1-sigmoid)),write_gradient*activation))
    gradients[layer,"gate"] = hidden.T@pair
    incoming = upstream+dnorm(pair@weights[layer,"gate"].T,hidden,hidden_scale)
    gradients[layer,"mix"] = message.T@incoming
    dvectors = attention(vectors,angles,config,incoming@weights[layer,"mix"].T)
    gradients[layer,"read"] = normalized.T@dvectors
    return incoming+dnorm(dvectors@weights[layer,"read"].T,normalized,initial_scale)


def model(tokens,weights,angles,config,training=False,trace=False):
    indices = tokens[:-1]
    count = len(indices)
    shared = weights["shared"]
    state = shared[indices]
    saved = []
    for layer in range(config["layers"]):
        if training:
            saved.append(state)
        state = block(state,layer,weights,angles,config)
    final,scale = norm(state,config["norm_epsilon"])
    if trace:
        return final
    if training:
        gradients = {"shared":np.zeros_like(shared)}
        result = np.empty_like(final)
    loss = 0.
    for start in range(0,count,config["decoder_chunk"]):
        end = min(start+config["decoder_chunk"],count)
        target = tokens[start+1:end+1]
        rows = np.arange(len(target))
        output = softmax(final[start:end]@shared.T)
        loss -= float(np.log(output[rows,target]).sum(dtype=np.float64))
        if training:
            output[rows,target]-=1
            output /= count
            result[start:end] = output@shared
            gradients["shared"] += output.T@final[start:end]
    if training:
        upstream = dnorm(result,final,scale)
        for layer in reversed(range(config["layers"])):
            upstream = block(saved.pop(),layer,weights,angles,config,upstream,gradients)
        np.add.at(gradients["shared"],indices,upstream)
        return loss/count,gradients
    return loss/count


def verify(config):
    small = dict(config,width=16,layers=2,heads=2,units=24,vocabulary=32,context=17,
                 attention_chunk=6,decoder_chunk=5)
    random = np.random.default_rng(9021)
    weights = create(small,np.float64)
    angles = rotary(small,np.float64)
    data = random.integers(small["vocabulary"],size=small["context"]+1)
    altered = data.copy()
    altered[9:] = (altered[9:]+2)%small["vocabulary"]
    def prefix(values):
        return model(values,weights,angles,small,trace=True)[:9]
    assert np.array_equal(prefix(data),prefix(altered))
    _,derivatives = model(data,weights,angles,small,True)
    errors = {}
    for key,saved in list(weights.items()):
        direction = random.standard_normal(saved.shape)
        direction /= np.linalg.norm(direction)
        def score(step):
            weights[key]=saved+direction*step
            return model(data,weights,angles,small)
        finite = (score(1e-6)-score(-1e-6))/2e-6
        weights[key]=saved
        errors[str(key)] = float(abs(finite-np.sum(direction*derivatives[key])))
    assert max(errors.values())<1e-7
    return dict(causal_prefix_unchanged=True,gradient_error=errors)


def optimize(weights,gradients,first,second,step,config):
    momentum,decay=config["first_moment"],config["second_moment"]
    rate = config["learning_rate"]*(1-decay**step)**.5/(1-momentum**step)
    norm_square=0.
    for key in weights:
        gradient=gradients.pop(key)
        assert np.isfinite(gradient).all()
        norm_square+=float(np.sum(gradient*gradient,dtype=np.float64))
        first[key]*=momentum
        first[key]+=(1-momentum)*gradient
        second[key]*=decay
        second[key]+=(1-decay)*gradient*gradient
        weights[key]-=rate*first[key]/(np.sqrt(second[key])+config["adam_epsilon"])
    return norm_square**.5


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("corpus",type=Path)
    parser.add_argument("--config",type=Path,default=Path(__file__).with_name("transformer_scale.json"))
    parser.add_argument("--check",action="store_true")
    args=parser.parse_args()
    config=json.loads(args.config.read_text())
    if args.check:
        print(json.dumps(verify(config)))
        return
    raw=args.corpus.read_bytes()
    assert sha256(raw).hexdigest()==config["sha256"]
    if config["source_format"]=="bytes":
        data=np.frombuffer(raw,np.uint8)
    else:
        assert config["source_format"]=="numpy_ids"
        data=np.load(args.corpus,allow_pickle=False)
        assert data.ndim==1 and data.dtype.kind in "iu"
    assert data.min()>=0 and data.max()<config["vocabulary"]
    spans=sorted(config[key] for key in ("train_span","test_span","validation_span"))
    assert 0<=spans[0][0] and spans[-1][1]<=len(data)
    assert all(left[1]<=right[0] for left,right in zip(spans,spans[1:]))
    length=config["context"]
    assert min(end-start for start,end in spans)>length
    source=data[slice(*config["train_span"])]
    assert len(source)>=1+length*config["steps"]
    start, cpu = perf_counter(),process_time()
    weights=create(config,np.float32)
    angles=rotary(config,np.float32)
    first,second=({key:np.zeros_like(param) for key,param in weights.items()} for _ in range(2))
    print(json.dumps(dict(initialization_seconds=perf_counter()-start,params=sum(v.size for v in weights.values()),
                          layers=config["layers"],context=length,vocabulary=config["vocabulary"],
                          source_format=config["source_format"],train_steps=config["steps"])),flush=True)
    for step in range(1,config["steps"]+1):
        tick=perf_counter()
        batch=source[(step-1)*length:step*length+1]
        loss,gradients=model(batch,weights,angles,config,True)
        back=perf_counter()-tick
        magnitude=optimize(weights,gradients,first,second,step,config)
        assert np.isfinite(loss) and magnitude>0
        print(json.dumps(dict(step=step,first_loss_bits=loss/np.log(2.),first_id_count=len(np.unique(batch)),
                              forward_backward_seconds=back,step_seconds=perf_counter()-tick,
                              gradient_norm=magnitude,peak_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)),flush=True)
    fit, cpu_fit = perf_counter()-start,process_time()-cpu
    scores={}
    for name,chunk in [("last_training_block",batch),("first_validation_block",data[slice(*config["validation_span"])][:length+1]),
                       ("first_test_block",data[slice(*config["test_span"])][:length+1])]:
        tick=perf_counter()
        score=model(chunk,weights,angles,config)
        assert np.isfinite(score)
        scores[name]=dict(bits=score/np.log(2.),seconds=perf_counter()-tick)
    print(json.dumps(dict(fit_seconds=fit,cpu_fit_seconds=cpu_fit,scores=scores,
                          peak_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)))


if __name__=="__main__":
    with threadpool_limits(limits=1):
        main()
