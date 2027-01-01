# A protected endpoint cannot excuse an intermediate violation. Missing
# frames are not a universal proof over an empty path.
function process_protection(frames,protect)
    isempty(frames) && return unknown_truth
    DirectionalConditions.conjunction(protect(frame) for frame in frames)
end

# Goal regression keeps hidden explanation and concrete binding in the
# state. Branching is exclusively by the original public observation map.
function regress_observable_goal(model::PlanningModel{S,A,O},initial,goal;transition_check=nothing,
        complete_environment=false,max_work=nothing,depth=nothing) where {S,A,O}
    belief=Set{S}(initial)
    targets=Set{S}(goal)
    !isempty(belief) && issubset(belief,model.states) && issubset(targets,model.states) ||
        throw(ArgumentError("Empty or unbound goal query"))
    isnothing(depth) || (strict_integer(depth) && depth>=0) || throw(ArgumentError("Invalid depth"))
    rejected=NamedTuple[]
    guarded=Dict{Tuple{S,A},SuccessorScope{S}}()
    checks=Dict{Tuple{S,A,S},Truth}()
    isnothing(max_work) || positive_integer(max_work) || throw(ArgumentError("Invalid search budget"))
    labels=Dict{S,Set{O}}()
    # Unread public labels cannot distinguish hidden explanations.
    for (s,obs) in model.observations
        labels[s]=any(unresolved_mapping_value,obs) ? Set{O}() : obs
    end
    queue=sort!(collect(belief);by=repr)
    reached=copy(belief)
    check_limit=false
    for state in queue
        check_limit && break
        # A goal state can share a public label with a non-goal state.
        # Keep its successors until the whole belief has reached the goal.
        for cmd in sort!(collect(get(model.enabled,state,Set{A}()));by=repr)
            if !isnothing(max_work) && length(guarded)>=max_work
                check_limit=true
                break
            end
            scope=transition_view(model,state,cmd)
            if scope.domain!=proven || scope.failed ||
                    !all(k->haskey(model.versions,k),scope.dependencies)
                guarded[(state,cmd)]=SuccessorScope(scope.states,scope.domain,false,scope.dependencies;failed=true)
                continue
            end
            for dest in sort!(collect(scope.states);by=repr)
                answer=isnothing(transition_check) ? proven :
                    DirectionalConditions.value(transition_check(state,cmd,dest))
                checks[(state,cmd,dest)]=answer
                answer==proven || push!(rejected,(;state,cmd,dest,protection=answer))
            end
            protected=all(s->checks[(state,cmd,s)]==proven,scope.states)
            guarded[(state,cmd)]=protected ? scope : SuccessorScope(scope.states,scope.domain,false,
                scope.dependencies;failed=true,kind=scope.kind)
            if protected && scope.complete && all(s->!isempty(get(labels,s,())),scope.states)
                for s in sort!(collect(scope.states);by=repr)
                    if s ∉ reached
                        push!(queue,s)
                        push!(reached,s)
                    end
                end
            end
        end
    end
    safe=PlanningModel(model.states,model.enabled,guarded,labels,model.versions)

    common=sort!(collect(common_actions(safe,belief));by=repr)
    choices=Dict{S,Set{A}}(s=>Set{A}() for s in belief)
    branches=NamedTuple[]
    for state in sort!(collect(belief);by=repr),cmd in sort!(collect(get(safe.enabled,state,Set{A}()));by=repr)
        scope=transition_view(model,state,cmd)
        observed=observable_successors(safe,[state],cmd;goal=targets)
        hits=Set{S}()
        violations=Set{S}()
        unresolved=Set{S}()
        for dest in scope.states
            check=get(checks,(state,cmd,dest),unknown_truth)
            if scope.failed || !haskey(checks,(state,cmd,dest))
                push!(unresolved,dest)
            elseif dest ∉ targets || check==disproven
                push!(violations,dest)
            elseif check==unknown_truth
                push!(unresolved,dest)
            else
                push!(hits,dest)
            end
        end
        possible=scope.domain!=proven ? scope.domain :
            !isempty(hits) ? proven : scope.complete && !scope.failed && !isempty(scope.states) &&
            isempty(unresolved) ? disproven : unknown_truth
        guarantee=scope.domain!=proven ? scope.domain :
            !isempty(violations) ? disproven : observed.complete && !isempty(hits) ? proven : unknown_truth
        guarantee==proven && push!(choices[state],cmd)
        push!(branches,(;state,cmd,possible,guarantee,hits,violations,unresolved,observed.complete,
            observed.reason,observed.dependencies))
    end
    # Only a conflict at the first step. A distinguishing observation may
    # still make the joint goal attainable after another command.
    conflict=if all(!isempty,values(choices)) && isempty(reduce(intersect,values(choices)))
        lift_obstruction_family(choices;limit=something(max_work,128))
    end
    probes=isnothing(conflict) ? NamedTuple[] : [lift_probe(safe,conflict,a) for a in common]
    search=solve_policy(safe,belief,targets;root_frontier=true,abstract=false,max_work)
    steps=get(search.ranks,1,nothing)
    accepted=NamedTuple[]
    unfinished=NamedTuple[]
    for edge in first(search.edges)
        (check_limit || search.interrupted) && break
        unknown=[label for (label,i) in edge.children if !haskey(search.ranks,i)]
        if !isempty(unknown)
            push!(unfinished,(;edge.action,unknown))
            continue
        end
        rank=1+maximum(search.ranks[i] for i in values(edge.children))
        isnothing(depth) || rank<=depth || continue
        children=Dict{O,PolicyNode{S,A,O}}(label=>search.nodes[i] for (label,i) in edge.children)
        deps=Dict(k=>safe.versions[k] for k in edge.dependencies)
        for child in values(children)
            merge!(deps,child.dependencies)
        end
        root=PolicyNode{S,A,O}(belief,edge.action,children,deps)
        finite_policy_certificate(safe,root,belief,targets) || error("Unverified first action")
        push!(accepted,(;edge.action,rank,policy=root))
    end
    policy=get(search.nodes,1,nothing)
    interrupted=check_limit || search.interrupted
    status=interrupted ? :incomplete :
        isnothing(policy) ? (search.missing ? :unresolved : :no_common_policy) :
        !isnothing(depth) && steps>depth ? :depth_limit :
        iszero(steps) ? :achieved : :policy
    if status==:achieved
        finite_policy_certificate(safe,policy,belief,targets) || error("Policy failed guarded replay")
    elseif status==:policy
        any(r->r.action==policy.action && r.rank==steps,accepted) || error("Policy not certified")
    else
        policy=nothing
        steps=nothing
        empty!(accepted)
    end
    (;status,policy,steps,accepted,branches,unfinished,rejected,conflict,probes,
      scope=complete_environment ? :closed_model : :candidate_family,
      work=search.work,checked=length(guarded),interrupted)
