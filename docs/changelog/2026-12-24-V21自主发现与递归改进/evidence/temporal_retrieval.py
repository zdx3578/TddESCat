"""Temporal retrieval ablations on unmodified endpoint records, no environment."""
import argparse
from collections import Counter,defaultdict
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
import v21_pairwise_effects as core


class TemporalLearner(core.Learner):
    def __init__(self,stats,mode):
        super().__init__(stats)
        self.mode=mode

    def trim(self,index,unpack,previous):
        # History and negative examples are never pruned. Only change candidates for new pairs.
        for key,items in list(index.items()):
            if not items:
                continue
            if self.mode=="adjacent":
                keep={previous}
            elif self.mode=="latest_per_key":
                keep={unpack(items[-1]).number}
            elif self.mode=="latest_per_key_and_command":
                representatives={unpack(item).features[0]:unpack(item).number for item in items}
                keep=set(representatives.values())
            else:
                raise ValueError(self.mode)
            kept=[item for item in items if unpack(item).number in keep]
            if kept:
                index[key]=kept
            else:
                del index[key]

    def residual_search(self,event,new):
        # After the submitted forecast, open older matches only on missed/extra/conflicting effects.
        # Full indexes remain available when a later counterexample forces them open.
        previous=self.history[-1].number
        wrong=set(event.conflict)
        for position,value in enumerate(new):
            if event.guess.get(position,event.old[position])!=value:
                wrong.add(position)
        self.stats["residual_queries" if wrong else "forecast_sufficient"]+=1
        width=event.width
        values={(event.old[position],new[position]) for position in wrong}
        def relevant(part):
            return any((part.row+vertical)*width+part.column+horizontal in wrong
                       for horizontal,vertical in part.shape)
        core.summarize(event,new)
        active_shapes={part.shape for part in event.parts if relevant(part)}
        active_edits={(part.before,part.after) for part in event.parts if relevant(part)}
        original=self.groups,self.by_values,self.sets
        def subset(index,unpack,trigger):
            filtered=defaultdict(list)
            for key,items in index.items():
                use_older=self.mode=='same_command' or trigger(key)
                for item in items:
                    prior=unpack(item)
                    if prior.number==previous or (use_older and (self.mode=='any_residual' or prior.features[0]==event.features[0])):
                        filtered[key].append(item)
            return filtered
        self.groups=subset(original[0],lambda part:part.event,active_shapes.__contains__)
        self.by_values=subset(original[1],lambda part:part.event,active_edits.__contains__)
        self.sets=subset(original[2],lambda pair:pair[1],lambda query:(query.old,query.output) in values)
        result=super().settle(event,new)
        for saved,filtered,unpack in zip(original,(self.groups,self.by_values,self.sets),
                (lambda part:part.event,lambda part:part.event,lambda pair:pair[1]),strict=True):
            for key,items in filtered.items():
                saved[key].extend(item for item in items if unpack(item) is event)
        self.groups,self.by_values,self.sets=original
        return result

    def settle(self,event,new):
        if self.mode in ("unresolved","same_command","any_residual") and self.history:
            return self.residual_search(event,new)
        if self.mode!="all" and self.history:
            previous=self.history[-1].number
            self.trim(self.groups,lambda part:part.event,previous)
            self.trim(self.by_values,lambda part:part.event,previous)
            self.trim(self.sets,lambda pair:pair[1],previous)
        return super().settle(event,new)


def forecast(path,mode):
    science,search=Counter(),Counter()
    learner=TemporalLearner(search,mode)
    previous=None
    rows=[]
    for item in core.episodes(path):
        if item[0]=="prepare":
            _,number,restart,old,width,height,action=item
            if restart:
                learner,previous=TemporalLearner(search,mode),None
            event=core.Input(number,old,width,height,action,previous)
            if 1<=action[0]<=6:
                learner.forecast(event)
            continue
        _,reason,new=item
        if reason!="ordinary":
            learner,previous=TemporalLearner(search,mode),None
            continue
        learner.settle(event,new)
        correct=core.measure(science,event.guess,event.conflict,event)
        exact=bool(event.changed) and not event.conflict and len(event.guess)==correct==len(event.changed)
        rows.append([number,int(exact),len(event.changed),correct,len(event.guess),len(event.conflict),event.frozen])
        previous=action[0]
        del event.offered,event.baseline,event.guess,event.conflict,event.proofs,event.concrete
    return dict(score=science,search=search,rows=rows)


def compare(path):
    methods=("all","adjacent","latest_per_key","latest_per_key_and_command","same_command","any_residual","unresolved")
    raw={name:forecast(path,name) for name in methods}
    summary={}
    for name,run in raw.items():
        changes=Counter()
        examples={}
        for base,trial in zip(raw["all"]["rows"],run["rows"],strict=True):
            core.require(base[0]==trial[0] and base[2]==trial[2],"different public opportunity")
            if base[-1]!=trial[-1]:
                changes["different_forecasts"]+=1
            if base[1]!=trial[1]:
                outcome="introduced" if trial[1] else "lost"
                changes[outcome]+=1
                examples.setdefault(outcome,dict(number=base[0],actual=base[2],
                                      base=base[3:6],trial=trial[3:6]))
        summary[name]=dict(score=run["score"],search=run["search"],changes=changes,examples=examples)
    return path.stem[7:],summary,raw


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("data",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--workers",type=int,default=1)
    options=parser.parse_args()
    paths=sorted(options.data.glob("replay-*.js"))
    core.require(paths,"no public files")
    options.output.mkdir(exist_ok=True,parents=True)
    totals={}
    games={}
    with ProcessPoolExecutor(max_workers=options.workers) as pool:
        for name,summary,raw in pool.map(compare,paths):
            games[name]=summary
            (options.output/(name+".json")).write_text(json.dumps(raw,sort_keys=True)+"\n")
            for mode,row in summary.items():
                combined=totals.setdefault(mode,defaultdict(Counter))
                for key in ("score","search","changes"):
                    combined[key].update(row[key])
            print(name,flush=True)
    (options.output/"summaries.json").write_text(json.dumps(dict(totals=totals,games=games),sort_keys=True)+"\n")


if __name__=="__main__":
    main()
