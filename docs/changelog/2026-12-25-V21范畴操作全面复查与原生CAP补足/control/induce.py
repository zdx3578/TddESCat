"""Search a finite typed grammar. Fit on one held target, evaluate on the other."""
import json,sys,subprocess
from collections import Counter
from itertools import combinations
from pathlib import Path
from quotient import load_graph

def attributes(state,targets,move):
    # From two observed sets form legal single-node set expressions.
    occupied=set(state)
    reads={"occupied":occupied,"targets":targets}
    for operator,method in (("intersection",set.intersection),("union",set.union),("difference",set.difference)):
        reads[operator+"(occupied,targets)"]=method(occupied,targets)
        if operator=="difference":
            reads[operator+"(targets,occupied)"]=method(targets,occupied)
    return {name:int(any(move[site]!=site for site in subset)) for name,subset in reads.items()}

def generate(model,states,edges,held):
    targets=set(model["targets"])
    scope={state for state in states if set(state)&targets=={held}}
    # Exact finite reachability inside this fold. Do not use any other start.
    goal=tuple(sorted(targets))
    distance={goal:0}
    incoming={}
    for state in sorted(scope):
        for action in range(len(model["laws"])):
            dest=edges[state,action]
            if held not in dest:
                continue
            assert dest in scope or dest==goal
            incoming.setdefault(dest,[]).append(state)
    queue=[goal]
    for dest in queue:
        for state in incoming.get(dest,()):
            if state not in distance:
                distance[state]=distance[dest]+1
                queue.append(state)
    rows=[]
    for state in sorted(scope):
        for action,law in enumerate(model["laws"]):
            dest=edges[state,action]
            progress=state in distance and dest in distance and distance[dest]+1==distance[state]
            rows.append((state,action,attributes(state,targets,law["move"]),int(progress)))
    return rows

def fit(rows,gap,root):
    names=sorted(rows[0][2])
    trials=[]
    codes=[]
    for size in range(len(names)+1):
        winners=[]
        for fields in combinations(names,size):
            values={}
            conflicts=[]
            for state,action,readout,label in rows:
                word=tuple(readout[name] for name in fields)
                bucket=values.setdefault(word,{})
                bucket.setdefault(label,(state,action))
                if len(bucket)>1:
                    conflicts.append([bucket[0],bucket[1]])
            record=dict(fields=fields,example=conflicts[:1],legal=not conflicts)
            trials.append(record)
            codes.append(str(len(trials)-1)+" "+str(len(rows))+"\n"+
                         "".join("".join(str(readout[name]) for name in fields)+"\n"
                                 for state,action,readout,label in rows)+
                         " ".join(str(label+1) for state,action,readout,label in rows)+"\n")
            if not conflicts:
                winners.append((fields,{key:next(iter(labels)) for key,labels in values.items()}))
        if winners:
            break
    output=subprocess.run([gap,"-l",root,"-b","-q","-r","-A","--quitonbreak","--alwaystrace",
                           str(Path(__file__).with_name("induce.g"))],text=True,input="".join(codes),
                           capture_output=True,check=True).stdout.splitlines()
    for index,(line,record) in enumerate(zip(output,trials,strict=True)):
        status,serial,*rest=line.split()
        assert int(serial)==index and (status=="admitted")==record["legal"]
        if record["legal"]:
            record["classes"]=int(rest[0])
    return trials,winners

def main():
    evidence,gap,root,output=sys.argv[1:]
    model,states,edges,_=load_graph(Path(evidence))
    folds=[]
    for held in model["targets"]:
        train=generate(model,states,edges,held)
        records,winners=fit(train,gap,root)
        evaluation=[row for other in model["targets"] if other!=held
                    for row in generate(model,states,edges,other)]
        results=[]
        for fields,table in winners:
            counts=Counter()
            for state,action,readout,label in evaluation:
                word=tuple(readout[name] for name in fields)
                prediction=table.get(word)
                counts["unseen" if prediction is None else "hit" if prediction==label else "error"]+=1
            results.append(dict(fields=fields,table=[[key,value] for key,value in table.items()],test=counts))
        fold=dict(held=held,training=len(train),training_positive=sum(row[-1] for row in train),
                  test=len(evaluation),test_positive=sum(row[-1] for row in evaluation),
                  candidates=records,minimal=results)
        print(held,len(records),len(results),results)
        folds.append(fold)
    Path(output).write_text(json.dumps(folds,indent=2)+"\n")
if __name__=="__main__":
    main()
