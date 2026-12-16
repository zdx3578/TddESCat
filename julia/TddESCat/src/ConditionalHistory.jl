# A finite right-context language over the existing public receipt chain.
# Each training position has exactly the next PAID command. Missing edges
# cannot be filled by copying a command from a different position.
const HISTORY_PROGRAM_OWNER="ordered-history-program/current"

function history_program(rows,command,remaining;max_work=10000)
    n=length(rows)
    4<=n<=CONTEXT_SPAN && remaining>=2 || return (;status=:insufficient_history)
    first(command) in 1:6 || return (;status=:unavailable)
    input=last(rows).summary
    leads=action_contexts(rows,command,n,n-2)
    length(leads)>=2 || return (;status=:no_witness)
    # No branch, even in the alternative world, may train on the live input.
    states=Set(1:n-1)
    enabled=Dict(i=>Set([rows[i+1].command]) for i in 1:n-2)
    effects=Dict((i,rows[i+1].command)=>SuccessorScope(Set([i+1]),proven,true,
        Set([rows[i].event,rows[i+1].event])) for i in 1:n-2)
    labels=Dict(i=>Set([rows[i].detail]) for i in states)
    model=PlanningModel(states,enabled,effects,labels,Dict(rows[i].event=>rows[i].detail for i in states))
    path=action_path(rows)
    training=sort!([path.source;first.(path.edges[1:end-1])])
    work=DiscoveryWork(max_work)
    for lag in 0:min(3,first(leads)-1), field in (:command,:detail)
        key(i)=getproperty(rows[i-lag],field)
        values_at_start=key.(leads)
        (allequal(values_at_start) || key(n) ∉ values_at_start) && continue
        tasks=[(;model,roots=(i,),label=key(i)) for i in leads]
        work.remaining>0 || return (;status=:work_limit)
        plan=solve_public_family(tasks;purpose=:identify,max_work=work.remaining)
        plan.status==:work_limit && return (;status=:work_limit)
        work.remaining-=plan.work
        plan.status==:solved && 2<=plan.rank<=remaining || continue
        nodes=NamedTuple[]
        for id in sort!(collect(keys(plan.policy)))
            node=plan.policy[id]
            ports=sort!([i for (i,_) in node.belief])
            branches=[(;answer,next=node.children[answer]) for answer in sort!(collect(keys(node.children)))]
            push!(nodes,(;id,ports,node.rank,node.action,branches))
        end
        # Only a terminal branch is an answer. The key is a past public
        # reading and never a model, row or event identifier.
        material=(;version=2,scope="observed_continuations",before=last(rows).event,input,
            command,lag,field=string(field),leads,labels=values_at_start,training,nodes)
        definition=semantic_hash(material)
        obligation=(;definition,material,key=key(n),before=material.before,node=1,paid=String[],
            reads=sort!([training;material.before]))
        return (;status=:proposed,obligation,rank=plan.rank)
    end
    return (;status=:unresolved)
end

function history_program_node(o)
    semantic_hash(o.material)==o.definition || error("Conditional history program changed")
    return only(r for r in o.material.nodes if r.id==o.node)
end

function paid_history_continuation(o,before)
    isempty(o.paid) && return false
    o.before==before==last(o.paid) && allunique(o.paid) && o.node!=1 &&
        isdisjoint(o.paid,o.material.training) && issubset(o.paid,o.reads) &&
        0<history_program_node(o).rank<only(n.rank for n in o.material.nodes if n.id==1) ||
        error("Conditional history continuation lost its branch")
    return true
end

function live_history_continuation(index,before)
    saved=get(index.owners,HISTORY_PROGRAM_OWNER,nothing)
    (isnothing(saved) || HISTORY_PROGRAM_OWNER in index.invalid) && return nothing
    o=saved.origin.obligation
    o.before==before && isdisjoint(o.reads,index.invalid) && paid_history_continuation(o,before) || return nothing
    return o
end

function history_program_offer(agenda,obs,decision,before,remaining)
    agenda.previous>0 && remaining>0 || return nothing
    row=agenda.samples[agenda.previous]
    relation_ref(row)==before && row.next_context==relation_context(obs) || return nothing
    index=agenda.transitions.dependencies
    function propose(o)
        node=history_program_node(o)
        0<node.rank<=remaining && o.before==before && first(node.action) in obs.available_actions &&
            isdisjoint(o.reads,index.invalid) || return nothing
        j=findfirst(r->action_key(r.action)==node.action,decision.ranked)
        isnothing(j) && return nothing
        return (;decision.ranked[j].action,intent=:test_conditional_history,tests=NamedTuple[],o.reads,obligation=o)
    end
    saved=live_history_continuation(index,before)
    isnothing(saved) || return propose(saved)
    rows=context_prefix(agenda,before)
    length(rows)>=4 || return nothing
    options=NamedTuple[]
    commands=Set(action_key(item.action) for item in decision.ranked)
    for command in sort!(unique([r.command for r in rows[2:end-1]]))
        command in commands && first(command) in obs.available_actions || continue
        study=history_program(rows,command,remaining)
        study.status==:proposed || continue
        offer=propose(study.obligation)
        isnothing(offer) || push!(options,(;offer,study.rank))
    end
    return isempty(options) ? nothing : argmin(r->r.rank,options).offer
end

function history_program_step(o,actual,outside,event)
    current=history_program_node(o)
    finish(reason;next=nothing,continuation=nothing)=(;reason,next,continuation)
    isnothing(actual) && return finish(:history_program_unread)
    outside || return finish(:history_program_training_group)
    branch=findfirst(b->b.answer==actual,current.branches)
    isnothing(branch) && return finish(:history_program_unseen)
    next=current.branches[branch].next
    child=only(r for r in o.material.nodes if r.id==next)
    child.rank<current.rank || error("Non-decreasing history experiment")
    any(i->o.material.labels[i]==o.key,child.ports) || return finish(:history_program_refuted;next)
    child.rank==0 && return finish(:history_program_supported;next)
    continuation=merge(o,(;node=next,before=event,paid=[o.paid;event],reads=sort!([o.reads;event])))
    return finish(:history_branch_observed;next,continuation)
end

function history_program_readings!(index,contracts,pattern,groups,event,action)
    readings=Dict{String,NamedTuple}()
    # A different command, missed service or boundary ends this test. A
    # program cannot resume at a later coincidentally similar screen.
    forget_consumer!(index,HISTORY_PROGRAM_OWNER)
    for c in contracts
        q=get(c,:public_query,nothing)
        get(something(q,(;)),:kind,nothing)==:conditional_history || continue
        isempty(readings) || error("Multiple conditional histories in one dispatch")
        o=q.obligation
        o.before==c.before_ref && action==c.action && action_key(action)==history_program_node(o).action &&
            (isnothing(pattern) || (pattern.event==event && pattern.before==o.before)) ||
            error("History program lost its paid branch")
        obs=context_readout(pattern)
        actual=isnothing(obs) ? nothing : obs.detail
        outside=outside_confirmation_sources(groups,event,[o.material.training;o.paid])
        result=history_program_step(o,actual,outside,event)
        if !isnothing(result.continuation)
            origin=(;kind=:conditional_history,obligation=result.continuation)
            register_consumer!(index,HISTORY_PROGRAM_OWNER,origin;reads=result.continuation.reads)
        end
        observed=(;o.definition,o.node,actual,outside,result.next)
        readings[c.question]=(;status=isnothing(actual) ? :pending : :resolved,result.reason,observed)
    end
    return readings
end
