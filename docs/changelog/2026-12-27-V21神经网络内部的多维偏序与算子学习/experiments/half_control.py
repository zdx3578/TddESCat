"""Additional raw half-data control for paired_train; use the frozen segmentation."""
import sys,json
from threadpoolctl import threadpool_limits
import numpy as np
import neural_train as learner


def main():
    pairing=learner.read("paired_settings.json")
    config=learner.read(pairing["initial"])
    size=pairing["check_windows"]
    for name,(begin,end) in pairing["measurements"].items():
        data=learner.corpus(name,config)
        left,right=config["intervals"][name]["validation"]
        assert max(size+config["history"],1)<=min(left,begin) and (end<=left or right<=begin)
        val=size+config["history"]
        cut=val+right-left
        rearranged=np.concatenate((data[:val],data[left:right],data[begin:end]))
        options=dict(config,epochs=pairing["check_epochs"],intervals={name:dict(validation=[val,cut],test=[cut,len(rearranged)])})
        for seed in pairing["replicate"]:
            result,_=learner.train(rearranged,name,size,seed,"raw",options)
            print(json.dumps(result),flush=True)


if __name__=="__main__":
    with threadpool_limits(limits=1):
        main()
