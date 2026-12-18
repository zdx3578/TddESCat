"""Recompute scoped residual proposals and independent outcomes from original SDK pixels."""
from collections import Counter
import json
from math import gcd
from pathlib import Path

from scripts.check_v13_process import check_command_binding, public_response
from scripts.v14_public_validation import partition_member_points, semantic_digest as digest, support_operation_reads, support_output_color
from scripts.v21_partition_image import partition_image, verify_partition_syntax
from tests.bench.program_audit import frame_sha
from tests.bench.v14_program_process import components, read, verify


def frames(public, event):
    check_command_binding(public,event,read(public/"arc-source.json")["game_id"])
    before=read(public/"events"/(event["before_ref"]+".json"))
    return public_response(public,before),public_response(public,event)


def rows(frame,action,syntax,profile):
    if syntax[0]=="joint":
        verify_partition_syntax(syntax[1])
        bindings=[rows(frame,action,part,profile) for part in syntax[1]]
        verify(all(bindings),"Residual partition has an unbound predecessor")
        return bindings
    old,new,selectors,op,total=syntax
    verify(not total and op[0] in ("constant","copy","lookup","joint_lookup"),"Residual rule is not a local executable support")
    x0,y0=(action.get("x",0),action.get("y",0))
    owner,all_groups=components(frame)
    groups=[]
    for g in all_groups.values():
        px,py=next(iter(g))
        if frame[py][px]==old:
            groups.append(g)
    def geom(g):
        lowx=min(x for x,_ in g); lowy=min(y for _,y in g)
        return sorted([x-lowx,y-lowy,frame[y][x]] for x,y in g)
    if action["id"]==6 and profile!="public-role-intervention":
        g=all_groups[owner[x0,y0]]
        x=min(k for k,_ in g);y=min(k for _,k in g)
        unit=0
        for u,v in g:
            for dx,dy in ((0,1),(1,0)):
                if (u-dx,v-dy) in g:
                    continue
                n=1
                while (u+n*dx,v+n*dy) in g:
                    n+=1
                unit=gcd(unit,n)
        if len({((u-x)//unit,(v-y)//unit) for u,v in g})*unit**2!=len(g):
            unit=1
        f=gcd(unit,x0-x,y0-y)
        verify(profile==digest([6,geom(g),[[(x0-x)//f,(y0-y)//f],unit//f]]),"Different command-relative source role")
    elif action["id"]!=6:
        verify(profile==str(action["id"]),"Different primitive action role")
    def inside(x,y):
        return 0<=y<len(frame) and 0<=x<len(frame[y])
    selected=set()
    for term in selectors:
        kind=term["kind"]
        if kind=="group_translation":
            from scripts.v21_group_translation import translated_partition
            verify(len(selectors)==1,"Multiple group translation selectors")
            forms=[(frame[y][x],g,None,geom(g)) for g in all_groups.values() for x,y in [next(iter(g))]]
            selected.update(translated_partition(term,frame,old,new,list(op),forms,digest))
        elif kind in ("relative_image","relative_partition"):
            dx,dy=term["dx"],term["dy"]
            verify(list(op)==["copy",-dx,-dy] and len(selectors)==1,
                   "Relative support lost its inverse color read")
            template=json.loads(term["shape"])
            image={(x+dx,y+dy) for g in all_groups.values() if geom(g)==template
                   for x,y in g if frame[y][x]==new}
            if kind=="relative_partition":
                selected.update(partition_image(term,frame,old,new,image))
            elif all(inside(x,y) and frame[y][x]==old for x,y in image):
                selected.update(image)
        elif kind=="coordinate":
            x=x0+term["dx"]; y=y0+term["dy"]
            if inside(x,y) and frame[y][x]==old:
                selected.add((x,y))
        elif kind=="part":
            for g in groups:
                x=min(a for a,_ in g)+term["dx"];y=min(b for _,b in g)+term["dy"]
                if (x,y) in g:
                    selected.add((x,y))
        else:
            verify(kind in ("color","clicked","shape","definition","partition_member"),"Unknown source role selector")
            for g in groups:
                if kind=="color" or kind=="clicked" and (x0,y0) in g or kind in ("shape","definition","partition_member") and geom(g)==json.loads(term["shape"]):
                    selected.update(partition_member_points(term,g) if kind=="partition_member" else g)
    offsets,mapping=support_operation_reads(op)
    def val(x,y):
        return new if op[0]=="constant" else support_output_color(frame,(x,y),offsets,mapping)
    return [[x-x0,y-y0,1,val(x,y)] for x,y in sorted(selected)]


def verify_outcome(public,problem,trial,declared,event,*,source_residual):
    source=read(public/"events"/(problem["event"]+".json"))
    verify(source["sequence"]<event["sequence"] and source["event_id"]!=event["event_id"] and
           source["command_ref"]!=event["command_ref"] and event["before_ref"]==trial["before_ref"] and
           source["before_ref"]==trial["source_before"] and source["response_blob"]==problem["blob"] and
           event["event_id"]==trial["consumer_event"],"Residual comparison lacks two confirmed public actions")
    b0,a0=frames(public,source); b1,a1=frames(public,event)
    points={tuple(p) for p in problem["points"]}; old=problem["old"];new=problem["new"]
    phase,window=problem["phase"],problem["window"]
    valid_window=(window=="final" and phase==-1) or (window=="indexed" and 0<=phase<len(a0["frame"])-1)
    verify(problem["id"]==trial["problem"]==digest({k:v for k,v in problem.items() if k!="id"})
           and trial["points"]==problem["points"] and len(points)==len(trial["points"]) and
           problem["action"]==source["action"]==event["action"] and (old,new)==(trial["old"],trial["new"]) and
           old!=new and valid_window,"Residual definition or public command differs")
    verify(problem["level"]==b0["levels_completed"]==a0["levels_completed"]==b1["levels_completed"] and
           b0["guid"]==a0["guid"] and not a0.get("full_reset") and b0["state"]==b1["state"]=="NOT_FINISHED" and
           problem["game"]==b0["game_id"]==b1["game_id"]==a0["game_id"]==a1["game_id"] and
           problem["available"]==sorted(b0["available_actions"])==sorted(b1["available_actions"]),
           "Residual source scope changed")
    before,after,current,held=[r["frame"][-1] for r in (b0,a0,b1,a1)]
    h,w=map(int,problem["shape"])
    verify(all((len(f),len(f[0]))==(h,w) for f in (before,after,current)) and
           all(0<=x<w and 0<=y<h for x,y in points) and
           trial["context"]==digest([b1["levels_completed"],[h,w],frame_sha(current),sorted(b1["available_actions"])]),
           "Residual domain or conditioned public context changed")
    if window=="indexed":
        verify(all(len(f)==h and all(len(row)==w for row in f) for f in a0["frame"]),
               "Indexed source crosses a frame boundary")
        final=after
        after=a0["frame"][phase]
        held=a1["frame"][phase] if phase<len(a1["frame"]) and all(
            len(f)==h and all(len(row)==w for row in f) for f in a1["frame"][:phase+1]) else None
        from_raw={(x,y) for y in range(h) for x in range(w)
                  if before[y][x]==old and after[y][x]==new and final[y][x]!=new}
    else:
        from_raw={tuple(p) for p in source_residual if before[p[1]][p[0]]==old and after[p[1]][p[0]]==new}
    verify(points==from_raw and points,"Original residual color-pair scope differs")
    syntax=trial["definition"]["syntax"];trigger=trial["definition"]["trigger"]
    verify(trigger[:2]==[problem["level"],source["action"]["id"]] and
           trial["candidate"]==digest([trigger,phase+1,"support-expression",syntax]),"Frozen executable support digest differs")
    x0=source["action"].get("x",0);y0=source["action"].get("y",0)
    source_cells=rows(before,source["action"],syntax,trigger[2])
    joint=syntax[0]=="joint"
    if joint:
        source_cells=[row for part in source_cells for row in part]
    verify(source_cells and all(v is not None and after[y+y0][x+x0]==v for x,y,_,v in source_cells) and
           {(x+x0,y+y0) for x,y,_,v in source_cells if before[y+y0][x+x0]==old and v==new}==points,
           "Proposed relation does not reproduce the original residual")
    targets=rows(current,event["action"],syntax,trigger[2])
    bindings=[row for part in targets for row in part] if joint else targets
    verify(digest(targets)==trial["signature"] and
           points<={(x+x0,y+y0) for x,y,_,v in bindings if v==new and current[y+y0][x+x0]==old},"Independent support binding changed")
    refs=set(trial["queries"])
    actual={q["query_ref"]:q for q in declared if q["query_ref"] in refs}
    verify(len(points)==len(refs)==len(actual),"Residual query set lost or duplicated a pixel")
    want={}
    for x,y in points:
        if joint:
            (index,)=tuple(i for i,p in enumerate(syntax[1],1) if p[:2]==[old,new])
            operand=["part",index,["pixel",x,y,1,new]]
        else:
            operand=["pixel",x,y,1,syntax[1]]
        key=digest(dict(definition_version=trial["version"],obligation=[trial["candidate"],operand,new],
                        binding=[trial["signature"],operand],before_ref=event["before_ref"],action=event["action"],
                        context=trial["context"],window=window,phase=phase))
        q=actual.get(key,{})
        verify(q.get("operand")==operand and q["expected"]==new and q["window"]==window and q["phase"]==phase and
               q["independent"] and q["before_ref"]==event["before_ref"] and q["context"]==trial["context"] and
               q["semantic_digest"]==trial["candidate"] and q["definition_version"]==trial["version"],
               "Residual port was not frozen on that original input")
        readable=(held is not None and b1["guid"]==a1["guid"] and not a1.get("full_reset") and
                  b1["levels_completed"]==a1["levels_completed"] and y<len(held) and x<len(held[y]))
        want[key]=held[y][x]==new if readable else None
    expected="refuted" if False in want.values() else "supported" if all(v is True for v in want.values()) else "unknown"
    verify(trial["status"]==expected,"Residual classification differs from independent original pixels")
    return expected


def verify_published_source(public,source_event,gap,*,records=None):
    """Authenticate a scoped residual outcome in the actual prediction, action and feedback."""
    source=read(public/"events"/(gap["event"]+".json"))
    old=read(public/"checks"/(source["command_ref"]+".json"))
    problem=next(p for p in old["public_relation_feedback"]["residual_questions"] if p["id"]==gap["problem"])
    name=source_event["command_ref"]+".json"
    if records is None:
        records=(read(public/"predictions"/name),read(public/"decisions"/name),read(public/"checks"/name))
    pred,decision,check=records
    verify(pred["created_before_command"]==dict(command_id=source_event["command_ref"],sequence=source_event["sequence"])
            and pred["action"]==decision["action"]==source_event["action"],"No actual prospective residual prediction")
    freeze=next(t for t in decision["public_relation_task"]["transitions"]
                if t["key"]==gap["candidate"] and t["version"]==gap["version"])
    linked=next(c for c in freeze["residual_contracts"] if c["problem"]==gap["problem"])
    verify(linked in pred["predicted_values"]["residual-"+gap["candidate"]] and
           all(gap.get(k)==v for k,v in linked.items()) and
           {problem["event"],problem["before_ref"]}<=set(freeze["reads"]) and set(freeze["reads"])<=set(pred["event_reads"]),
           "Construction borrowed a residual from another producer or prefix")
    feedback=check["public_relation_feedback"]["feedback"]
    receipt=next(t for t in feedback["transition_checks"] if t["key"]==gap["candidate"] and t["version"]==gap["version"])
    verify(all(gap.get(k,problem[k])==problem[k] for k in ("window","phase")) and
           {k:v for k,v in gap.items() if k not in ("port","window","phase")} in receipt["residual_checks"],"Construction has no settled residual source")
    expected=verify_outcome(public,problem,gap,freeze["query_refs"],source_event,source_residual=old["evidence"]["residual"])
    frames_read=public_response(public,source_event)["frame"]
    phase=problem["phase"]
    current=frames_read[phase] if phase < len(frames_read) else None
    measured={q["query_ref"]:q for q in receipt["queries"] if q["query_ref"] in gap["queries"]}
    verify(set(measured)==set(gap["queries"]),"Missing measured residual port")
    for q in freeze["query_refs"]:
        if q["query_ref"] not in measured:
            continue
        r=measured[q["query_ref"]]
        op=q["operand"]
        verify(r["operand"]==op and r["expected"]==q["expected"],"Measured residual binding changed")
        if op[0]=="part":
            verify(len(op)==3 and gap["definition"]["syntax"][0]=="joint","Unexpected joint residual")
            op=op[2]
        verify(op[0]=="pixel" and len(op)==5 and op[3]==1,"Unexpected residual pixel")
        _,x,y,_,new=op
        if r["observable"]:
            verify(current is not None and r["raw_value"]==current[y][x] and
                   r["agreement"]==("established" if current[y][x]==new else "refuted") and r["independent"],
                   "Residual check differs from public outcome")
        else:
            verify(r["agreement"]=="unresolved","Unreadable residual port changed eligibility")
    return expected


def inspect_action(public,state,event,decision,check,pred):
    feedback=(check.get("public_relation_feedback") or {}).get("feedback") or {}
    for t in feedback.get("transition_checks",()):
        for gap in t.get("residual_checks",()):
            # Transferred sources are auditable only if this case also carries
            # the immutable original prefix. Missing imports stay uncovered.
            if not all((public/"events"/(gap[key]+".json")).is_file() for key in ("event","source_before")):
                continue
            status=verify_published_source(public,event,gap,records=(pred,decision,check))
            # A local pixel reproduction alone establishes the measured query.
            # The P25 language gate additionally needs a reusable bound role.
            syntax=gap["definition"]["syntax"]
            parts=syntax[1] if syntax[0]=="joint" else [syntax]
            if status=="supported" and all(any(term["kind"]!="coordinate" for term in p[2]) for p in parts):
                state.record("P25","residual",dict(source=gap["event"],event=event["event_id"],problem=gap["problem"],
                    candidate=gap["candidate"],version=gap["version"],queries=gap["queries"],application="endpoint"))


def grade_replay(path):
    report=read(path); public=Path(report["public"])
    source=read(public/"events"/(report["source"]+".json"))
    raw=read(public/"checks"/(source["command_ref"]+".json"))["evidence"]["residual"]
    questions={p["id"]:p for p in report["problems"]};results=Counter();events=set();scopes={}
    for row in report["outcomes"]:
        event=read(public/"events"/(row["consumer_event"]+".json"))
        verify(row["source_before"] in row["reads"] and row["event"] in row["reads"] and
               row["consumer_event"] not in row["reads"] and
               all(row[k]==v for k,v in row["prospective"].items()),"Residual prediction or its frozen prefix differs")
        status=verify_outcome(public,questions[row["problem"]],row,row["frozen"],event,source_residual=raw)
        results[status]+=1
        scopes.setdefault((row["candidate"],row["context"],row["signature"],row["problem"]),set()).add(status)
        events.add(event["event_id"])
    verify(len(events)==report["ledger_interventions"] and len(report["outcomes"])==report["proposed"],"Residual evidence count differs")
    final=Counter()
    for r in report.get("eligibility_after",()):
        statuses=scopes[r["key"],r["context"],r["signature"],r["id"]]
        expected="withdrawn" if "refuted" in statuses else "retained" if "supported" in statuses else "unknown"
        verify(r["state"]==expected,"A counterexample affected another scope or kept a contradicted use")
        final[expected]+=1
    return dict(public=str(public),source=report["source"],heldout=sorted(events),scope=report["scope"],
                verdicts=results,scoped_eligibility=final)


def grade_typed(path,library):
    """Check the registered original port, then reconstruct each subsequent typed application."""
    from tests.bench.v14_numeric_process import construction_sources, grounded_inputs, term_text, unpack_term
    report=read(path)
    reuse=report["residual"]
    replay_path=Path(reuse["input"])
    grade_replay(replay_path)
    trace=read(replay_path);original=Path(trace["public"])
    game=report["game"]; root=library/game
    defs,known=construction_sources(root,original=original)
    grounded=grounded_inputs(root,original=original)
    from scripts.v14_public_prefix import public_library_head
    pointer=public_library_head(root)["construction"]
    verify(pointer==report["head"],"Typed reuse has another publication")
    evidence=read(root/"publication"/("construction-"+pointer+".json"))["evidence"]
    training=read(root/"learning"/"train"/"observations.json")["bindings"]
    holdout=read(root/"learning"/"heldout"/"observations.json")["bindings"]
    confirmed={(r["candidate"],r["problem"],r["consumer_event"]):r for r in trace["outcomes"] if r["status"]=="supported"}
    links=set(); inputs=set(); source_pairs=set()
    for row in reuse["provenance"]:
        name=row["definition"]
        source_pairs.add((name,tuple(row["sources"]),row["source_proof"]))
        verify(row["sources"] in known[name] and any(e["stable_id"]==name and e["events"]==row["sources"] and
               e.get("residual_sources")==row["proofs"] and e["ports"]==row["ports"] and digest(e)==row["source_proof"] for e in evidence),
               "Reopened typed definition lost its original effect or its residual source")
        for proof in row["proofs"]:
            event=proof["consumer_event"];port=proof["port"]
            r=confirmed[proof["candidate"],proof["problem"],event]
            verify(all(proof[k]==v for k,v in r["prospective"].items()) and row["ports"][row["sources"].index(event)]==port,
                   "Registered residual points to another source or port")
            actual=training["effects-"+event]["effects"][port-1]
            verify(set(map(tuple,proof["points"]))<=set(map(tuple,actual["changed"])),"Residual belongs to another local effect")
            links.add((name,event)); inputs.update(row["sources"])
    verify(set(reuse["linked"])=={d for d,_ in links},"Typed residual scope differs")
    applications=set(); tested=set(); checked=0
    for use in reuse["heldout_calls"]:
        event,port,name=use["event"],use["port"],use["definition"]
        verify(event not in inputs and (name,tuple(use["sources"]),use["source_proof"]) in source_pairs,"Different source definition or training event in holdout")
        applying=holdout["effects-"+event]
        args=next(a["arguments"] for a in applying["definition_applications"] if a["port"]==port and a["definition"]==name and a["sources"]==use["sources"] and a["source_proof"]==use["source_proof"])
        expression=unpack_term(term_text(defs[name]["body"],args),defs)
        verify(any(port<len(sequence) and sequence[port]==expression for sequence in grounded[event]),
               "Typed invocation fails to reconstruct that port on the held-out original receipt")
        checked+=1
        applications.add((event,name,port))
        tested.add(event)
    return dict(game=game,valid_source_proofs=reuse["validated"],definitions=len(reuse["linked"]),
                unique_definition_sources=len(links),heldout_call_records=checked,
                distinct_receipt_definition_ports=len(applications),heldout_interventions=len(tested),head=pointer)


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser(description="Compare residual hypotheses with confirmed original source and held-out pixels")
    parser.add_argument("--typed-library",type=Path)
    parser.add_argument("replays",nargs="+",type=Path)
    args=parser.parse_args()
    print(json.dumps([grade_typed(path,args.typed_library) if args.typed_library else grade_replay(path)
                      for path in args.replays],ensure_ascii=False))
