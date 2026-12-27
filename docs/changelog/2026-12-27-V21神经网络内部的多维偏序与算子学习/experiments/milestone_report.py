"""Independent audit of all directional comparisons. Standard library, no training or corpus required."""
import json
import statistics
from pathlib import Path

home=Path(__file__).parent
mean=statistics.mean
median=statistics.median


def read(name):
    return json.loads((home/name).read_text())


def load(pattern,count):
    entries=[json.loads(line) for path in sorted(home.glob(pattern)) for line in path.read_text().splitlines()]
    assert len(entries)==count,(pattern,len(entries))
    return entries


def group(entries,fields,seeds):
    groups={}
    for row in entries:
        key=tuple(row[field] for field in fields)
        members=groups.setdefault(key,{})
        assert row["seed"] in seeds and row["seed"] not in members
        members[row["seed"]]=row
    assert all(set(rows)==set(seeds) for rows in groups.values())
    return {key:[members[seed] for seed in seeds] for key,members in groups.items()}


def comparison(candidate,reference):
    assert [x['seed'] for x in candidate]==[x['seed'] for x in reference]
    changes=[left["bits"]-right["bits"] for left,right in zip(candidate,reference)]
    key="test_sections" if "test_sections" in candidate[0] else "blocks"
    def avg_blocks(rows):
        return [mean(row[key][pos] for row in rows) for pos in range(20)]
    wins=sum(x<y for x,y in zip(avg_blocks(candidate),avg_blocks(reference)))
    return dict(mean_delta=mean(changes),seed_deltas=changes,wins=sum(value<0 for value in changes),blocks= wins)


def summary(rows):
    keys=["bits","validation_bits","cpu_fit_seconds","cpu_score_seconds","fit_seconds","score_seconds",
          "routing_bytes","cpu_seconds","train_seconds","infer_us","decoder_training_rows","disabled"]
    means={key:mean(row[key] for row in rows) for key in keys if key in rows[0]}
    means["bits_by_seed"]=[row['bits'] for row in rows]
    return means


def compare_curves(pattern,count,replication):
    rows=load(pattern,count)
    spec=read('replication.json' if replication else 'domain_compare.json')
    seeds=spec['seeds']
    groups=group(rows,['dataset','method','size'],seeds)
    conditions=spec['arms' if replication else 'runs']
    names=spec['windows' if replication else 'domains']
    assert set(groups)=={(name,method,size) for name in names for method,size in conditions}
    result={}
    for domain in names:
        candidate=groups[domain,'checked',49152]
        reference=groups[domain,'dense82',65536]
        assert all(a['payload_bytes']+18==b['payload_bytes'] for a,b in zip(candidate,reference))
        for method,size in conditions:
            group_rows=groups[domain,method,size]
            for row,standard in zip(group_rows,reference):
                assert row['test_targets']==standard['test_targets']
                assert row['best_epoch']>=3 and len(row["epochs"])==5
                if method!='dense82':
                    assert len(row['growth'])==2 and max(event['functional_error'] for event in row['growth'])<1.e-6
                    assert row['growth'][1]['relation']['incomparable']
        q=mean(row['bits']for row in candidate)<mean(row['bits']for row in reference)
        speed=mean(row['cpu_fit_seconds'] for row in candidate)/mean(row['cpu_fit_seconds']for row in reference)
        inference=mean(row['cpu_score_seconds']for row in candidate)/mean(row['cpu_score_seconds']for row in reference)
        record=dict(values={method+"_"+str(size):summary(groups[domain,method,size]) for method,size in conditions},
                    reduced_vs_full=comparison(candidate,reference),fit_ratio=speed,score_ratio=inference,
                    both=q and speed<1,compile_seconds=mean(row['compile_seconds']for row in candidate),
                    later_reads=sum(row["growth"][1]["split_columns"][-1] for row in candidate),
                    later_runs=sum(row["growth"][1]["split_columns"][-1]>0 for row in candidate),
                    multi_value=sum(event["multi_value_splits"] for row in candidate for event in row["growth"]))
        if replication:
            control=groups[domain,'shuffled',49152]
            assert all(row["epochs"][0]["valid"]==other["epochs"][0]["valid"] for row,other in zip(candidate,control))
            record['vs_control']=comparison(candidate,control)
            record['equal_data']=comparison(candidate,groups[domain,'dense82',49152])
        else:
            record['equal_data']=comparison(groups[domain,'checked',65536],reference)
        result[domain]=record
    return result