end
"""
Interpret the *frozen* directional predictions as a one-step goal model.
A statement which made no forecast remains open. Every competing
explanation must be able to use the same complete public command.
"""
function regress_observable_goal(ledger::DirectionalConditions.Ledger,ticket;
        binding,effect,explanation=r->r.needs,max_work=nothing)
    dc=DirectionalConditions
    data=ticket.data
    semantic_hash(data)==ticket.seal==ledger.pending && data.serial==ledger.serial ||
        throw(ArgumentError("Stale goal opportunity"))
    rows=filter(r->r.binding==binding && r.effect==effect,data.records)
    isempty(rows) && return (;status=:unbound,commands=NamedTuple[],answer=nothing)
    domain=Set(r.command for r in rows)
    menu=filter(in(domain),data.menu)
    identities=sort!(unique(explanation.(rows)))
    n=length(identities)
    label_to_id=Dict(x=>i for (i,x) in pairs(identities))
    success=n+1
    failure=n+2
    initial=Set(1:n)
    enabled=Dict(i=>Set(menu) for i in initial)
    labels=Dict(i=>Set(["before"]) for i in initial)
    labels[success]=Set(["observed"])
    labels[failure]=Set(["absent"])
    effects=Dict{Tuple{Int,DirectionalConditions.Command},SuccessorScope{Int}}()
    versions=Dict{String,String}()
    for r in rows
        state=label_to_id[explanation(r)]
        key=(state,r.command)
        haskey(effects,key) && throw(ArgumentError("Ambiguous binding within a goal explanation"))
        holds=r.expects && !isempty(dc.active(ledger,r.ensures))
        denied=r.excludes && !isempty(dc.active(ledger,r.needs))
        holds && denied && error("Contradictory forecast")
        if holds || denied
            source=holds ? r.ensures : r.needs
            versions[source]=ticket.seal
            effects[key]=SuccessorScope(Set([holds ? success : failure]),proven,true,Set([source]))
        end
    end
    model=PlanningModel(Set(1:failure),enabled,effects,labels,versions)
    answer=regress_observable_goal(model,initial,Set([success]);depth=1,max_work)
    commands=map(menu) do cmd
        cases=filter(r->r.cmd==cmd,answer.branches)
        witnesses=[identities[r.state] for r in cases if r.possible==proven]
        ruled_out=[identities[r.state] for r in cases if r.possible==disproven]
        open=[identities[r.state] for r in cases if r.possible==unknown_truth]
        status=any(r->r.action==cmd,answer.accepted) ? :guaranteed_in_family :
            length(ruled_out)==n ? :impossible_in_family : !isempty(witnesses) ? :possible_only : :unknown
        (;cmd,status,witnesses,ruled_out,open)
    end
    (;answer.status,commands,answer)
end
