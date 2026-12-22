# All readers in this experiment come from the same public receipt. Group
# the actual joint labels, then project to what each partial read can see.
# A hidden field cannot be replaced with a prediction.
function lift_read_classes(model,roots,action,inputs)
    observed=observable_successors(model,roots,action)
    observed.complete && !isempty(observed.branches) || return nothing
    labels=sort!(collect(keys(observed.branches));by=repr)
    classes=NamedTuple[(;mask=7,labels=[label]) for label in labels]
    views=get(inputs,:views,nothing)
    if !isnothing(views)
        fields=Dict{eltype(labels),Tuple}()
        for targets in values(observed.branches),state in targets
            v=views[state]
            state==v.id || error("Different projection state ordering")
            key=semantic_hash((;v.frame,v.shape,v.actions))
            key in model.observations[state] || error("Detached joint response")
            fields[key]=(v.frame,v.shape,Tuple(v.actions))
        end
        for mask in 1:6
            grouped=Dict{Tuple,Vector{eltype(labels)}}()
            for label in labels
                key=Tuple(v for (i,v) in pairs(fields[label]) if !iszero(mask & (1<<(i-1))))
                push!(get!(Vector{eltype(labels)},grouped,key),label)
            end
            for group in sort!(collect(values(grouped));by=first)
                push!(classes,(;mask,labels=group))
            end
        end
    end
    push!(classes,(;mask=0,labels))
    return (;observed,classes)
end

# A factored root can bind one rule, but cannot pick a single convenient
# outcome of a multi-valued rule. Retain only that rule's original receipts.
function lift_rule_domains(proof)
    inputs=get(proof,:projected_inputs,(;))
    bindings=get(inputs,:bindings,())
    rows=Dict((r.state,r.action)=>r for r in bindings)
    result=Dict{Tuple,NamedTuple}()
    for (key,row) in rows
        binding=get(row,:binding,nothing)
        isnothing(binding) && continue
        full=rows[(1,row.action)]
        closed=complete_comparison_rules(full.edges,row.edges)
        reads=Set{String}([binding])
        for r in row.receipts
            r.rule==binding && union!(reads,r.reads)
        end
        for r in full.refuted
            ref=projected_refutation_dependency(r.event)
            haskey(proof.versions,ref) && push!(reads,ref)
        end
        result[key]=(;closed,reads=sort!(collect(reads)))
    end
    return result
end

# Use the original transition catalogue. Keep obligatory unknowns open
# by withholding the unsafe transition, never by declaring it impossible.
function guarded_lift_problem(model::PlanningModel{S,A,O},proof) where {S,A,O}
    inputs=get(proof,:projected_inputs,(;))
    boundary=get(inputs,:contact_boundary,nothing)
    goal=Set{S}(proof.goal)
    frontier=Set{S}(get(inputs,:frontier,()))
    protected=if !isnothing(boundary)
        rows=[(;maintain=r["maintain"],settled=r["settled"]) for r in boundary["rows"]]
        (;rows,scope=boundary["scope"])
    end
    hold(s)=isnothing(protected) ? true : protected.rows[s].maintain
    if !isnothing(protected)
        filter!(s->hold(s)===true && protected.rows[s].settled===true,goal)
        union!(frontier,(s for s in model.states if isnothing(hold(s)) ||
            s in proof.goal && isnothing(protected.rows[s].settled)))
    end
    effects=filter(model.effects) do item
        (state,_),step=item
        hold(state)===true && all(t->hold(t)===true,step.states) &&
            all(ref->haskey(model.versions,ref),step.dependencies)
    end
    guarded=length(effects)==length(model.effects) ? model :
        PlanningModel(model.states,model.enabled,effects,model.observations,model.versions)
    possible=possible_goal_states(model,Set{S}(proof.goal),frontier)
    return (;inputs,goal,frontier,protected,guarded,possible,hold)
end

# Repeated partial reads and probes frequently share a successor belief.
# Both the finite-policy and minimal-conflict readers use the same solution.
function lift_policy_reader(model,problem)
    (;goal,frontier,protected,guarded,possible,hold)=problem
    answers=Dict{Tuple,NamedTuple}()
    families=Dict{Tuple,NamedTuple}()
    function solve(cell)
        return get!(answers,Tuple(cell)) do
            current=Set(cell)
            lost=sort!(collect(setdiff(current,possible)))
            broken=filter(s->hold(s)===false,cell)
            if !isempty(lost) || !isempty(broken)
                return (;status=:lost,lost,broken,rank=nothing,tree=NamedTuple[])
            end
            graph=solve_policy(guarded,current,goal;abstract=false,root_frontier=true)
            node=get(graph.nodes,1,nothing)
            if !isnothing(node)
                finite_policy_certificate(model,node,current,goal) && obligation_certificate(node,protected) ||
                    error("Joint successor changed its required policy")
                return (;status=:solved,lost,broken,rank=graph.ranks[1],tree=family_tree(node))
            end
            open=graph.missing || graph.interrupted || any(b->!isdisjoint(b,frontier),graph.beliefs)
            return (;status=open ? :open : :conflict,lost,broken,rank=nothing,tree=NamedTuple[])
        end
    end
    function inspect(cell)
        status=solve(cell).status
        return status==:lost ? :conflict : status
    end
    function read(cell)
        return get!(families,Tuple(cell)) do
            control=solve(cell)
            family=policy_core_family(inspect,cell)
            (;states=cell,control...,family)
        end
    end
    return read
