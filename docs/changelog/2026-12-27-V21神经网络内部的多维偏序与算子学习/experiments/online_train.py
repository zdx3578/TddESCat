"""Follow-up on a different training passage, new seeds and different test intervals."""
import json, sys
from time import perf_counter
from threadpoolctl import threadpool_limits
import numpy as np
import crossdomain as cross
import neural_train as table
import transformer_train as tr
import operator_train as op
import frontier


def main(domain):
    spec=table.read("online_settings.json")
    windows=spec['windows'][domain]
    start=windows["start"]
    raw=table.corpus(domain,table.read("induction_settings.json"))
    conf=dict(tr.CONFIG,vocabulary=(128 if domain=="shakespeare" else 256),
              validation=[index-start for index in windows["validation"]],
              test=[index-start for index in windows["test"]])
    data=raw[start:]
    assert data.max()<conf['vocabulary'] and 0 not in data
    assert max(pair[1] for pair in spec["arms"])+1<=conf["validation"][0]<conf["validation"][1]<=conf["test"][0]<conf["test"][1]<=len(data)
    settings=table.read("crossdomain.json")
    begin=perf_counter()
    frontier.compile_kernel(conf['width'])
    build=perf_counter()-begin
    for seed in spec["seeds"]:
        for choice in np.random.default_rng(seed+start).permutation(len(spec["arms"])):
            method,size=spec["arms"][choice]
            if method=="online":
                result=cross.timed(op.fit,(data,size,seed,method,conf,op.OPTIONS),conf["test_repeats"])
                result.update(dataset=domain,payload_bytes=4*result["params"]+result["routing_bytes"])
            else:
                result=cross.run(domain,data,method,seed,dict(settings,targets=size),conf)
            assert abs(result["payload_bytes"]-4*(conf["vocabulary"]*64+10450))<=18
            if method=="online":
                assert result["captured"]==2*size
            result.update(compile_seconds=build,source_start=start)
            print(json.dumps(result,separators=(",",":")),flush=True)


if __name__=="__main__":
    with threadpool_limits(limits=1):
        main(sys.argv[1])
