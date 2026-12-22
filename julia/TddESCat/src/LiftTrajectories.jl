# Carry the whole family across a publicly silent prefix. Reuse the
# deterministic edge check of future_public_distinction on every member.
# A repeated *ordered* tuple has the same remaining discrimination task;
# two tuples that permute different bindings need not have the same cores.
function future_lift_order(route,p)
    a=p.after
    return (!a.certified,a.certified ? a.rank+length(route.path) : 0,a.partial,a.unresolved,a.additional,
        -a.guaranteed,-a.conditional_cores,-a.conditional,length(route.path))
end

function future_lift_distinctions(model::PlanningModel{S,A,O},family,interventions,probes,scope) where {S,A,O}
    any(p->p.usable,probes) && return nothing
    family.status==:closed && all(c->length(c.core)>1,family.cores) || return nothing
    proof=scope.proof
    problem=guarded_lift_problem(model,proof)
    horizon=get(problem.inputs,:prefix,nothing)
    frontier=problem.frontier
    root=family.states
    offsets=Dict(s=>i for (i,s) in pairs(root))
    nodes=NamedTuple[(;states=root,path=NamedTuple[])]
    seen=Set([Tuple(root)])
    tested=NamedTuple[]
    blocked=NamedTuple[]
    for (index,node) in enumerate(nodes)
        states=node.states
        domains=[(;state=s,commands=sort!(collect(intersect(get(model.enabled,s,Set{A}()),
            get(interventions,s,Set{A}())));by=repr)) for s in states]
        known=reduce(intersect,(Set(r.commands) for r in domains))
        open=!isdisjoint(frontier,states) || any(s->!haskey(model.enabled,s) || isnothing(problem.hold(s)),states) ||
            !issubset(common_actions(model,states),known)
        open && push!(blocked,(;index,action=nothing,reason=:open_scope))
        current=if index==1
            probes
        else
            cores=[(;core=[states[offsets[s]] for s in c.core]) for c in family.cores]
            local_family=(;states,cores,status=:closed)
            candidates=[lift_probe(model,local_family,a) for a in sort!(collect(known);by=repr)]
            at=[scope.prefix;node.path]
            assessed=assess_lift_successors(model,local_family,candidates,proof,at)
            sort!(assessed;by=lift_probe_order,alg=Base.Sort.MergeSort)
            push!(tested,(;index,states,node.path,cores,domains,probes=assessed))
            assessed
        end
        for p in current
            action=p.action
            if p.after.status in (:incomplete_response,:partial_rule)
                push!(blocked,(;index,action,reason=p.after.status))
                continue
            end
            p.after.status==:no_separation || continue
            if !isnothing(horizon) && length(scope.prefix)+length(node.path)+1>=horizon.depth
                push!(blocked,(;index,action,reason=:prefix_boundary))
                continue
            end
            edges=[public_deterministic_change(model,s,action) for s in states]
            if any(isnothing,edges) || !allequal(e.output for e in edges)
                push!(blocked,(;index,action,reason=:branching))
                continue
            end
            targets=[edge.next for edge in edges]
            allequal(targets) && continue
            if !allunique(targets)
                push!(blocked,(;index,action,reason=:partial_merge))
                continue
            end
            if any(t->problem.hold(t)!==true || !(t in problem.possible),targets) ||
                    any(s->problem.hold(s)!==true,states)
                push!(blocked,(;index,action,reason=:goal_or_preservation))
                continue
            end
            Tuple(targets) in seen && continue
            push!(seen,Tuple(targets))
            step=(;action,label=only(first(edges).output),states,targets)
            push!(nodes,(;states=targets,path=[node.path;step]))
        end
    end
    found=any(r->any(p->p.usable,r.probes),tested)
    status=found ? :separable : isempty(blocked) ? :no_path_in_scope : :open
    return (;status,tested,blocked)
end

# Replay the exact public route. A different route to the same unordered
# endpoint could silently interchange two explanations.
function joint_experiment_route(model::PlanningModel{S,A,O},roots,comparison,depth) where {S,A,O}
    path=comparison.trail
    failed(reason)=(;status=reason,policy=nothing)
    !isnothing(depth) && length(path)>depth && return failed("depth_limit")
    current=Set{S}(roots)
    steps=NamedTuple[]
    for edge in path
        action=Tuple(edge["action"])
        reply=observable_successors(model,current,action)
        reply.complete && length(reply.branches)==1 || return failed("incomplete")
        label,targets=only(reply.branches)
        label==edge["label"] || return failed("belief_changed")
        if haskey(edge,"states")
            current==Set(edge["states"]) && targets==Set(edge["targets"]) || return failed("belief_changed")
            for (s,t) in zip(edge["states"],edge["targets"])
                change=public_deterministic_change(model,s,action)
                !isnothing(change) && change.next==t || return failed("belief_changed")
            end
        end
        all(r->haskey(model.versions,r),reply.dependencies) || return failed("changed_version")
        push!(steps,(;current,action,label,reply.dependencies))
        current=targets
    end
    current==Set(comparison.belief) && !isempty(steps) || return failed("belief_changed")
    node=PolicyNode{S,A,O}(current,nothing,Dict(),Dict())
    for step in reverse(steps)
        versions=merge(node.dependencies,Dict(r=>model.versions[r] for r in step.dependencies))
        node=PolicyNode{S,A,O}(step.current,step.action,Dict(step.label=>node),versions)
    end
    return (;status="policy",policy=node)
end
