# A delayed distinction compares two model paths. Only one input is visited.
# The other path is evidence for posing the question, never a second trial.
function delayed_witnesses(projection,gap)
    future=get(gap.query,:future,nothing)
    isnothing(future) && return NamedTuple[]
    steps=future.steps
    future.qualification==:declared_model && future.distinction.kind==:output && length(steps)>1 ||
        return NamedTuple[]
    model=projection.model
    pair=(first(steps).left,first(steps).right)
    Set(pair)==Set([gap.state,gap.other]) && gap.state!=gap.other || return NamedTuple[]
    reads=Set{String}()
    for (i,step) in pairs(steps)
        pair==(step.left,step.right) || return NamedTuple[]
        for (s,t,output,refs) in ((step.left,step.left_successor,step.left_output,step.left_reads),
                                  (step.right,step.right_successor,step.right_output,step.right_reads))
            # Do not choose the command of a single factored root as if the
            # other public bindings did not exist.
            s in model.states && 1<=step.action[1]<=6 &&
                legal_projected_experiment(projection.states[s],step.action) || return NamedTuple[]
            change=public_deterministic_change(model,s,step.action)
            !isnothing(change) && change.next==t && change.output==output &&
                sort!(collect(change.reads))==refs || return NamedTuple[]
            after=projection.states[t]
            output==(semantic_hash(observable_successor(after.frame,after.actions)),) || return NamedTuple[]
            union!(reads,refs)
        end
        (step.left_output==step.right_output)==(i<length(steps)) || return NamedTuple[]
        pair=(step.left_successor,step.right_successor)
    end
    last_step=last(steps)
    answer=future.distinction
    (answer.label,answer.left,answer.right)==(last_step.action,last_step.left_output,last_step.right_output) &&
        future.reads==sort!(collect(reads)) && keys(future.versions)==reads &&
        all(r->haskey(model.versions,r) && model.versions[r]==future.versions[r],reads) || return NamedTuple[]
    # Check the entire suffix with the original labels fixed. This is a
    # comparison in the frozen model. Reachability of either side is separate.
    tasks=[(;model,roots=(s,),label=i) for (i,s) in enumerate((gap.state,gap.other))]
    joint=solve_public_family(tasks;purpose=:identify,suffix=getproperty.(steps,:action))
    joint.status==:solved && joint.rank==length(steps) || return NamedTuple[]
    result=NamedTuple[]
    for (side,peer) in ((:left,:right),(:right,:left))
        path=[getproperty(step,side) for step in steps]
        any(s->s!=1 && s in projection.roots,path) && continue
        start=first(path)
        delayed=(;version=1,readout="final_frame_shape_and_menu",side,start,future)
        push!(result,(;state=last(path),other=getproperty(last_step,peer),last_step.action,delayed))
    end
    return sort!(result;by=w->w.delayed.start!=1)
end

"""The unvisited side of a comparison also needs public support for its
preconditions. Keep it separate from the executable policy and its receipts."""
function delayed_peer_evidence(projection,probe,census,game)
    side=probe.side==:left ? :right : :left
    state(i)=parse_json(JSON.json(experiment_state(projection,i)))
    evidence=NamedTuple[]
    for step in probe.future.steps[1:end-1]
        source=state(getproperty(step,side))
        target=state(getproperty(step,Symbol(side,:_successor)))
        receipts=census(game,projection.level,source,step.action,[target])
        (isnothing(receipts) || isempty(receipts)) && return nothing
        push!(evidence,(;source,step.action,target,receipts))
    end
    return parse_json(JSON.json(evidence))
end

"""Reach the registered start, then run the witnessed commands in order.
All branches of a preparation must reach that start. The rank includes the
suffix before the terminal intervention. No shortcut to the endpoint counts."""
function delayed_route(model::PlanningModel{S,A,O},roots,target,depth,probe) where {S,A,O}
    steps=probe.future.steps
    limit=isnothing(depth) ? nothing : depth-(length(steps)-1)
    blocked(status)=(;status,policy=nothing)
    !isnothing(limit) && limit<0 && return blocked("depth_limit")
    start=probe.start==1 ? roots : Set([probe.start])
    # Allow a previous belief to occur again at a different position in the
    # frozen test. Its remaining program is part of the memory.
    node=PolicyNode{S,A,O}(Set([target]),nothing,Dict(),Dict())
    for i in length(steps)-1:-1:1
        step=steps[i]
        state=getproperty(step,probe.side)
        belief=i==1 ? start : Set([state])
        view=observable_successors(model,belief,step.action)
        view.complete && length(view.branches)==1 || return blocked("incomplete")
        label,states=only(view.branches)
        states==node.belief && label==only(step.left_output) || return blocked("belief_changed")
        deps=merge(node.dependencies,Dict(r=>model.versions[r] for r in view.dependencies))
        node=PolicyNode{S,A,O}(belief,step.action,Dict(label=>node),deps)
    end
    if start!=roots
        route=solve_policy(model,roots,start;abstract=false,depth=limit)
        isnothing(route.policy) && return route
        cache=Dict{Set{S},PolicyNode{S,A,O}}()
        tail=node
        function attach(prefix)
            isnothing(prefix.action) && return tail
            return get!(cache,prefix.belief) do
                next=Dict(label=>attach(child) for (label,child) in prefix.branches)
                PolicyNode{S,A,O}(prefix.belief,prefix.action,next,merge(prefix.dependencies,tail.dependencies))
            end
        end
        node=attach(route.policy)
    end
    return (;status="policy",policy=node)
