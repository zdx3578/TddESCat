# Reconstruct the raw successor states only if the native scope admits
# a preservation comparison. Multiple states may have the same legal menu.
function native_preservation(worker,rows,order,counts,leaders,offers,ready,inputs)
    requests=get(inputs,:preservation,())
    isempty(requests) && return nothing
    compare=get(inputs,:preservation_feedback_version,1)==1
    domains=Dict{Any,Int}()
    input=IOBuffer()
    println(input,"37 ",length(order))
    println(input,inputs.remaining,' ',Int(compare))
    for i in order
        row=rows[i]
        g=row.goal
        leader=leaders[row.action]
        scope=isnothing(g) ? 0 : get!(domains,g.domain,length(domains)+1)
        steps=isnothing(g) ? -1 : something(g.guaranteed,-1)
        print(input,scope,' ',steps,' ',Int(!isnothing(row.science)),' ',counts[row.action],' ',
            Int(leader.source==:public_goal),' ',Int(leader.control),' ',
            Int(get(leader,:root_consequence,nothing)==g),' ')
    end
    println(input)
    answer=NativeActionCategory.exchange(worker,input,"preserve_scope")
    answer==[0] && return nothing
    members=answer[2:end]
    first(answer)==length(members) && length(members)>=1+Int(compare) &&
        issorted(members) && allunique(members) && first(members)==1 && last(members)<=length(order) ||
        error("Invalid preservation domain")
    tied=order[members]
    baseline=rows[first(tied)]
    root=baseline.goal
    available=Set((p.question,p.control_use.scope,p.control_use.grant,action_key(p.action)) for p in offers
        if p.question in ready && p.control && hasproperty(p,:control_use) && p.control_use.mode==:adopt)
    applicable=filter(requests) do r
        r["goal"]==root.domain.goal_ref &&
            all(n->(n["question"],n["scope"],n["grant"],action_key(n["action"])) in available,r["requirements"])
    end
    isempty(applicable) && return nothing
    function mask(actions)
        bits=0
        for a in actions
            0<=a<=7 || error("Invalid legal public action")
            bits|=1<<a
        end
        bits
    end
    proof=inputs.planning_proofs[root.domain.projection]
    menus=Dict(v.id=>mask(v.actions) for v in proof.projected_inputs.views)
    println(input,"38 ",length(tied))
    println(input,Int(compare),' ',length(applicable))
    targets=map(tied) do j
        row=rows[j]
        states=sort!(unique!([s for b in row.goal.branches for s in b.belief]))
        isempty(states) && error("A guaranteed goal lost all successor observations")
        images=sort!(unique(menus[s] for s in states))
        println(input,length(images))
        println(input,join(images," "))
        (;row.action,states)
    end
    for request in applicable
        needs=request["requirements"]
        println(input,length(needs))
        isempty(needs) || println(input,join((q["action"]["id"] for q in needs)," "))
    end
    out=NativeActionCategory.exchange(worker,input,"preserve")
    out==[0] && return nothing
    request=applicable[out[1]]
    keep=out[2]
    Int(compare)<=keep<=length(tied) || error("Lost preservation alternative")
    offset=3
    readings=map(targets) do row
        n=out[offset]
        missing=out[offset+1:offset+n]
        n>=0 && issorted(missing) && allunique(missing) &&
            all(i->1<=i<=length(request["requirements"]),missing) || error("Invalid missing service")
        offset+=1+n
        (;row.action,row.states,missing)
    end
    offset==length(out)+1 && something(findfirst(r->isempty(r.missing),readings),0)==keep ||
        error("Incomplete preservation witness")
    winner=keep==0 ? baseline.action : readings[keep].action
    (;id=request["id"],window=request["window"],baseline=baseline.action,winner,readings,predicted=keep!=0)
end

function native_probes(worker,leaders,tied,allow)
    no_change=(;motion=nothing,form=nothing,placement=nothing)
    length(tied)<2 && return no_change
    positions=Dict(k=>i for (i,k) in pairs(tied))
    forms=Dict{Any,Int}()
    placements=Dict{Any,Int}()
    boxes=Dict{Any,Int}()
    names=Any[]
    input=IOBuffer()
    println(input,"39 ",length(tied))
    println(input,Int(allow))
    for k in tied
        p=leaders[k]
        motion=p.source==:intervention && !p.control && p.reason=="sample_action_alternative" && 1<=k[1]<=5
        kind=motion ? 1 : ordinary_click(p) ? 2 : 0
        f=get(p,:form_probe,nothing)
        t=get(p,:placement_probe,nothing)
        role=isnothing(f) ? 0 : f.role=="repeat" ? 1 : f.role=="contrast" ? 2 : 0
        family=role==0 ? 0 : get!(forms,f.source,length(forms)+1)
        peer=role==2 ? get(positions,(6,f.peer...),0) : 0
        place=isnothing(t) ? 0 : get!(placements,(t.origin,t.sources),length(placements)+1)
        span=isnothing(t) ? 0 : t.span
        print(input,kind,' ',role,' ',family,' ',peer,' ',place,' ',span,' ')
    end
    println(input)
    for k in tied
        tests=get(leaders[k],:motion_probe,())
        println(input,length(tests))
        isempty(tests) && continue
        for test in tests
            id=get!(boxes,test.box,length(boxes)+1)
            length(names)<id && push!(names,test.box)
            print(input,id,' ',Int(test.visited),' ')
        end
        println(input)
    end
    reply=NativeActionCategory.exchange(worker,input,"tied_probes")
    reply==[0] && return no_change
    mode,index=reply[1:2]
    1<index<=length(tied) || error("Invalid tied offer")
    winner=tied[index]
    base=leaders[first(tied)]
    without=(;base.action,base.question)
    trial=(;version=1,without,changed_command=true,changed_question=true)
    if mode==1 && length(reply)>2
        improved=sort!(names[reply[3:end]])
        detail=(;version=1,without,improved,trial.changed_command,trial.changed_question)
        return merge(no_change,(motion=(;winner,trial=detail),))
    elseif mode==2 && length(reply)==3 && allow
        peer=leaders[tied[reply[3]]].question
        detail=(;version=1,without,peer,trial.changed_command,trial.changed_question)
        return merge(no_change,(form=(;winner,trial=detail),))
    elseif mode==3 && length(reply)==2 && allow
        return merge(no_change,(placement=(;winner,trial),))
    end
    error("Unknown tie witness")
end
