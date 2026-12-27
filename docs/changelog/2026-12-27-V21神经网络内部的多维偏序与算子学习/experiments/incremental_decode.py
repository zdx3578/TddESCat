"""Teacher-forced, single-position key/value-cache inference with strictly online tree traversal."""
from pathlib import Path
import json
from time import perf_counter_ns,process_time_ns
from types import FunctionType
from hashlib import sha256
import numpy as np
from threadpoolctl import threadpool_limits
import operator_train as op
import transformer_train as tr
import frontier

HOME=Path(__file__).parent


def load(name):
    return json.loads((HOME/name).read_text())


def replay(data,conf,method,size,settings):
    # Capture the validation-selected model on its first test call. No model or trainer mutation.
    seed=settings["seed"]
    options=op.OPTIONS
    arms=load("replication.json")
    assert [method,size] in arms["arms"] and seed in arms["seeds"]
    dense=method=="dense82"
    trainer=tr.experiment if dense else op.fit
    if dense:
        conf=dict(conf,initial_units=load("crossdomain.json")["matched_dense_initial_units"])
    evaluator=trainer.__globals__["evaluate"]
    ntest=len(tr.blocks(data[slice(*conf["test"])],conf))
    saved={}
    def evaluate(weights,rows,*args):
        if len(rows)==ntest and "weights" not in saved:
            saved["weights"]=weights
        return evaluator(weights,rows,*args)
    def assign(rows,programs,*args):
        if len(rows)==ntest and "programs" not in saved:
            saved["programs"]=list(programs)
        return op.assign(rows,programs,*args)
    copied=FunctionType(trainer.__code__,dict(trainer.__globals__,evaluate=evaluate,assign=assign),
                        trainer.__name__,trainer.__defaults__,trainer.__closure__)
    run=copied(data,size,seed,"dense",conf) if dense else copied(data,size,seed,method,conf,options)
    reference,=[row for row in (json.loads(line) for line in (HOME/"replicate_shakespeare.jsonl").read_text().splitlines())
                if row["method"]==method and row["size"]==size and row["seed"]==seed]
    for key in ("params","best_epoch","test_targets"):
        assert run[key]==reference[key]
    for key in ("bits","validation_bits"):
        assert abs(run[key]-reference[key])<=settings["replay_tolerance"]
    result=dict(method=method,targets=size,seed=seed,epoch=run["best_epoch"],params=run["params"],
                test_targets=run["test_targets"],replay_bits=run["bits"],reference_bits=reference["bits"],
                validation_bits=run["validation_bits"],reference_validation=reference["validation_bits"])
    if not dense:
        assert len(saved["programs"])==len(conf["after_epochs"])
        for recorded,fresh in zip(reference["growth"],run["growth"],strict=True):
            assert all(fresh[key]==value for key,value in recorded.items() if key!="seconds")
    return saved["weights"],saved.get("programs",[]),result


def unpack(program):
    columns,members,jump,labels=program
    return tuple((int(col),int.from_bytes(mask.tobytes(),"little"),int(target),int(label))
                 for col,mask,target,label in zip(columns,members,jump,labels,strict=True))


def walk(tree,inputs):
    node=0
    while True:
        col,mask,target,leaf=tree[node]
        if leaf>=0:
            return leaf
        node=target+1-((mask>>inputs[col])&1)


class Online:
    def __init__(self,weights,programs,conf):
        self.weights=weights
        self.trees=tuple(map(unpack,programs))
        self.length=conf["context"]
        self.heads=conf["heads"]
        self.epsilon=conf["norm_epsilon"]
        self.channels=conf["width"]//self.heads
        self.history=op.OPTIONS["history"]
        self.leaves=op.OPTIONS["leaves"]
        self.keys=np.empty((self.heads,self.length,self.channels),np.float32)
        self.values=np.empty_like(self.keys)
        self.reset()

    def reset(self):
        self.position=0
        self.window=[0]*self.history
        self.labels=()

    def step(self,word):
        # Only this byte and the state of earlier calls are visible.
        pos=self.position
        if pos==0 and self.trees:
            self.window=[0]*self.history
        weights=self.weights
        state=weights["token"][word]+weights["position"][pos]
        current=tr.norm(state,self.epsilon)[0]
        query,key,value=(current@weights["qkv"]).reshape(3,self.heads,self.channels)
        self.keys[:,pos]=key
        self.values[:,pos]=value
        end=pos+1
        scores=(query[:,None,:]@self.keys[:,:end].swapaxes(1,2))*self.channels**-.5
        distribution=tr.softmax(scores)
        message=(distribution@self.values[:,:end]).reshape(-1)
        residual=state+message@weights["mix"]
        hidden=tr.norm(residual,self.epsilon)[0]
        activated=tr.activate(hidden@weights["expand"]+weights["offset"])[0]
        output=residual+activated@weights["write"]
        if self.trees:
            self.window=self.window[1:]+[int(word)]
            available=self.window.copy()
            slots=[]
            for index,tree in enumerate(self.trees):
                label=walk(tree,available)
                available.append(label)
                slots.append(label+index*self.leaves)
            self.labels=tuple(slots)
            effect=weights["effects"][slots[0]]
            for slot in slots[1:]:
                effect=effect+weights["effects"][slot]
            output=output+effect*(1+np.tanh(hidden*weights["coupling"]))
        self.position=end%self.length
        return tr.softmax(tr.norm(output,self.epsilon)[0]@weights["decode"])