end

# The historical lane uses the ordered intermediate frames as well. Unlike
# a projection node this key is computed exclusively from confirmed samples.
ordered_answer(row)=(row.receipt,row.state,row.advanced)
suffix_input(row)=(row.context,action_key(row.effects.action),row.receipt,row.next_context)
suffix_owner(input,command)="ordered-suffix/"*semantic_hash((input,command))

function suffix_column(history,column)
    column.lag>length(history) && return ()
    value=history[end-column.lag+1]
    return column.field==:command ? first(value) : last(value)
end

function suffix_prefix(agenda,row,width)
    scope=RelationHistoryScope(width,true)
    prior=frontier_prior(agenda,row.preceding,width)
    history=relation_history_key(agenda,row.context,row.preceding;scope)
    reads=relation_ref.(agenda.samples[prior])
    return (;history,reads)
end

function suffix_visits(agenda,input,command)
    visits=get(agenda.visits,(last(input),command),())
    matches=Int[]
    for i in visits
        item=agenda.samples[i]
        item.preceding==0 && continue
        prior=agenda.samples[item.preceding]
        suffix_input(prior)==input || continue
        relation_ref(prior)==item.effects.before_id && prior.next_context==item.context &&
            prior.attempt==item.attempt && prior.level==item.level &&
            !prior.advanced && prior.state=="NOT_FINISHED" || continue
        push!(matches,i)
    end
    return matches
end

"""At the first different raw answer, pull the test back across a common
preceding command. Rebuild from the original visit index on every new use.
The result is a proposal for a fresh observation, never control authority."""
function observe_delayed_history!(agenda;max_work=20000)
    row=last(agenda.samples)
    row.preceding==0 && return nothing
    lead=agenda.samples[row.preceding]
    command=action_key(row.effects.action)
    (first(command) in 1:6 && lead.effects.action["id"] in 1:6) || return nothing
    input=suffix_input(lead)
    matches=suffix_visits(agenda,input,command)
    length(matches)>=2 || return nothing
    last(matches)==length(agenda.samples) || return nothing
    rows=agenda.samples[matches]
    answers=ordered_answer.(rows)
    allequal(answers) && return nothing
    # Losing the ability to check a new row also retires the old shortcut.
    owner=suffix_owner(input,command)
    index=agenda.transitions.dependencies
    previous=get(index.owners,owner,nothing)
    forget_consumer!(index,owner)
    cutoff=relation_ref(row)
    retired=isnothing(previous) ? nothing : previous.origin.definition
    pending(status)=(;status,cutoff,retired,input,command)
    any(r->r.advanced || r.state!="NOT_FINISHED",rows) && return pending(:boundary)
    leads=agenda.samples[[r.preceding for r in rows]]
    width=maximum(r->r.history_depth-1,leads)
    (length(rows)>64 || width>64) && return pending(:work_limit)
    prefixes=[suffix_prefix(agenda,r,width) for r in leads]
    columns=[(;lag,field) for lag in 1:width for field in (:command,:receipt)]
    reads=[(;values=[suffix_column(p.history,c) for p in prefixes],cost=c.lag,updatable=true) for c in columns]
    joint=discover_section([[answer] for answer in answers],();public_keys=getproperty.(prefixes,:history),
        summaries=fill(input,length(rows)),reads,max_work)
    sources=relation_ref.(rows)
    if joint.status!=:solved
        return (;pending(joint.status)...,sources)
    end
    selected=columns[joint.selected]
    keys=[Tuple(suffix_column(p.history,c) for c in selected) for p in prefixes]
    cases=[(;event=sources[i],lead=relation_ref(leads[i]),key=keys[i],answer=answers[i]) for i in eachindex(rows)]
    training=sort!(unique!(reduce(vcat,([relation_refs(a);relation_refs(b);p.reads]
        for (a,b,p) in zip(leads,rows,prefixes));init=String[])))
    material=(;version=1,readout="ordered_receipt_state_and_progress",input,command,width,
        selected=[(;c.lag,field=string(c.field)) for c in selected],cases,training,cutoff)
    definition=semantic_hash(material)
    register_consumer!(index,owner,(;kind=:ordered_suffix,definition,material,selected);reads=training)
    return (;status=:proposed,definition,retired,material,work=joint.work,
        conflicts=[(;r.selected,r.cut,ports=[t.ports for t in r.core]) for r in joint.rounds])
