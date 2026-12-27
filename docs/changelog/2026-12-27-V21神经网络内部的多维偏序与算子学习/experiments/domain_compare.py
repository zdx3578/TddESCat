"""Paired learning curves, same method and calibration throughout, compiled once per worker."""
import json,sys,time
from pathlib import Path
from threadpoolctl import threadpool_limits
import numpy as np
import neural_train as tables
import crossdomain
import frontier
import transformer_train as tr


def run(part,total):
    suite=tables.read("domain_compare.json")
    standard=tables.read("crossdomain.json")
    config=tables.read("induction_settings.json")
    tick=time.perf_counter()
    frontier.compile_kernel(tr.CONFIG["width"])
    cost=time.perf_counter()-tick
    for index,domain in enumerate(suite["domains"]):
        raw=tables.corpus(domain,config)
        model=tr.CONFIG if domain=="shakespeare" else dict(tr.CONFIG,vocabulary=standard["vocabulary"],**config["intervals"][domain])
        assert max(raw)<model["vocabulary"] and 0 not in raw
        for num,seed in enumerate(suite["seeds"]):
            if (index*len(suite["seeds"])+num)%total!=part:
                continue
            for order in np.random.default_rng(seed+index+1).permutation(len(suite["runs"])):
                method,size=suite["runs"][order]
                assert size+1<min(model["validation"][0],model["test"][0])
                result=crossdomain.run(domain,raw,method,seed,dict(standard,targets=size),model)
                assert abs(result["payload_bytes"]-4*(model["vocabulary"]*64+10450))<=18
                result.update(compile_seconds=cost,worker=part)
                print(json.dumps(result,separators=(",",":")),flush=True)


if __name__=="__main__":
    with threadpool_limits(limits=1):
        run(int(sys.argv[1]),int(sys.argv[2]))