def validate(runner,programs,test,conf,settings):
    # Test the sequential path first. Full-block labels and probabilities are computed afterwards.
    runner.reset()
    sequential=[]
    actual=[]
    for word in test[:-1]:
        sequential.append(runner.step(word))
        actual.append(runner.labels)
    sequential=np.stack(sequential)
    blocks=tr.blocks(test,conf)
    labels=op.assign(blocks,programs,"checked",op.OPTIONS)
    if labels is not None:
        assert np.array_equal(np.array(actual),labels.reshape(len(actual),-1))
    full=tr.network(runner.weights,blocks,conf,"predict",labels)
    difference=float(abs(sequential-full).max())
    assert difference<settings["probability_tolerance"]
    targets=test[1:]
    bits=float(-np.log2(sequential[np.arange(len(targets)),targets]).mean(dtype=np.float64))
    return dict(max_probability_delta=difference,prefix_bits=bits,
                equal_argmax=int((sequential.argmax(1)==full.argmax(1)).sum()),
                complete_route_matches=len(actual) if labels is not None else None,
                key_value_bytes=runner.keys.nbytes+runner.values.nbytes)


def measure(runner,words,warmup):
    runner.reset()
    for word in words[:warmup]:
        runner.step(word)
    runner.reset()
    timings=np.empty(len(words),dtype=np.int64)
    cpu=process_time_ns()
    for index,word in enumerate(words):
        start=perf_counter_ns()
        runner.step(word)
        timings[index]=perf_counter_ns()-start
    return timings,(process_time_ns()-cpu)/len(words)/1000


def main():
    cfg=load("incremental_decode_settings.json")
    dataset=cfg["dataset"]
    assert dataset=="shakespeare"
    spec=load("replication.json")["windows"][dataset]
    start=spec["start"]
    conf=dict(tr.CONFIG,vocabulary=128,validation=[value-start for value in spec["validation"]],
              test=[value-start for value in spec["test"]])
    raw=Path("input.txt").read_bytes()
    assert sha256(raw).hexdigest()==conf["sha256"]
    data=np.frombuffer(raw,dtype=np.uint8)[start:]
    first=conf["test"][0]
    amount=cfg["positions"]
    assert amount%conf["context"]==0 and amount+1<=conf["test"][1]-first
    test=data[first:first+amount+1]
    frontier.compile_kernel(conf["width"])
    runners={}
    report={}
    for method,size in cfg["arms"]:
        model,programs,row=replay(data,conf,method,size,cfg)
        runner=Online(model,programs,conf)
        row.update(validate(runner,programs,test,conf,cfg))
        runners[method]=runner
        report[method]=row
    timings={name:[] for name in runners}
    cpu={name:[] for name in runners}
    order=list(runners)
    for _ in range(cfg["repetitions"]):
        for name in order:
            latency,cost=measure(runners[name],test[:-1],cfg["warmup"])
            timings[name].append(latency/1000.)
            cpu[name].append(cost)
        order.reverse()
    for name,row in report.items():
        times=np.concatenate(timings[name])
        row.update(median_us=float(np.median(times)),p95_us=float(np.percentile(times,95)),
                   round_medians_us=[float(np.median(batch)) for batch in timings[name]],
                   median_cpu_us_per_position=float(np.median(cpu[name])))
    print(json.dumps(dict(start=first+start,positions=amount,repetitions=cfg["repetitions"],
                          context=conf["context"],results=report,
                          latency_ratio=report["checked"]["median_us"]/report["dense82"]["median_us"]),indent=2))


if __name__=="__main__":
    with threadpool_limits(limits=1):
        main()