end

function lift_branch_outcomes(model,family,p,problem,read)
    info=lift_read_classes(model,family.states,p.action,problem.inputs)
    isnothing(info) && error("Lost complete lift responses")
    cells=NamedTuple[]
    table=Dict{Tuple,Int}()
    sources=Dict{eltype(family.states),Set{eltype(family.states)}}()
    for s in family.states,t in transition_view(model,s,p.action).states
        push!(get!(Set{eltype(family.states)},sources,t),s)
    end
    function continuation(targets)
        key=Tuple(sort!(collect(targets)))
        return get!(table,key) do
            result=read(collect(key))
            conflicts=map(result.family.cores) do core
                parents=sort!(collect(reduce(union,(sources[t] for t in core))))
                inherited=findall(c->issubset(c.core,parents),family.cores)
                (;core,parents,inherited,added=isempty(inherited))
            end
            push!(cells,(;result...,conflicts))
            length(cells)
        end
    end
    branches=map(info.classes) do observation
        targets=reduce(union,(info.observed.branches[x] for x in observation.labels))
        survivors=[s for s in family.states if any(t->s in sources[t],targets)]
        remaining=findall(c->issubset(c.core,survivors),family.cores)
        (;observation...,survivors,remaining,cell=continuation(targets))
    end
    return (;cells,branches)
end

# Do not grant control to an experiment. Even a solved cell only certifies
# a future policy inside this frozen projection, pending real receipt binding.
function assess_lift_successors(model,family,probes,proof,prefix)
    isempty(probes) && return probes
    problem=guarded_lift_problem(model,proof)
    rules=lift_rule_domains(proof)
    read=lift_policy_reader(model,problem)
    n=length(family.states)
    bound=get(problem.inputs,:prefix,nothing)
    remaining=isnothing(bound) ? nothing : bound.depth-length(prefix)-1
    return map(probes) do p
        if !isempty(rules)
            support=map(p.support) do row
                bound=get(rules,(row.state,p.action),nothing)
                isnothing(bound) ? row : merge(row,(;bound.reads))
            end
            p=merge(p,(;support,reads=sort!(unique([r for row in support for r in row.reads]))))
        end
        blocked=family.status!=:closed ? :pending_family :
            any(c->length(c.core)==1,family.cores) ? :missing_realization :
            isnothing(p.worst) ? :incomplete_response :
            any(s->!get(rules,(s,p.action),(;closed=true)).closed,family.states) ? :partial_rule :
            !p.usable ? :no_separation : nothing
        if !isnothing(blocked)
            return merge(p,(;usable=false,after=(;status=blocked)))
        end
        (;cells,branches)=lift_branch_outcomes(model,family,p,problem,read)
        lost=any(c->c.status==:lost,cells) || any(s->problem.hold(s)===false,family.states)
        solved=all(c->c.status==:solved,cells) && all(s->problem.hold(s)===true,family.states)
        partial=any(c->c.family.status!=:closed,cells)
        rank=solved ? maximum(c->c.rank,cells) : nothing
        certified=solved && (isnothing(remaining) || rank<=remaining)
        visible=filter(b->b.mask==7,branches)
        largest=maximum(b->length(b.survivors),visible)
        worst=maximum(b->length(b.survivors),branches)
        status=lost ? :necessary_loss : certified ? :common_policy : solved ? :deadline :
            partial ? :open : :no_common_policy
        after=(;status,cells,branches,remaining,rank,certified,partial,
            additional=maximum(c->count(r->r.added,c.conflicts),cells),
            unresolved=maximum(c->length(c.conflicts),cells),conditional=n-largest,guaranteed=n-worst,
            best=n-minimum(b->length(b.survivors),visible),bits_log2=[n,worst],readable_bits_log2=[n,largest],
            conditional_cores=length(family.cores)-p.worst,guaranteed_cores=0)
        return merge(p,(;usable=!lost,after))
    end
end

function lift_probe_order(p)
    after=p.after
    p.usable || return (1,)
    return (0,!after.certified,after.certified ? after.rank : 0,after.partial,after.unresolved,after.additional,
        -after.guaranteed,-after.conditional_cores,-after.conditional)
end
