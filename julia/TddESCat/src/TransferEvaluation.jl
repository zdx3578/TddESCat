# Execute programs on local readings only. The catalog has already excluded
# the target supplier. No command in the previous session is replayed.
function transfer_domain(previous,frame,power,base,equalize)
    isempty(previous.endpoint) && return NamedTuple[]
    A=AdjacentEffects
    diagram=A.effect_diagram(previous.endpoint;partial=false)
    ids=Dict((a.source,a.target)=>k for (k,a) in pairs(diagram.arrows))
    # Only reciprocal edges instantiate this version. More general factors
    # and effects outside these edges remain with the local predictor.
    offered=NamedTuple[]
    requests=Tuple{Int,Int}[]
    counts=Dict{Int,Int}()
    population(n)=get!(()->count(==(n),frame),counts,n)
    for (k,a) in pairs(diagram.arrows)
        other=get(ids,(a.target,a.source),nothing)
        isnothing(other) && continue
        target=diagram.ports[a.target]
        v,u=target.prior,target.outcome
        population(u)<=population(v) || continue
        x,y=a.shift
        delta=((x,y),(-y,x),(-x,-y),(y,-x))[1+power]
        # Rebind the program to its last targets, preserving disconnected
        # members. Do not accept a clipped, obstructed or stale instance.
        from=target.sites
        to=AdjacentEffects.Address[p.+delta for p in from]
        all(p->0<=p[1]<size(frame,2) && 0<=p[2]<size(frame,1),to) || continue
        start=length(requests)+1
        for (leg,value) in ((from,u),(to,v)), (i,j) in leg
            push!(requests,(frame[j+1,i+1],value))
        end
        push!(offered,(;edges=(k,other),from,to,delta,span=start:length(requests),offset=a.shift))
    end
    isempty(offered) && return NamedTuple[]
    holds=equalize(requests)
    length(holds)==length(requests) || error("Lost target read")
    demands=Dict{AdjacentEffects.Address,Int}()
    disputed=Set{AdjacentEffects.Address}()
    items=NamedTuple[]
    for r in offered
        all(view(holds,r.span)) || continue
        program=A.effect_program(diagram,r.edges).program
        invocation=A.rebind_effect(program,[(r.from,r.delta),(r.to,(-).(r.delta))],previous.event)
        changes=A.effect_expansion(invocation,frame)
        length(changes)==length(r.span) || error("Incomplete legs")
        all(e->get(base,e[1:2],e[4])==e[4],changes) || continue
        all(e->haskey(base,e[1:2]),changes) && continue
        for e in changes
            p=e[1:2]
            get!(demands,p,e[4])==e[4] || push!(disputed,p)
        end
        push!(items,(;r.offset,r.delta,members=r.from,changes))
    end
    filter!(r->all(e->e[1:2] ∉ disputed,r.changes),items)
    sort!(items;by=r->first(r.members))
end

function foreign_transport(memory,frame,menu,command,generated,policy;archive=nothing,
                           equalize=NativeActionCategory.equalize)
    prior=memory.previous
    (isnothing(prior) || first(command) ∉ 1:5 || first(prior.command) ∉ 1:5 ||
        command[2:3]!=(-1,-1) || prior.command[2:3]!=(-1,-1) ||
        generated.prediction.expects_empty) && return nothing
    legal=sort!(filter(in(1:5),collect(menu)))
    allunique(legal) || error("Duplicate public action")
    old=findfirst(==(first(prior.command)),legal)
    new=findfirst(==(first(command)),legal)
    (isnothing(old) || isnothing(new)) && return nothing
    ports=(old-1,new-1)
    haskey(policy.slots,ports) || return nothing
    # Check a cheap necessary predicate before constructing the diagram.
    any(r->r.command==command,memory.generated.sweeps.history) && return nothing
    if !isnothing(archive)
        for trials in values(archive.trial_archive), trial in trials
            sample=trial.sample
            if action_key(trial.action)==command && sample.event_id ∉ archive.dependencies.invalid &&
                    sample.before_id ∉ archive.dependencies.invalid && adjacent_trial_continuous(trial)
                return nothing
            end
        end
    end
    power,program=policy.slots[ports]
    base=Dict((x,y)=>v for (ph,x,y,_,v) in generated.prediction.edits if ph==0)
    items=transfer_domain(prior,frame,power,base,equalize)
    isempty(items) && return nothing
    extra=sort!(unique!(AdjacentEffects.Edit[e for item in items for e in item.changes if !haskey(base,e[1:2])]))
    (;version=1,library=TRANSPORT_CATALOG.id,policy=policy.digest,guard=policy.guard,
      source=prior.event,start=prior.before,previous=prior.command,program,ports,power,items,extra)
end

function extend_transport(memory,entry,command,generated,archive)
    prior=memory.previous
    isnothing(prior) && return generated,nothing
    obs=entry.observation
    frame=last(obs.frames)
    prior.event==entry.event["event_id"] || error("Stale action prefix")
    policy=applicable_transfers(obs.game_id)
    proof=foreign_transport(memory,frame,obs.available_actions,command,generated,policy;archive)
    isnothing(proof) && return generated,nothing
    original=generated.prediction
    additions=[(0,e...) for e in proof.extra]
    changes=sort!(vcat(original.edits,additions))
    net=AdjacentEffects.Edit[Base.tail(e) for e in changes if first(e)==0]
    prediction=merge(original,(;edits=changes,predicted=length(net),
        reads=sort!(union(original.reads,[prior.event,prior.before]))))
    # The ordered prediction must use the new endpoint. Reject any phase
    # shortcut whose final expansion is inconsistent with this assignment.
    ordered=AdjacentEffects.ordered_predict(memory.generated.ordered,frame,command,net,false,
                                            generated.trace.programs.sweeps)
    trace=merge(generated.trace,(;ordered))
    merge(generated,(;prediction,trace)),proof
end

function transport_settlement(proof,frames,continuous)
    isnothing(proof) && return nothing
    continuous || return (;status=:boundary,program=proof.program)
    image=last(frames)
    hit(e)=image[e[2]+1,e[1]+1]==e[4]
    (;status=:settled,program=proof.program,hits=count(hit,proof.extra),added=length(proof.extra),
        confirmed=[all(hit,row.changes) for row in proof.items])
end
