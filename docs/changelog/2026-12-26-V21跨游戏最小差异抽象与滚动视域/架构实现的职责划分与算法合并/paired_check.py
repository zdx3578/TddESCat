"""重读公开实发流和双路干预。独立校验前缀摘要、最终命令、目标和新读数的交集。"""
from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path
import argparse


def digest(value):
    data = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",",":"),
                      allow_nan=False).encode()
    return sha256(data).hexdigest()


def stream(path):
    with gzip.open(path) as source:
        for line in source:
            yield json.loads(line)


def audit(source,evidence):
    captures = evidence/'relative'
    checks = evidence/'contrast-relative'
    summary = json.loads((captures/'summary.json').read_bytes())
    identity = summary['identity']['implementation']
    assert {item.name:sha256(item.read_bytes()).hexdigest() for item in source.iterdir()
            if item.suffix in ('.jl','.g')} == identity
    result = Counter(sources=len(identity))
    controls = {}
    for file in sorted((captures/'public').glob('*.jsonl.gz')):
        game = file.name.removesuffix('.jsonl.gz')
        result['games'] += 1
        prefix = []
        previous = None
        step = 0
        events = iter(stream(file))
        for issue in events:
            received,settled = next(events),next(events)
            assert received['kind']=='receipt' and settled['kind']=='settlement'
            receipt = received['value']
            if issue['kind'] == 'reset':
                command = [0,-1,-1]
            else:
                step += 1
                assert issue['kind']=='dispatch' and step==issue['number']
                stamp = issue['value']
                decision = stamp['decision']
                command = decision['command']
                assert command == stamp['action'] and previous
                assert stamp['input']==sha256(bytes(pixel for row in previous['frame'][-1] for pixel in row)).hexdigest()
                if decision['lift_decision']:
                    controls[(game,step)] = (prefix.copy(),decision,stamp['input'],digest(receipt))
                if settled['value']['aligned']:
                    new_reads = set(map(tuple, decision['invented']))
                    extras = set(map(tuple, decision['lifted']))
                    output = set(map(tuple, decision['edits']))
                    assert new_reads <= output and extras <= output
                    before,after = previous['frame'][-1],receipt['frame'][-1]
                    truth = {(column,row,old,after[row][column]) for row,line in enumerate(before)
                             for column,old in enumerate(line) if old != after[row][column]}
                    result.update(invented=len(new_reads), invented_correct=len(new_reads & truth),
                                  invented_new=len(new_reads & extras),
                                  invented_claimed_steps=int(bool(new_reads)),
                                  erased_claims_break_exact=int(bool(truth) and output==truth and output-new_reads!=truth),
                                  lifted=len(extras), lifted_correct=len(extras & truth))
            prefix.append((command,digest(receipt)))
            previous = receipt
        assert step==50
        result['commands']+=step
    games,unique_goals,command_pairs = set(),set(),set()
    for file in sorted(checks.glob('*.jsonl.gz')):
        events = iter(stream(file))
        head=next(events)
        assert head['kind']=='pair'
        record=head['value']
        game,step=record['game'],record['step']
        prefix,decision,frame_digest,original=controls.pop((game,step))
        assert record['input']==frame_digest and record['source_receipt']==original
        assert record['selected']==decision['command'] and record['baseline']==decision['base']
        assert record['targets']==decision['lift_targets'] and record['targets']
        goals = set(map(tuple,record['targets']))
        games.add(game)
        unique_goals.add((game,tuple(sorted(goals))))
        command_pairs.add((tuple(record['selected']),tuple(record['baseline'])))
        result['pairs']+=1
        result['targets']+=len(goals)
        result['invented_targets']+=len(goals.intersection(map(tuple,decision['invented'])))
        result['pairs_with_new_targets']+=int(bool(goals.intersection(map(tuple,decision['lifted']))))
        result[decision['route']]+=1
        assert record['selected'] != record['baseline'] and record['varied']==['action']
        for arm in ('selected','baseline'):
            for index,(command,fingerprint) in enumerate(prefix):
                event=next(events)
                assert event['kind']=='prefix'
                assert event['value']==dict(arm=arm,index=index,command=command,equal=True,receipt_sha256=fingerprint)
                result['prefix_receipts']+=1
            issue,received=next(events),next(events)
            assert issue['kind']=='issue' and issue['value']==dict(arm=arm,command=record[arm])
            assert received['kind']=='receipt' and received['value']['arm']==arm
            observed=received['value']['value']
            assert 1<=record[arm][0]<=5 and observed['action_input']==dict(id=record[arm][0],data={})
            if arm=='selected':
                assert digest(observed)==original
            result[arm+'_hits']+=sum(observed['frame'][-1][row][column]==target
                                     for column,row,old,target in goals)
        assert next(events)['kind']=='contrast' and next(events,None) is None
    assert not controls
    result.update(paired_games=len(games), unique_goals=len(unique_goals), command_pairs=len(command_pairs))
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path)
    parser.add_argument('evidence',type=Path)
    options=parser.parse_args()
    if not __debug__:
        raise RuntimeError("验证需要打开 Python 断言")
    print(json.dumps(audit(options.source,options.evidence),indent=2,sort_keys=True))