def main():
    seeds=read("induction_settings.json")["seeds"]
    old=load('main_part[0-9].jsonl',144)
    native=load('fast_part[0-9].jsonl',108)
    neural=group(old+native,['dataset','size','method'],seeds)
    small=group(load("joins[0-9].jsonl",36),['size','method'],seeds)
    same=group(load('paired_part[0-9].jsonl',24)+load("half_control.jsonl",12),['dataset','size','method'],seeds)
    extra=group(load("dense_control.jsonl",18),['size','final_width'],seeds)
    deleted=group(load("contraction[0-9].jsonl",9),['size'],seeds)
    comparisons={}
    for (domain,size,method),items in neural.items():
        assert all(row['parameters']==80128 for row in items)
        baseline=neural[domain,size,'raw']
        assert all(left['valid'][:2]==right['valid'][:2] for left,right in zip(items,baseline))
        comparisons.setdefault(domain,{}).setdefault(size,{})[method]=dict(summary(items),vs_raw=comparison(items,baseline))
    merged={}
    for (size,method),entries in small.items():
        assert all(item["params"]==17472 for item in entries)
        assert all(row['epochs'][0]['valid']==base['epochs'][0]['valid'] for row,base in zip(entries,small[size,'literal']))
        result=summary(entries)
        if method!="literal":
            assert all(row['growth'][1]['relation']['incomparable'] for row in entries)
            result.update(reused_splits=sum(row['growth'][1]['split_columns'][-1] for row in entries),
                          joint_inputs=[row["growth"][1]["relation"]["joint"] for row in entries])
        merged.setdefault(size,{})[method]=result
    challenge={}
    for domain in comparisons:
        full=same[domain,262144,"raw"]
        short=same[domain,131072,"quick"]
        control=same[domain,131072,"raw"]
        assert all(row['examples_seen']==524288 for row in short)
        challenge[domain]=dict(reference=summary(full),trial=summary(short),control=summary(control),
                              vs_full=comparison(short,full),vs_half=comparison(short,control),
                              cpu_ratio=mean(row['cpu_seconds'] for row in short)/mean(row['cpu_seconds'] for row in full),
                              compilation_wall=mean(row["compile_seconds"] for row in short))
    contraction={}
    for (size,),rows in deleted.items():
        for item,reference in zip(rows,small[size,'checked']):
            assert abs(item['scores']['test']['original']-reference['bits'])<1e-6
            assert item['revised_valid']<=item['initial_valid']+1e-6
            for scores in item['scores'].values():
                assert scores['left_witness'] is not None and scores['right_witness'] is not None
            assert sum(x['contract']for x in item['changes'])==64-sum(item['retained'])
        result=dict(candidates=sum(len(item['changes']) for item in rows),removed=sum(64-sum(item["retained"]) for item in rows))
        for stage in ['test','additional']:
            result[stage]={key:mean(row['scores'][stage][key] for row in rows) for key in ['original','compressed','unique_operators']}
        contraction[size]=result
    return dict(neural=comparisons,half=challenge,transformer=merged,
                dense={str(size)+"_"+str(width):summary(rows) for (size,width),rows in extra.items()},
                contraction=contraction,exploratory=compare_curves("domain_compare[0-9].jsonl",60,False),
                replication=compare_curves("replicate_*.jsonl",80,True))


if __name__=="__main__":
    print(json.dumps(main(),indent=2,allow_nan=False))
