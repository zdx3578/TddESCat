"""离线对照。输入为历史 evidence 目录。只使用实际命令、公开前缀与公开回执。"""
from collections import Counter, defaultdict
import json
from pathlib import Path
from hashlib import sha256
import sys
from purpose_check import changes, check, open_rows, stamp


def tracks(prior, grid):
    if len(prior)<3:
        return frozenset()
    def unique(delta):
        grouped=defaultdict(list)
        for x,y,start,end in delta:
            grouped[start,end].append((x,y))
        return {k:v[0] for k,v in grouped.items() if len(v)==1}
    first,middle,last=map(unique,prior[-3:])
    guesses=defaultdict(set)
    for key in first.keys() & middle.keys() & last.keys():
        velocity=tuple(a-b for a,b in zip(last[key],middle[key]))
        if velocity==(0,0) or velocity!=tuple(a-b for a,b in zip(middle[key],first[key])):
            continue
        x,y=tuple(a+b for a,b in zip(last[key],velocity))
        if 0<=y<len(grid) and 0<=x<len(grid[y]) and grid[y][x]==key[0]:
            guesses[x,y].add(key)
    return frozenset((*point,*next(iter(labels))) for point,labels in guesses.items() if len(labels)==1)


def valid(delta,grid):
    return frozenset(edit for edit in delta if grid[edit[1]][edit[0]]==edit[2])


def combined(residual,step):
    fixed={item[:2] for item in residual}
    return residual | {item for item in step if item[:2] not in fixed}


def replay(public):
    meta=json.loads((public/"summary.json").read_bytes())
    check(meta['complete'] and len(meta['captures'])==25,"coverage")
    totals=Counter()
    edits=[]
    by_game={}
    by_action=defaultdict(Counter)
    for game,digest in sorted(meta['captures'].items()):
        stats=Counter()
        stream=open_rows(public/"public"/(game+".jsonl.gz"),digest)
        previous=None
        history=[]
        table={}
        for issue in stream:
            if issue["kind"]=="reset":
                previous=next(stream)["value"]
                check(next(stream)["kind"]=="settlement","reset")
                history.clear()
                table.clear()
                continue
            check(issue["kind"]=="dispatch","dispatch")
            command=tuple(issue["value"]["action"])
            grid=previous["frame"][-1]
            check(issue["value"]["input"]==sha256(bytes(v for row in grid for v in row)).hexdigest(),"frame")
            # 两侧都从最近同一完整命令读取，只在当前前色仍匹配时复制旧写入。
            raw,residual=table.get(command,(frozenset(),frozenset()))
            base=valid(raw,grid)
            projected=tracks(history,grid)
            simple=combined(base,projected)
            factored=combined(valid(residual,grid),projected)
            saved=issue["value"]["decision"]
            check(list(command)==saved["command"],"different command")
            composed=frozenset(map(tuple,saved["composed"]))
            check(len(composed)==len(saved["composed"]),"duplicate")
            augmented=combined(composed,projected)
            # 到这里两侧都已冻结。之后只用回执结算与学习下一步。
            receipt=next(stream)
            settle=next(stream)
            check(receipt["kind"]=="receipt" and settle["kind"]=="settlement","chronology")
            result=receipt["value"]
            before=previous
            previous=result
            stats["actions"]+=1
            if (command[0]==7 or result["full_reset"] or result["state"]!="NOT_FINISHED"
                  or before["levels_completed"]!=result["levels_completed"]):
                table.clear()
                history.clear()
                continue
            actual=changes(grid,result["frame"][-1])
            data=Counter(continuous=1,nonempty=int(bool(actual)),writes=len(actual),
                         repeated=int(command in table),track_steps=int(bool(projected)),
                         track_guesses=len(projected),track_hits=len(projected & actual),
                         different=int(base!=factored),gain=int(base!=actual and factored==actual),
                         loss=int(base==actual and factored!=actual),
                         extra_wrong=len((factored-base)-actual),lost_correct=len((base-factored)&actual),
                         extra_correct=len((factored-base)&actual),removed_wrong=len((base-factored)-actual))
            data.update(dict(
                separate_diff=int(simple!=factored),
                retained=len(composed & projected), already_claimed=len(projected)-len(augmented-composed),
                strong_new_hits=len((augmented-composed)&actual),
                strong_new_wrong=len((augmented-composed)-actual),
                strong_gain=int(augmented==actual and composed!=actual),
                strong_loss=int(augmented!=actual and composed==actual)))
            for name,predicted in [("composed",composed),("augmented",augmented),("last",base),("add_only",simple),("factor",factored)]:
                data[name+"_exact"]+=int(predicted==actual)
                data[name+"_exact_nonempty"]+=int(bool(actual) and predicted==actual)
                data[name+"_hits"]+=len(predicted&actual)
                data[name+"_writes"]+=len(predicted)
                data[name+"_false_alarm"]+=int(not actual and bool(predicted))
            if composed!=augmented:
                edits.append(dict(game=game,step=issue["number"],command=command,
                    added=sorted(augmented-composed),correct=sorted((augmented-composed)&actual),
                    was_exact=composed==actual,is_exact=augmented==actual,
                    already_missing=len(actual-composed),already_wrong=len(composed-actual)))
            stats.update(data)
            by_action[str(command[0])].update(data)
            history.append(actual)
            table[command]=(actual,actual-projected)
        check(stats["actions"]==50,"short game")
        totals.update(stats)
        by_game[game]=stats
    return dict(totals=totals,changes=edits,by_game=by_game,by_action=by_action)


