"""Compare reusing gradients with reevaluating them and with the larger dense control."""
from statistics import mean
import json
from milestone_report import load,read,group,comparison,summary


def report():
    config=read('online_settings.json')
    runs=load('online_*.jsonl',80)
    current=group(runs,['dataset','method','size'],config['seeds'])
    past=group(load('replicate_*.jsonl',80),['dataset','method','size'],config['seeds'])
    results={}
    for domain in config['windows']:
        original=current[domain,"checked",49152]
        baseline=current[domain,"dense82",65536]
        summaries={}
        for method,amount in config["arms"]:
            rows=current[domain,method,amount]
            for index,row in enumerate(rows):
                assert abs(row['payload_bytes']-baseline[index]['payload_bytes'])<=18
                if method!='online':
                    assert abs(row['bits']-past[domain,method,amount][index]['bits'])<1.e-6
                else:
                    assert row['captured']==2*amount
                    assert max(trace["functional_error"]for trace in row["growth"])<1e-6
                    assert row['growth'][1]['relation']['incomparable']
            outcome=summary(rows)
            outcome["vs_reference"]=comparison(rows,baseline)
            outcome["vs_replay"]=comparison(rows,original)
            outcome["fit_ratio"]=mean(x['cpu_fit_seconds'] for x in rows)/mean(x['cpu_fit_seconds'] for x in baseline)
            outcome["score_ratio"]=mean(x['cpu_score_seconds'] for x in rows)/mean(x['cpu_score_seconds'] for x in baseline)
            outcome["compile_seconds"]=mean(row["compile_seconds"] for row in rows)
            summaries[method+"_"+str(amount)]=outcome
        results[domain]=summaries
    return results


if __name__=='__main__':
    print(json.dumps(report(),indent=2))
