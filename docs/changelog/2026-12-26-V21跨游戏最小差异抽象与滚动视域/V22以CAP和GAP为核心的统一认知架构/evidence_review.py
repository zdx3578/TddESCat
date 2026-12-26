"""从归档原件复核两路干预、未发提案和对象实验，离线运行，无网络或环境动作。"""
import argparse
from collections import Counter, defaultdict
import gzip
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path
from subprocess import run
import tomllib


def require(value, reason):
    if not value:
        raise ValueError(reason)


def digest(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",",":"),
                             allow_nan=False).encode()).hexdigest()


def records(path, expected):
    require(sha256(path.read_bytes()).hexdigest() == expected, path.name)
    with gzip.open(path) as stream:
        for line in stream:
            yield json.loads(line)


def changes(before, after):
    return frozenset((column,row,old,after[row][column]) for row,line in enumerate(before)
                     for column, old in enumerate(line) if old != after[row][column])


def groups(values):
    blocks = defaultdict(list)
    for index,value in enumerate(values):
        blocks[value].append(index)
    return list(blocks.values())


def labels(values):
    codes = {}
    return [codes.setdefault(value, len(codes)+1) for value in values]


def summarize(folder, settings):
    live=folder/"final"
    summary=json.loads((live/"summary.json").read_bytes())
    identity=sha256((live/"summary.json").read_bytes()).hexdigest()
    totals=Counter()
    rows={}
    for game,expected in summary["captures"].items():
        events=records(live/"public"/(game+".jsonl.gz"),expected)
        prefix=[]
        step=0
        for issue in events:
            receipt,settlement=next(events),next(events)
            require((receipt["kind"],settlement["kind"])==("receipt","settlement"),"event order")
            result=receipt["value"]
            if issue["kind"]=="reset":
                command=[0,-1,-1]
            else:
                step+=1
                stamp=issue["value"]
                command=stamp["action"]
                require(issue["kind"]=="dispatch" and issue["number"]==step and
                        command==stamp["decision"]["command"],"issue")
                prior=previous["frame"][-1]
                require(stamp["input"]==sha256(bytes(value for line in prior for value in line)).hexdigest(),
                        "prefix")
                decision=stamp["decision"]
                if decision["lift_decision"] or decision["rejected"] or decision["distinctions"]:
                    rows[game,step]=list(prefix),previous,stamp,digest(result)
            prefix.append((command,digest(result)))
            previous=result
        require(step==50,"command count")
        totals.update(games=1,commands=step)
    require(totals["games"]==25,"coverage")
    diagrams=[]
    def arm(events, name, prefix, before, expected, category):
        for index,(command,checksum) in enumerate(prefix):
            item=next(events)
            entry=item["value"]
            require(item["kind"]=="prefix" and entry["equal"] and
                    (entry["arm"],entry["index"],entry["command"],entry["receipt_sha256"])==
                    (name,index,command,checksum),"prefix receipt")
            totals[category+"_prefixes"]+=1
        issue,receipt=next(events),next(events)
        require(issue["kind"]=="issue" and receipt["kind"]=="receipt" and
                issue["value"]==dict(arm=name,command=expected) and receipt["value"]["arm"]==name,"arm")
        output=receipt["value"]["value"]
        action,column,row=expected
        echo={"x":column,"y":row} if action==6 else {}
        require(action in before["available_actions"] and output["action_input"]==dict(id=action,data=echo)
                and output["levels_completed"]==before["levels_completed"] and not output["full_reset"]
                and output["state"]=="NOT_FINISHED","incomparable")
        return output, changes(before["frame"][-1],output["frame"][-1])
    control_rows=[]
    for category,subfolder,field,arms in [
            ("control","contrast-final","pairs",("selected","baseline")),
            ("rejection","withdrawn-final","cases",("proposed","actual"))]:
        path=folder/subfolder
        cases=json.loads((path/"summary.json").read_bytes())
        require(cases["complete"] and cases.get("original_sha256",cases.get("source"))==identity,"source")
        for item in cases[field]:
            key=item["game"],item["step"]
            prefix,before,stamp,expected=rows[key]
            decision=stamp["decision"]
            targets=set(map(tuple,item["targets"]))
            require(bool(targets),"empty targets")
            events=records(path/item["archive"],item.get("archive_sha256",item.get("digest")))
            if category=="control":
                require(next(events)["kind"]=="pair" and item["selected"]==stamp["action"] and
                        item["baseline"]==decision["base"] and item["targets"]==decision["lift_targets"],
                        "unfrozen control")
            else:
                require(item["actual"]==stamp["action"] and any(
                    rejection["proposal"]==item["proposed"] and [entry[1:] for entry in rejection["targets"]]==item["targets"] for rejection in decision["rejected"]),"rejection")
            hits={}
            for name in arms:
                output,edits=arm(events,name,prefix,before,item[name],category)
                require(digest(output)==item["arms"][name]["receipt_sha256"],"arm digest")
                if name in ("actual","selected"):
                    require(digest(output)==expected,"selected replay")
                hits[name]=len(targets & edits)
                totals[name+"_complete"]+=int(targets<=edits)
            if category=="control":
                require(next(events)["kind"]=="contrast","contrast")
                control_rows.append(dict(game=key[0],step=key[1],route=decision["route"],
                    command=item["selected"],baseline_command=item["baseline"],goals=len(targets),**hits))
                totals["controlled_targets"]+=len(targets)
                totals["controlled_hits"]+=hits["selected"]
                totals["exclusive_complete"]+=int(hits["selected"]==len(targets)>hits["baseline"])
            require(next(events,None) is None,"trailing events")
            totals[category+"_pairs"]+=1
    path=folder/"closure-final"
    summary=json.loads((path/"summary.json").read_bytes())
    require(summary["source"]==identity and summary["complete"],"object source")
    observations=[]
    role_tables=[]
    for sample in summary["observations"]:
        prefix,before,stamp,expected=rows[sample["game"],sample["step"]]
        require(any(w["target"]==sample["target"] and w["reading"]==sample["reading"] and
                    w["offset"]==sample["offset"] for w in stamp["decision"]["distinctions"]),"read identity")
        horizontal,vertical=sample["offset"]
        grid=before["frame"][-1]
        members=sorted((column-horizontal,row-vertical) for row,line in enumerate(grid)
                      for column,value in enumerate(line) if value==sample["reading"] and
                      0<=column-horizontal<len(line) and 0<=row-vertical<len(grid))
        # 第二幅先用发前可见成员筛选第一幅的整组，不能用第二幅回执决定发布什么成员。
        retained = [points for points in observations[0]["members"] if set(points)<=set(members)] if observations else []
        if observations:
            require(len(retained)==1,"holdout should have exactly one retained binding")
        events=records(path/sample["archive"],sample["sha256"])
        screen=[]; local=[]; sites=[]
        for trial in sample["evidence"]:
            column,row=trial["site"]
            output,edits=arm(events,f"click-{column}-{row}",prefix,before,[6,column,row],"object")
            require(digest(output)==trial["receipt_sha256"],"branch receipt")
            projection=frozenset(edit for edit in edits if edit[:2] in members)
            require(set(map(tuple,trial["projected"]))==projection,"projection")
            final=output["frame"][-1]
            sites.append((column,row))
            screen.append(edits)
            local.append(tuple(("stay",) if grid[line][position]==final[line][position]
                               else ("write",grid[line][position],final[line][position])
                               for position,line in members))
        require(next(events,None) is None and len(set(sites))==len(sites),"duplicate or unconsumed")
        profiles=list(zip(*local,strict=True))
        blocks=groups(profiles)
        objects=[[members[index] for index in block] for block in blocks]
        require(len(groups(local))==len(sample["projected_classes"]) and
                len(groups(screen))==len(sample["endpoint_classes"]),"classes")
        diagrams.extend([(labels(screen),labels(local)),(labels(local),labels(screen)),
                         (labels([grid[row][column] for column,row in sites]),labels(local)),
                         (labels(profiles),[1]*len(members))])
        witnesses=[]
        for left,right in combinations(range(len(sites)),2):
            if local[left]==local[right] and screen[left]!=screen[right]:
                witnesses.append(dict(commands=[sites[left],sites[right]],
                        screen_difference=sorted(screen[left]^screen[right])))
        table=[]
        binding = retained if observations else objects
        for index,(column,row) in enumerate(sites):
            for points in binding:
                block=[members.index(point) for point in points]
                offsets=[(column-position,row-line) for position,line in points]
                cost=min(abs(horizontal)+abs(vertical) for horizontal,vertical in offsets)
                nearest=tuple(sorted((horizontal,vertical) for horizontal,vertical in offsets
                                     if abs(horizontal)+abs(vertical)==cost))
                response=set(local[index][member] for member in block)
                require(len(response)==1,"member split")
                table.append((nearest,cost,next(iter(response)),points))
        role_tables.append(table)
        diagrams.extend([(labels([item[column] for item in table]),labels([item[2] for item in table]))
                         for column in (0,1)])
        observations.append(dict(game=sample["game"],step=sample["step"],trials=len(sites),
            members=objects, action_sizes=sorted(map(len,groups(local))),
            full_sizes=sorted(map(len,groups(screen))), ambiguous_pairs=len(witnesses),
            first_conflict=witnesses[0] if witnesses else None))
    require(len(role_tables)==2 and [row["trials"] for row in observations]==[22,11],"trial count")
    require((totals["control_pairs"],totals["rejection_pairs"],totals["controlled_targets"])==(15,2,131),
            "evidence count")
    train,test=role_tables
    library=defaultdict(set)
    for nearest,cost,response,points in train:
        library[nearest].add(response)
    transfer=Counter()
    for nearest,cost,response,points in test:
        require(points in observations[0]["members"],"changed support")
        transfer["seen"]+=int(nearest in library)
        transfer["correct"]+=int(library[nearest]=={response})
        transfer["correct_"+response[0]]+=int(library[nearest]=={response})
    settings=tomllib.loads(settings.read_text())
    program=Path(__file__).with_name("incidence.g")
    data=[str(len(diagrams))]
    for source,answer in diagrams:
        data.extend([" ".join(map(str,source))," ".join(map(str,answer))])
    process=run([settings["executable"],"-l",";".join(settings["package_roots"]),"-b","-q","-r","-A",
                 "--quitonbreak","--alwaystrace",str(program)],text=True,input="\n".join(data)+"\n",
                 capture_output=True,check=True)
    output=process.stdout.splitlines()
    versions=[settings["versions"][name] for name in ("gap","cap","finsets_for_cap")]
    require(not process.stderr and output[0].split()==versions, "native identity")
    verified=[]
    for (source,answer),line in zip(diagrams,output[1:],strict=True):
        expected=all(len({answer[index] for index in block})==1 for block in groups(source))
        require(line.split()==[str(len(set(source))),str(expected).lower()],"factorization")
        verified.append(dict(classes=len(set(source)),sufficient=expected))
    return dict(source=identity,counts=totals,controls=control_rows,observations=observations,
                same_support_transfer=transfer, gap_versions=versions, native_checks=verified)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence",type=Path)
    parser.add_argument("settings",type=Path)
    args=parser.parse_args()
    print(json.dumps(summarize(args.evidence,args.settings),sort_keys=True,indent=2,ensure_ascii=False))