def repeat_branch(root):
    # 独立机制检验。用第一幅完整分叉中的共同项和原公开历史验证当前预测。
    public=root/"final"
    closure=root/"closure-final"
    first,next_case=json.loads((closure/"summary.json").read_bytes())["observations"]
    name=first["game"]
    stream=open_rows(public/"public"/(name+".jsonl.gz"),json.loads((public/"summary.json").read_bytes())["captures"][name])
    history=[]
    screens={}
    projections={}
    prior=None
    for issue in stream:
        if issue["kind"]=="dispatch":
            if issue["number"] in (first["step"],next_case["step"]):
                screens[issue["number"]]=prior
                projections[issue["number"]]=tracks(history,prior)
            if issue["number"]==next_case["step"]:
                break
        current=next(stream)["value"]["frame"][-1]
        check(next(stream)["kind"]=="settlement","step")
        if prior is not None:
            history.append(changes(prior,current))
        prior=current
    def evaluate(case):
        records=open_rows(closure/case["archive"],case["sha256"])
        results={}
        for trial in case["evidence"]:
            for _ in range(trial["prefix_receipts"]):
                check(next(records)["kind"]=="prefix","prefix")
            act=next(records)["value"]["command"]
            value=next(records)["value"]["value"]
            check(stamp(value)==trial["receipt_sha256"] and act==[6,*trial["site"]],"incorrect branch")
            results[tuple(act)]=changes(screens[case["step"]],value["frame"][-1])
        return results
    earlier=evaluate(first)
    shared=frozenset.intersection(*earlier.values())
    expected=projections[next_case["step"]]
    check(shared==projections[first["step"]],"not a recurring component")
    grid=screens[next_case["step"]]
    frozen={cmd:[delta,valid(delta,grid),combined(valid(delta-shared,grid),expected)]
            for cmd,delta in earlier.items()}
    later=evaluate(next_case)
    check(later.keys()<=frozen.keys(),"unseen command")
    return dict(arms=len(later),prior_shared=sorted(shared),next_frozen=sorted(expected),
                exact_by_method=[sum(frozen[cmd][index]==actual for cmd,actual in later.items())
                                 for index in range(3)])


if __name__=="__main__":
    folder=Path(sys.argv[1])
    print(json.dumps(dict(repeated=repeat_branch(folder),historical=replay(folder/"final")),
                     indent=2,sort_keys=True))
