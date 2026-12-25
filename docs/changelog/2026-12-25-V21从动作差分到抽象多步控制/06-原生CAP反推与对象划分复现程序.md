# 原生 CAP 反推与对象划分复现程序

台北时间 2026 年 12 月 25 日星期五。[实验证据与解释](05-从重合目标反推动作与保持条件的实证.md)和[统一实施计划](02-给本地Codex的实现与闭环验收.md)使用同一组输入。这里完整保留本次分析代码。研究用程序独立于正式求解器，只验证已经选定的两段历史和实际命令，不写入新的游戏规则。

## 输入与执行

1. 在实验源码 [d9dc5d40](https://github.com/zdx3578/TddESCat/commit/d9dc5d40017571ed5f2385db65782d1c6c820b5e) 根目录原生运行。沿用[第 03 篇](03-单例核验与复现程序.md)的官方公开包、Python 依赖与提取方法，准备 `/tmp/orbit-analysis/proof.py`。把[第 04 篇](04-由共同变化直接恢复作用关系.md)的 `discover.py` 放在同一目录。本次使用其中的历史读数与共同作用发现函数，没有调用原来从起点出发的规划函数。
2. 准备 GAP 4.16.1，CAP 2026.12-24 和 FinSetsForCAP 2026.12-05。原生包根目录和安装根目录之间用 GAP 的目录分隔符连接，遵守项目已有的 [v21_local_run.toml](https://github.com/zdx3578/TddESCat/blob/d9dc5d40017571ed5f2385db65782d1c6c820b5e/config/v21_local_run.toml) 路径约定。下列命令中的路径只需对应本机安装。研究入口不启动 Julia、Rust 或虚拟化环境。
3. 将本篇另存为 `/tmp/reach-note.md`。以下按文件名提取四个源文件。输出目录须尚未存在，以免覆盖原始回执。第一个程序共用两个学习截止步，第 4 步和第 36 步。第二个程序只读前次开局前写入的模型，选第 7 步对应的第二关初始画面作干预起点。第三个程序完全离线，直接使用归档也能执行，无需安装游戏或 GAP。

```bash
python3 - <<'PY'
from pathlib import Path
note=Path("/tmp/reach-note.md").read_text(encoding="utf-8")
directory=Path("/tmp/orbit-analysis")
for name in ["inverse.g","arrivals.py","held.py","closure.py"]:
    section=note.split("\n### "+name+"\n\n",1)[1]
    source=section.split("\n",1)[1].split("\n"+chr(96)*3,1)[0]
    (directory/name).write_text(source+"\n",encoding="utf-8")
PY
python3 -B /tmp/orbit-analysis/arrivals.py docs/changelog/2026-12-25-V21动作差分预测与连续控制/evidence/joint/live/lp85-305b61c3.jsonl.gz /tmp/orbit-analysis/arrivals --gap /path/to/gap --gap-root '/path/to/package-root;/path/to/gap-installation' --bundle /path/to/arc_agi3_public25_bundle --prefixes 4 36
python3 -B /tmp/orbit-analysis/held.py docs/changelog/2026-12-25-V21动作差分预测与连续控制/evidence/joint/live/lp85-305b61c3.jsonl.gz /tmp/orbit-analysis/arrivals/trials.jsonl.gz /tmp/orbit-analysis/held --bundle /path/to/arc_agi3_public25_bundle --anchor 7
python3 -B /tmp/orbit-analysis/closure.py /tmp/orbit-analysis/arrivals/trials.jsonl.gz /tmp/orbit-analysis/held/probes.jsonl.gz
```

## 读数怎样关联

- [反推原始记录](evidence/arrivals/trials.jsonl.gz)首行 `commit` 在开局前保存全部模型和待执行路径。`states` 是同色占位的排序集合，`table` 给出每个状态按各命令到达的后继编号，`layers` 按联合目标、各单目标和各保持问题记录反推距离，`starts` 记录实际采用的起点。`plans` 逐一冻结预测。后续 `receipt` 带试次、步号、公开状态和全部画面，`done` 汇总结算。完整前缀引用原始历史，重放回执逐个比对。[摘要](evidence/arrivals/summary.json)只省略重复图像和中间结算。
- [占位干预原始记录](evidence/held/probes.jsonl.gz)首行记录上份承诺行的摘要。本批在新会话中分别到达相同前态，变更一条命令。`cut` 是到该分叉前已经执行的命令数，`remaining` 是原生 CAP 在限定保持状态中的距离。`sample` 保存每份不同的完整公开回执，`occurrence` 按试次和步序引用它，相同内容不合并发生次数。`step` 从 1 开始。`done` 保存实际保持、移动和进度。[摘要](evidence/held/summary.json)报告可比较状态数和实发次数。
- [闭合复算](evidence/held/closure.json)的 `partition_sizes` 记录从一个继续状态类开始的逐轮分类数，`quotient` 给出每一类的成员、还需动作数和命令后继。`lost` 与 `complete` 分别表示丢失当前目标、双目标完成。`remaining` 按距离统计每类可达性。`common` 是满足保持并缩短最短距离的干预共有的属性，`extent` 是这些干预的数量，`minimal_generators` 是同一外延的最小属性组合。几项属性含义和结论范围见第 05 篇。`alternatives` 是宽松判据多选的四对状态及命令编号。
- 模型状态、槽、命令和试次编号从零开始，传入 GAP 时内部状态编号加一。命令依次含动作号、列和行，页面坐标从零开始。距离为零表示已经达到，负一仅指本次穷尽的有限模型内不可达。动作返回多张画面时全部保存，首帧用于对应旧画面的槽内承诺，切关后的画面另计。
- 复验时用官方包和原始历史的校验值对齐输入。带实时时间戳的记录文件重新执行后摘要会改变。比较预报、逐帧回执和距离结果。`closure.py` 重建实测图时只借用开局前模型定义的槽位和颜色，接下来从实际画面读取转移后的位置。最后才对照反推距离并用原作用映射生成候选属性。

## 实验实现的边界

这里枚举有限占位和全部最短序列，便于查错。生产中只需按需展开可达读数，保留并列路径的前后继引用。对多解释情形要共用假设并核验观测覆盖。原生程序当前接收确定的有限状态作用。不完整或随历史改变的作用不能直接送入该入口。本次第一关和第二关各入一次，GAP 负责目标交集和各距离层的逆像。历史对应、生成正向候选、实发与独立核验由 Python 负责。

### inverse.g

```gap
# Native CAP inverse images on finite states. External input is integer lists only.
if LoadPackage("FinSetsForCAP",false)<>true then Error("FinSetsForCAP required"); fi;
SetPrintFormattingStatus("*stdout*",false);
GoalNumbers:=function(stream)
    local values;
    values:=List(SplitString(ReadLine(stream),""," \t\n\r"),Int);
    if fail in values then Error("integer input required"); fi;
    return values;
end;
GoalInclusion:=function(domain,indices)
    return MapOfFinSets(FinSet1(Length(indices)),indices,domain);
end;
GoalMeet:=function(domain,left,right)
    local legs,projection,other,result;
    legs:=[GoalInclusion(domain,left),GoalInclusion(domain,right)];
    projection:=ProjectionInFactorOfFiberProduct(legs,1);
    other:=ProjectionInFactorOfFiberProduct(legs,2);
    result:=PreCompose(projection,legs[1]);
    if result<>PreCompose(other,legs[2]) then Error("inconsistent pullback"); fi;
    return Set(AsList(result));
end;
GoalDistances:=function(name,domain,states,operators,target,permitted)
    local mark,truth,frontier,distance,depth,previous,operator,selection,ids,point,queries;
    truth:=MapOfFinSets(domain,List(states,point->2),FinSet1(2));
    distance:=List(states,point->-1);
    frontier:=Intersection(target,permitted);
    depth:=0;
    queries:=0;
    while not IsEmpty(frontier) do
        for point in frontier do distance[point]:=depth; od;
        ids:=List(states,point->1);
        for point in frontier do ids[point]:=2; od;
        mark:=MapOfFinSets(domain,ids,FinSet1(2));
        previous:=[];
        for operator in operators do
            selection:=EmbeddingOfEqualizer([PreCompose(operator,mark),truth]);
            queries:=queries+1;
            UniteSet(previous,Set(AsList(selection)));
        od;
        frontier:=Filtered(Intersection(previous,permitted),point->distance[point]=-1);
        depth:=depth+1;
    od;
    Print(name," ",queries);
    for point in distance do Print(" ",point); od;
    Print("\n");
end;
RunGoal:=function(stream)
    local parameters,domain,states,operators,targets,together,index;
    parameters:=GoalNumbers(stream);
    domain:=FinSet1(parameters[1]);
    states:=[1..parameters[1]];
    operators:=List([1..parameters[2]],index->MapOfFinSets(domain,GoalNumbers(stream),domain));
    targets:=List([1..parameters[3]],index->Set(GoalNumbers(stream)));
    together:=targets[1];
    for index in [2..Length(targets)] do
        together:=GoalMeet(domain,together,targets[index]);
    od;
    GoalDistances("joint",domain,states,operators,together,states);
    for index in [1..Length(targets)] do
        GoalDistances("reach",domain,states,operators,targets[index],states);
        GoalDistances("keep",domain,states,operators,together,targets[index]);
    od;
end;
RunGoal(InputTextUser());
QUIT;
```

### arrivals.py

```python
"""Single-trace finite reachability experiment. Use discover.py from the same appendix."""
from itertools import combinations
from math import gcd
import subprocess
from discover import (discover, prefix, put, issue, require, check_bundle, Arcade, OperationMode,
                      Path, argparse, gzip, json, logging, np, sha256, Counter, deque, public_data)
from v21_adjacent_interventions import replay

def native(args,table,targets):
    lines=[[len(table),len(table[0]),len(targets)]]
    lines.extend([[state+1 for state in column] for column in zip(*table,strict=True)])
    lines.extend([[state+1 for state in sorted(subset)] for subset in targets])
    encoded="".join(" ".join(map(str,row))+"\n" for row in lines)
    program=Path(__file__).with_name("inverse.g")
    run=subprocess.run([args.gap,"-l",args.gap_root,"-b","-q","-r","-A","--quitonbreak",
                        "--alwaystrace",str(program)],input=encoded,check=True,text=True,capture_output=True)
    result=[]
    for line in run.stdout.splitlines():
        tag,queries,*values=line.split()
        result.append(dict(name=tag,queries=int(queries),distances=list(map(int,values))))
    require([row["name"] for row in result]==["joint"]+["reach","keep"]*len(targets),"CAP stream")
    return result

def audit(table,goals,scope,distances):
    # Check every finite and unreachable claim by a forward Bellman identity.
    require(len(table)==len(distances),"state count")
    for state,actions in enumerate(table):
        candidates=[distances[other]+1 for other in actions if distances[other]>=0]
        expected=-1 if state not in scope else 0 if state in goals else min(candidates,default=-1)
        require(distances[state]==expected,"inconsistent distance")

def graph(args,model):
    positions=range(len(model["members"]))
    states=list(combinations(positions,len(model["targets"])))
    number={state:index for index,state in enumerate(states)}
    moves=[law["move"] for law in model["laws"]]
    require(all(sorted(move)==list(positions) for move in moves),"not a permutation")
    table=[[number[tuple(sorted(move[site] for site in state))] for move in moves] for state in states]
    targets=[{index for index,state in enumerate(states) if point in state} for point in model["targets"]]
    joint=set.intersection(*targets)
    layers=native(args,table,targets)
    audit(table,joint,range(len(table)),layers[0]["distances"])
    for rank,subset in enumerate(targets):
        audit(table,subset,range(len(table)),layers[2*rank+1]["distances"])
        audit(table,joint,subset,layers[2*rank+2]["distances"])
    return dict(states=states,table=table,layers=layers,model=model)

def walk(table,start,path):
    chain=[start]
    for command in path:
        chain.append(table[chain[-1]][command])
    return chain

def optimal(table,distances,start):
    if distances[start]==0:
        yield ()
    elif distances[start]>0:
        for choice,after in enumerate(table[start]):
            if distances[after]==distances[start]-1:
                for suffix in optimal(table,distances,after):
                    yield (choice,)+suffix

def forward(table,start,goals,scope):
    seen={start}
    queue=deque([(start,())])
    while queue:
        state,path=queue.popleft()
        if state in goals:
            return len(path)
        for index,other in enumerate(table[state]):
            if other not in seen and other in scope:
                seen.add(other)
                queue.append((other,path+(index,)))
    return -1

def analyze(data,frame):
    table,states,model=data["table"],data["states"],data["model"]
    joint=data["layers"][0]["distances"]
    initial=tuple(index for index,group in enumerate(model["members"])
                  if frame[group[0][1],group[0][0]]==model["color"])
    start=states.index(initial)
    goals={index for index,value in enumerate(joint) if value==0}
    require(forward(table,start,goals,range(len(states)))==joint[start]>0,"distance mismatch")
    paths=list(optimal(table,joint,start))
    cases=[("joint",path) for path in paths]
    facts=[]
    for rank,point in enumerate(model["targets"]):
        single=data["layers"][2*rank+1]["distances"]
        keep=data["layers"][2*rank+2]["distances"]
        subset={index for index,value in enumerate(single) if value==0}
        require(forward(table,start,subset,range(len(states)))==single[start],"first distance")
        # Group earliest paths by exact first-hit state. One witness per such state.
        witnesses={}
        for path in optimal(table,single,start):
            witnesses.setdefault(walk(table,start,path)[-1],path)
        earliest=[]
        for state,path in witnesses.items():
            require(forward(table,state,goals,subset)==keep[state],"guarded distance")
            require(forward(table,state,goals,range(len(states)))==joint[state],"remaining distance")
            earliest.append(dict(state=state,path=path,keep=keep[state],remaining=joint[state],
                                 choices=table[state]))
            if state not in goals:
                escape=next(optimal(table,joint,state))
                cases.append(("first_then_finish",path+escape))
                for choice in range(len(table[state])):
                    cases.append(("one_step_probe",path+(choice,)))
        stable=Counter()
        for path in paths:
            chain=walk(table,start,path)
            last_miss=max((step for step,state in enumerate(chain) if state not in subset),default=-1)
            stable[last_miss+1]+=1
        facts.append(dict(target=point,first=single[start],witnesses=earliest,stable=dict(stable)))
    return dict(start=start,minimum=joint[start],count=len(paths),targets=facts),cases

def freeze(data,frame,start,path):
    model=data["model"]
    members=model["members"]
    sources=list(range(len(members)))
    forecasts=[]
    for choice in path:
        start=data["table"][start][choice]
        law=model["laws"][choice]
        earlier=sources.copy()
        for old,new in enumerate(law["move"]):
            sources[new]=earlier[old]
        values=[int(frame[row,column]) for origin in sources for column,row in members[origin]]
        forecasts.append(dict(command=law["command"],state=start,values=values))
    return forecasts

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("capture",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--bundle",required=True,type=Path)
    parser.add_argument("--gap",required=True)
    parser.add_argument("--gap-root",required=True)
    parser.add_argument("--prefixes",nargs="+",required=True,type=int)
    args=parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=False)
    game=args.capture.name.split(".")[0]
    source=check_bundle(args.bundle.resolve())
    results=[]
    schedules=[]
    totals=Counter()
    for stop in args.prefixes:
        rows=prefix(args.capture,stop)
        data=graph(args,discover(rows))
        model=data["model"]
        require(model["learned_through"]==stop,"cutoff")
        data["starts"]=[]
        for anchor in sorted({model["anchor"],stop}):
            frame=rows[anchor]["images"][-1]
            report,cases=analyze(data,frame)
            data["starts"].append(dict(anchor=anchor,**report))
            for kind,path in cases:
                forecasts=freeze(data,frame,report["start"],path)
                schedules.append((model,rows,dict(stop=stop,anchor=anchor,kind=kind,path=path,
                                                  start=report["start"],forecasts=forecasts)))
        results.append(data)
    log=args.output/"trials.jsonl.gz"
    summaries=[]
    with gzip.open(log,"xb") as stream:
        put(stream,"commit",game=game,source=source,models=results,plans=[item[-1] for item in schedules])
        arcade=Arcade(operation_mode=OperationMode.OFFLINE,environments_dir=str(args.bundle.resolve()/"environment_files"),
                      recordings_dir=str(args.output.resolve()/"sdk"),logger=logging.getLogger("arrival"))
        require(arcade.operation_mode==OperationMode.OFFLINE,"offline")
        for trial,(model,rows,plan) in enumerate(schedules):
            anchor=plan["anchor"]
            before=rows[anchor]["header"]["levels_completed"]
            env,index,mismatch=replay(arcade,game,rows,anchor+1,"prefix",totals)
            require(index==anchor+1 and mismatch is None,"prefix mismatch")
            masks=[point for group in model["members"] for point in group]
            scores=[]
            for step,expected in enumerate(plan["forecasts"],1):
                header,images=issue(env,expected["command"],totals,"test")
                put(stream,"receipt",trial=trial,step=step,header=header,images=images.tolist())
                errors=[sum(int(frame[row,column])!=value for (column,row),value in zip(
                    masks,expected["values"],strict=True)) for frame in images]
                occupied=[site for site,group in enumerate(model["members"])
                          if all(int(images[0,row,column])==model["color"] for column,row in group)]
                scores.append(dict(occupied=occupied,errors=errors,level=header["levels_completed"]))
                if header["levels_completed"]!=before or header["full_reset"] or header["state"]!="NOT_FINISHED":
                    break
            summaries.append(dict(trial=trial,anchor=anchor,kind=plan["kind"],path=plan["path"],before=before,
                                  after=scores[-1]["level"],scores=scores))
        put(stream,"done",counts=totals,summaries=summaries)
    summary=dict(game=game,capture_sha256=sha256(args.capture.read_bytes()).hexdigest(),
                 log_sha256=sha256(log.read_bytes()).hexdigest(),counts=totals,
                 studies=[dict(states=len(data["states"]),starts=data["starts"],
                     queries=sum(layer["queries"] for layer in data["layers"])) for data in results],
                 outcomes=[{key:value for key,value in row.items() if key!="scores"} |
                           dict(issued=len(row["scores"]),first_errors=sum(entry["errors"][0] for entry in row["scores"]),
                           final_window=row["scores"][-1]["errors"]) for row in summaries])
    (args.output/"summary.json").write_text(json.dumps(summary,separators=(",",":"))+"\n")
    print(totals)
if __name__=="__main__":
    main()
```

### held.py

```python
"""All one-occupied-target probes for the two-marker study. Uses only the pretrial commitment."""
from arrivals import (argparse, Path, gzip, json, sha256, freeze, optimal, Counter, check_bundle, put,
                      issue, require, prefix, replay, Arcade, OperationMode, logging)

def choices(data,anchor,frame):
    model=data["model"]
    states,table=data["states"],data["table"]
    start,=[item["start"] for item in data["starts"] if item["anchor"]==anchor]
    targets=model["targets"]
    require(len(targets)==2 and len(states[start])==2,"single-occupied-target study")
    routes={start:()}
    queue=[start]
    for state in queue:
        for choice,after in enumerate(table[state]):
            if after not in routes and data["layers"][0]["distances"][after]>0:
                routes[after]=routes[state]+(choice,)
                queue.append(after)
    plans=[]
    for index,positions in enumerate(states):
        hits=set(positions).intersection(targets)
        if len(hits)!=1:
            continue
        target,=hits
        require(index in routes,"unreachable trial start")
        rank=targets.index(target)
        keep=data["layers"][2*rank+2]["distances"]
        other,=set(positions)-hits
        controls=[choice for choice,law in enumerate(model["laws"])
                  if law["move"][target]==target and law["move"][other]!=other]
        for choice,after in enumerate(table[index]):
            suffix=()
            if keep[index]>0 and keep[after]==keep[index]-1:
                suffix=next(optimal(table,keep,after))
            path=routes[index]+(choice,)+suffix
            plans.append(dict(state=index,target=target,choice=choice,cut=len(routes[index]),
                              remaining=keep[index],control=choice in controls,
                              held=target in states[after],changed=after!=index,
                              forecasts=freeze(data,frame,start,path)))
    return plans

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("capture",type=Path)
    parser.add_argument("commitment",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--bundle",required=True,type=Path)
    parser.add_argument("--anchor",type=int,required=True)
    args=parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=False)
    with gzip.open(args.commitment) as stream:
        line=next(stream)
    record=json.loads(line)
    require(record["kind"]=="commit","prior commitment required")
    anchor=args.anchor
    data,=[study for study in record["models"] if study["model"]["anchor"]==anchor]
    model=data["model"]
    source=check_bundle(args.bundle.resolve())
    require(record["source"]==source,"build mismatch")
    rows=prefix(args.capture,anchor)
    frame=rows[-1]["images"][-1]
    before=rows[-1]["header"]["levels_completed"]
    plans=choices(data,anchor,frame)
    members=model["members"]
    addresses=[point for group in members for point in group]
    totals=Counter()
    outcomes=[]
    prefixes={}
    log=args.output/"probes.jsonl.gz"
    with gzip.open(log,"xb") as stream:
        put(stream,"commit",parent_line_sha256=sha256(line).hexdigest(),anchor=anchor,plans=plans)
        arcade=Arcade(operation_mode=OperationMode.OFFLINE,environments_dir=str(args.bundle.resolve()/"environment_files"),
                      recordings_dir=str(args.output.resolve()/"sdk"),logger=logging.getLogger("probe"))
        require(arcade.operation_mode==OperationMode.OFFLINE,"offline")
        # Deduplicate complete public observations, preserving occurrence order.
        samples={}
        for trial,plan in enumerate(plans):
            env,matched,mismatch=replay(arcade,record["game"],rows,anchor+1,"prefix",totals)
            require(matched==anchor+1 and mismatch is None,"prefix mismatch")
            scores=[]
            fingerprints=[]
            for step,forecast in enumerate(plan["forecasts"]):
                header,images=issue(env,forecast["command"],totals,"test")
                key=(json.dumps(header,sort_keys=True),images.shape,images.tobytes())
                if key not in samples:
                    samples[key]=len(samples)
                    put(stream,"sample",sample=samples[key],header=header,images=images.tolist())
                put(stream,"occurrence",trial=trial,step=step+1,sample=samples[key])
                fingerprints.append(samples[key])
                mismatches=[sum(int(image[row,column])!=value for (column,row),value in zip(
                    addresses,forecast["values"],strict=True)) for image in images]
                occupied=[index for index,group in enumerate(members)
                          if all(int(images[0,row,column])==model["color"] for column,row in group)]
                scores.append(dict(errors=mismatches,occupied=occupied,level=header["levels_completed"]))
                if header["levels_completed"]!=before or header["full_reset"] or header["state"]!="NOT_FINISHED":
                    break
            cut=plan["cut"]
            key=plan["state"]
            same=prefixes.setdefault(key,fingerprints[:cut])==fingerprints[:cut]
            require(same and cut>0 and len(scores)>cut,"not comparable")
            require(scores[cut-1]["occupied"]==data["states"][key],"incorrect starting positions")
            outcomes.append(dict(trial=trial,state=key,choice=plan["choice"],issued=len(scores),
                                 whole_path=len(scores)==len(plan["forecasts"]),
                                 first_errors=sum(step["errors"][0] for step in scores),
                                 held=plan["target"] in scores[cut]["occupied"],
                                 changed=scores[cut]["occupied"]!=scores[cut-1]["occupied"],
                                 sustained=all(plan["target"] in step["occupied"] for step in scores[cut:]),
                                 advance=header["levels_completed"]>before))
        put(stream,"done",counts=totals,outcomes=outcomes)
    comparisons=Counter()
    for plan,observed in zip(plans,outcomes,strict=True):
        comparisons["matched_first_effects"]+=int((plan["held"],plan["changed"])==(observed["held"],observed["changed"]))
        comparisons["first_frame_slot_errors"]+=observed["first_errors"]
        comparisons["completed_plans"]+=int(observed["whole_path"])
        comparisons["advance"]+=int(observed["advance"])
        if observed["held"]:
            category="holds_unchanged" if not observed["changed"] else "direct" if plan["control"] else "replaced"
            comparisons[category]+=1
            comparisons[category+"_advanced"]+=int(observed["advance"] and observed["sustained"])
        else:
            comparisons["lost"]+=1
    counts=Counter()
    for state in prefixes:
        plans_here=[plan for plan in plans if plan["state"]==state]
        counts["possible"]+=int(plans_here[0]["remaining"]>=0)
        counts["rule_matches"]+=int((plans_here[0]["remaining"]>=0)==any(plan["control"] for plan in plans_here))
    summary=dict(capture_sha256=sha256(args.capture.read_bytes()).hexdigest(),log_sha256=sha256(log.read_bytes()).hexdigest(),
                 counts=totals,comparisons=comparisons,states=len(prefixes),evidence=counts,distinct_samples=len(samples))
    (args.output/"summary.json").write_text(json.dumps(summary,indent=2)+"\n")
    print(summary)
if __name__=="__main__":
    main()
```

### closure.py

```python
"""Reconstruct the held-target relation from observed slots. Standard library only."""
from pathlib import Path
from collections import defaultdict,Counter,deque
from itertools import combinations
import gzip, json, sys, hashlib

def check(ok,why):
    if not ok:
        raise ValueError(why)

def main():
    original,tests=map(Path,sys.argv[1:])
    with gzip.open(original) as stream:
        parent=next(stream)
    samples={}
    trials=defaultdict(list)
    with gzip.open(tests) as stream:
        experiment=json.loads(next(stream))
        check(hashlib.sha256(parent).hexdigest()==experiment["parent_line_sha256"],"unbound plan")
        for item in map(json.loads,stream):
            if item["kind"]=="sample":
                samples[item["sample"]]=item
            elif item["kind"]=="occurrence":
                check(len(trials[item["trial"]])+1==item["step"],"ordering")
                trials[item["trial"]].append(item["sample"])
    data,=[study for study in json.loads(parent)["models"] if study["model"]["anchor"]==experiment["anchor"]]
    model=data["model"]
    states=data["states"]
    targets=set(model["targets"])
    predicted=data["layers"]
    def read(sample):
        image=samples[sample]["images"][0]
        observed=[]
        for site,group in enumerate(model["members"]):
            values={image[row][column] for column,row in group}
            check(len(values)==1,"not uniform")
            if model["color"] in values:
                observed.append(site)
        return states.index(observed)
    edges={}
    prefixes={}
    checks=Counter()
    for trial,plan in enumerate(experiment["plans"]):
        ids=trials[trial]
        for sample,forecast in zip(ids,plan["forecasts"],strict=True):
            actual=samples[sample]
            echo=actual["header"]["action_input"]
            check([echo["id"],echo["data"]["x"],echo["data"]["y"]]==forecast["command"],"command")
            check(read(sample)==forecast["state"],"predicted occupation")
            actual_values=[actual["images"][0][row][column] for group in model["members"] for column,row in group]
            check(actual_values==forecast["values"],"slot mismatch")
            checks["first_frame_member_readings"]+=len(actual_values)
        cut=plan["cut"]
        source=read(ids[cut-1])
        check(prefixes.setdefault(source,ids[:cut])==ids[:cut],"not paired")
        key=(source,plan["choice"])
        check(source==plan["state"] and key not in edges,"conflicting edge")
        edges[key]=read(ids[cut])
        if samples[ids[-1]]["header"]["levels_completed"]>samples[ids[cut-1]]["header"]["levels_completed"]:
            check(all(plan["target"] in states[read(sample)] for sample in ids[cut:]),"unprotected advance")
            checks["protected_advances"]+=1

    finished,=[index for index,state in enumerate(states) if set(state)==targets]
    universe={index for index,state in enumerate(states) if len(targets.intersection(state))==1}
    check(set(edges)==set((state,action) for state in universe for action in range(len(model["laws"]))),"coverage")
    # Derive distances without reading the predicted transition table.
    predecessor=defaultdict(set)
    for (state,choice),after in edges.items():
        held,=targets.intersection(states[state])
        if held in states[after]:
            predecessor[after].add(state)
    distance={finished:0}
    queue=deque([finished])
    while queue:
        after=queue.popleft()
        for state in predecessor[after]:
            if state not in distance:
                distance[state]=1+distance[after]
                queue.append(state)
    for state in universe:
        held,=targets.intersection(states[state])
        rank=model["targets"].index(held)
        check(distance.get(state,-1)==predicted[2*rank+2]["distances"][state],"guarded result")

    # Formal context. Attributes proposed before learning a sufficient conjunction.
    facts={}
    labels=set()
    for key,after in edges.items():
        state,choice=key
        held,=targets.intersection(states[state])
        other,=set(states[state])-{held}
        mapping=model["laws"][choice]["move"]
        readings={"fixed_site":mapping[held]==held,"other_moves":mapping[other]!=other,
                  "still_covered":held in states[after],"occupancy_changes":after!=state}
        facts[key]={name for name,value in readings.items() if value}
        if held in states[after] and after in distance and distance[after]==distance.get(state,-1)-1:
            labels.add(key)
    common=set.intersection(*(facts[key] for key in labels))
    def extent(required):
        return {key for key,attributes in facts.items() if set(required)<=attributes}
    check(extent(common)==labels,"unclosed concept")
    generators=[]
    for size in range(len(common)+1):
        for subset in combinations(sorted(common),size):
            if not any(set(old)<=set(subset) for old in generators) and extent(subset)==labels:
                generators.append(subset)
    # Restricted question: does the command lose the protected goal, finish,
    # or continue with the same goal held? Terminal states have no outgoing actions.
    def transition(state,choice,partition):
        after=edges[(state,choice)]
        fixed,=targets.intersection(states[state])
        if fixed not in states[after]:
            return "lost"
        if after==finished:
            return "complete"
        return partition[after]
    classes={state:0 for state in universe}
    sizes=[1]
    while True:
        representatives={}
        refined={}
        for state in sorted(universe):
            key=(classes[state],tuple(transition(state,command,classes) for command in range(len(model["laws"]))))
            refined[state]=representatives.setdefault(key,len(representatives))
        if len(representatives)==sizes[-1]:
            break
        sizes.append(len(representatives))
        classes=refined
    rows=[]
    for identity in range(sizes[-1]):
        grouped=sorted(state for state in universe if classes[state]==identity)
        steps,={distance.get(state,-1) for state in grouped}
        successors,={tuple(transition(state,command,classes) for command in range(len(model["laws"]))) for state in grouped}
        rows.append(dict(group=identity,members=grouped,steps=steps,transitions=successors))
    progress={state:sum(1 for command in range(len(model["laws"]))
                     if isinstance(transition(state,command,classes),int) and edges[(state,command)]!=state)
              for state in universe-distance.keys()}
    print(json.dumps(dict(partition_sizes=sizes,quotient=rows,nonfinishing_moves=dict(Counter(progress.values())),
             starts=len(universe),observed_edges=len(edges),checks=checks,
             remaining=dict(sorted(Counter(distance.get(state,-1) for state in universe).items())),
             common=sorted(common),extent=len(labels),minimal_generators=generators,
             single={key:len(extent([key])) for key in sorted(common)},
             naive=len(extent(["still_covered","occupancy_changes"])),
             alternatives=sorted([list(key) for key in extent(["still_covered","occupancy_changes"])-labels])),
             indent=2))
if __name__=="__main__":
    main()
```