end

function delayed_history_offers(agenda,obs,decision,before)
    offers=NamedTuple[]
    agenda.previous==0 && return offers
    lead=agenda.samples[agenda.previous]
    relation_ref(lead)==before && lead.next_context==relation_context(obs) && lead.state=="NOT_FINISHED" &&
        !lead.advanced && lead.level==obs.levels_completed || return offers
    index=agenda.transitions.dependencies
    input=suffix_input(lead)
    for item in decision.ranked
        command=action_key(item.action)
        first(command) in obs.available_actions && first(command) in 1:6 || continue
        length(get(agenda.visits,(lead.next_context,command),()))>=2 || continue
        owner=suffix_owner(input,command)
        entry=get(index.owners,owner,nothing)
        (isnothing(entry) || owner in index.invalid) && continue
        (;definition,material,selected)=entry.origin
        material.input==input && material.command==command && before ∉ material.training || continue
        ids=suffix_visits(agenda,input,command)
        length(ids)==length(material.cases) && all(i->relation_ref(agenda.samples[ids[i]])==material.cases[i].event,
            eachindex(ids)) || continue
        prefix=suffix_prefix(agenda,lead,material.width)
        key=Tuple(suffix_column(prefix.history,c) for c in selected)
        matches=filter(r->r.key==key,material.cases)
        isempty(matches) && continue
        answers=unique(getproperty.(matches,:answer))
        length(answers)==1 || continue
        reads=sort!(unique([entry.reads;relation_refs(lead);prefix.reads]))
        obligation=(;before,definition,material,key,expected=only(answers),reads)
        push!(offers,(;item.action,intent=:test_context_suffix,tests=NamedTuple[],reads,obligation))
    end
    return offers
end

function delayed_history_readings(contracts,after,groups,event,boundary)
    results=Dict{String,NamedTuple}()
    for c in contracts
        q=get(c,:public_query,nothing)
        get(something(q,(;)),:kind,nothing)==:ordered_suffix || continue
        o=q.obligation
        o.before==c.before_ref && action_key(c.action)==o.material.command && c.action==after.action &&
            o.definition==semantic_hash(o.material) || error("Ordered suffix changed after dispatch")
        actual=boundary.reason==:continuous ?
            (relation_receipt(after,relation_context(after)),after.state,boundary.advanced) : nothing
        outside=outside_confirmation_sources(groups,event,o.material.training)
        reason=isnothing(actual) ? :suffix_unread : !outside ? :suffix_training_group :
            actual==o.expected ? :suffix_supported : :suffix_refuted
        results[c.question]=(;status=isnothing(actual) ? :pending : :resolved,reason,
            observed=(;o.definition,actual,outside))
    end
    return results
end

function discovery_offers(arbitration,goal_offers)
    offers=NamedTuple[]
    for p in arbitration.candidates
        marker=get(p,:projected_distinction,nothing)
        if p.source==:relation && p.reason in ("test_context_suffix","test_context_transfer","test_conditional_history")
            obligation=last(p.subject)
            kind=p.reason=="test_context_suffix" ? :ordered_suffix :
                p.reason=="test_context_transfer" ? :context_transfer : :conditional_history
            definition=obligation.definition
            dependencies=obligation.reads
        elseif !isnothing(marker)
            original=findfirst(g->projected_distinction_marker(g.note)==marker,goal_offers)
            isnothing(original) && continue
            note=goal_offers[original].note
            get(note,"delayed_distinction_version",0)==1 || continue
            kind=:projected_suffix
            definition=marker.digest
            dependencies=note["event_reads"]
        else
            continue
        end
        push!(offers,(;kind,definition,dependencies,p.question,p.action,p.ready,
            served=p.question in arbitration.served && p.action==arbitration.choice.action,
            selected=p.question==arbitration.choice.question && p.action==arbitration.choice.action,
            same_command=p.action==arbitration.choice.action))
    end
    return unique(offers)
end
