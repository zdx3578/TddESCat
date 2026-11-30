# Verify finite task scope on a graph of confirmed original public occurrences.
# A closed edge here states which reply a logged request received.
include("audit_partial_public_queries.jl")

function audit_task_scope(paths,limit)
    episodes=Vector{Vector{NamedTuple}}()
    for path in paths
        pinned_source(path)
        entries=NamedTuple[]
        each_receipt(e->push!(entries,e),path,limit)
        push!(episodes,entries)
    end
    key(e)=e.event["event_id"]
    feature(o)=(o.game_id,o.levels_completed,o.state,Tuple(sort(o.available_actions)))
    candidates=Dict{Any,Vector{Tuple{Int,Int}}}()
    for (g,episode) in enumerate(episodes),i in 1:length(episode)-1
        a,b=episode[i],episode[i+1]
        o,n=a.observation,b.observation
        n.action["id"]==0 && continue
        T.receipt_query_boundary(o,n).reason==:continuous || continue
        id=(feature(o),feature(n),T.action_key(n.action))
        push!(get!(Vector{Tuple{Int,Int}},candidates,id),(g,i))
    end
    eligible=filter(v->length(unique(first.(v)))>=2,collect(values(candidates)))
    isempty(eligible) && error("Original archives lack two independent compatible logged occurrences")
    row=first(sort!(eligible;by=v->minimum(last,v)))
    a=first(row);b=first(x for x in row if first(x)!=first(a))
    selected=[a,b]
    roots=Set(key(episodes[g][i]) for (g,i) in selected)
    goals=Set(key(episodes[g][i+1]) for (g,i) in selected)
    states=Set{String}()
    enabled=Dict{String,Set{T.ConcreteAction}}()
    effects=Dict{Tuple{String,T.ConcreteAction},T.SuccessorScope{String}}()
    obs=Dict{String,Set{String}}()
    versions=Dict{String,String}()
    for entries in episodes
        for e in entries
            push!(states,key(e))
            obs[key(e)]=Set([T.content_hash(T.JSON.json(feature(e.observation)))])
        end
        for (e,next) in zip(entries,Iterators.drop(entries,1))
            s=key(e); t=key(next); action=T.action_key(next.observation.action)
            next.observation.action["id"]==0 && continue
            declared=Set((id,-1,-1) for id in e.observation.available_actions if id!=6)
            action[1] in e.observation.available_actions || continue
            push!(declared,action)
            enabled[s]=declared
            ref="observed-action-"*s
            versions[ref]=t
            effects[(s,action)]=T.SuccessorScope(Set([t]),T.proven,true,Set([ref]);kind=:total)
        end
    end
    model=T.PlanningModel(states,enabled,effects,obs,versions)
    query=Dict(s=>(s in goals) for s in states)
    view=T.induce_control_abstraction(model,[query];roots,goals)
    @assert view.status==:qualified && view.certificate.truth==T.proven
    domain=view.task_scope
    @assert domain.state_scope==union(roots,goals) && !isempty(domain.outside)
    for s in roots
        actual=only(domain.intervention_scope[s])
        @assert T.transition_view(model,s,actual).states ⊆ goals
        unresolved=setdiff(enabled[s],[actual])
        @assert all(a->any(b->b.reason==:open_successor && b.state==s && b.action==a,domain.boundary),unresolved)
    end
    solved=T.solve_policy(model,roots,goals)
    @assert !isnothing(solved.policy) && T.finite_policy_certificate(model,solved.policy,roots,goals)
    @assert solved.backend=="validated_quotient"
    @assert all(s->solved.policy.action in enabled[s],roots)
    entries=Dict(key(e)=>e for episode in episodes for e in episode)
    labels=Dict(o=>(;observation=o) for values in Base.values(obs) for o in values)
    record=(;abstraction=T.public_mapping_record(view,labels,String[];observation_query="game_level_status_legal_actions"),
        states=[(;id=s,frame_sha256=T.frame_key(last(entries[s].observation.frames)),
            actions=sort(entries[s].observation.available_actions),goal=s in goals,
            observation=only(obs[s])) for s in sort!(collect(states))],
        edges=[(;before=s,action,after=only(e.states),reads=[s,only(e.states)])
            for ((s,action),e) in effects],root=first(sort!(collect(roots))))
    return (;inputs=paths,model=record,events=length(states),roots=sort!(collect(roots)),goals=sort!(collect(goals)),
        defined_actions=[(;state=s,action=only(domain.intervention_scope[s])) for s in roots],
        local_states=length(domain.state_scope),classes=length(view.quotient.states),
        external_states=length(domain.outside),open_edges=count(b->b.reason==:open_successor,domain.boundary),
        lifted=solved.policy.action,original_scope="only_confirmed_successors_of_these_logged_requests")
end

length(ARGS)>=3 || error("Usage: MAX_COMMANDS ORIGINAL_PUBLIC ORIGINAL_PUBLIC [...]")
println(T.JSON.json(audit_task_scope(ARGS[2:end],parse(Int,first(ARGS)))))
