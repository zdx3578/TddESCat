"""Fixed half-data, short-training challenge on additional, separate segments."""
from pathlib import Path
from time import perf_counter,process_time
import json,sys
import numpy as np
from threadpoolctl import threadpool_limits
import frontier
import neural_train as learner


def main(index,total):
    pairing=learner.read('paired_settings.json')
    config=learner.read(pairing["initial"])
    start=perf_counter()
    cpu=process_time()
    frontier.compile_kernel(config["width"])
    compile_time=perf_counter()-start
    compile_cpu=process_time()-cpu
    for ordinal,name in enumerate(pairing["measurements"]):
        original=config["intervals"][name]
        begin,end=pairing["measurements"][name]
        assert all(end<=left or begin>=right for left,right in original.values())
        # learner.train expects chronological validation then test. Both are independent of the training prefix.
        data=learner.corpus(name,config)
        left,right=original["validation"]
        assert min(left,begin)>=pairing['reference_windows']+config["history"]
        rearranged=np.concatenate((data[:pairing["reference_windows"]+config["history"]],data[left:right],data[begin:end]))
        val=pairing["reference_windows"]+config["history"]
        cut=val+right-left
        options={**config,'intervals':{name:dict(validation=[val,cut],test=[cut,len(rearranged)])}}
        for which,seed in enumerate(pairing['replicate']):
            if (ordinal*len(pairing["replicate"])+which)%total!=index:
                continue
            for method in np.random.default_rng(seed+ordinal).permutation(pairing["methods"]):
                ref=method=='raw'
                epochs=pairing["reference_epochs" if ref else "check_epochs"]
                size=pairing["reference_windows" if ref else "check_windows"]
                peak=process_time()
                outcome,info=learner.train(rearranged,name,size,seed,str(method),dict(options,epochs=epochs))
                outcome.update(total_process_seconds=process_time()-peak,compile_seconds=compile_time,
                               compile_cpu=compile_cpu,shard=index,examples_seen=size*epochs,
                               decoder_training_rows=sum(outcome['train_unique']))
                print(json.dumps(outcome),flush=True)


if __name__=="__main__":
    with threadpool_limits(limits=1):
        main(int(sys.argv[1]),int(sys.argv[2]))
