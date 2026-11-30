function factor_query(partition, query; max_work)
    positive_integer(max_work) || throw(ArgumentError("Invalid query budget"))
    representatives = Dict()
    agreed = Dict()
    disagreements = Dict()
    unresolved = Set()
    work = 0
    for state in sort!(collect(keys(partition));by=repr)
        work == max_work && break
        work += 1
        group = partition[state]
        value = get(query,state,nothing)
        if isnothing(value) || value === unknown_truth
            push!(unresolved,group)
        elseif !haskey(agreed,group)
            agreed[group] = value
            representatives[group] = state
        elseif !isequal(value,agreed[group]) && !haskey(disagreements,group)
            disagreements[group] = (left=representatives[group],right=state,
                left_value=agreed[group],right_value=value)
        end
    end
    complete = work == length(partition)
    sufficient = complete && isempty(disagreements) && isempty(unresolved)
    return (; sufficient, complete, work, values=sufficient ? agreed : Dict(), disagreements, unresolved)
end

function refine_partition(model::PlanningModel{S,A,O}, partition, queries; max_work) where {S,A,O}
    Set(keys(partition)) == model.states || throw(ArgumentError("Partition does not cover model scope"))
    positive_integer(max_work) || throw(ArgumentError("Invalid refinement budget"))
    states = sort!(collect(model.states);by=repr)
    classes = Dict(partition)
    reads = Set{String}()
    unresolved = Set{S}()
    work = 0
    while true
        updated = Dict{S,Int}()
        signatures = Dict()
        for state in states
            enabled = sort!(collect(common_actions(model,Set([state])));by=repr)
            own = [get(query,state,nothing) for query in queries]
            any(item->isnothing(item) || item === unknown_truth,own) && push!(unresolved,state)
            successors = []
            for action in enabled
                work == max_work && return (;partition=classes,complete=false,
                    reason="work_limit",reads,unresolved,work)
                work += 1
                scope = observable_successors(model,Set([state]),action)
                union!(reads,scope.dependencies)
                if !scope.complete
                    push!(unresolved,state)
                    push!(successors,(action,scope.reason))
                    continue
                end
                outputs = Set((observation,classes[target])
                    for (observation,targets) in scope.branches for target in targets)
                push!(successors,(action,sort!(collect(outputs);by=repr)))
            end
            signature = (classes[state],Tuple(own),Tuple(successors))
            updated[state] = get!(signatures,signature,length(signatures)+1)
        end
        # Each signature preserves its prior class, so unchanged cardinality establishes stability.
        if length(signatures) == length(Set(values(classes)))
            return (;partition=updated,complete=isempty(unresolved),
                reason=isempty(unresolved) ? "stable" : "unknown_values",reads,unresolved,work)
        end
        classes = updated
    end
end

function causal_square_witness(concrete::FiniteRelation, abstracted::FiniteRelation, partition, states)
    isempty(states) && return (truth=unknown_truth,witness=nothing)
    unknown = false
    for state in sort!(collect(states);by=repr)
        if !haskey(partition,state)
            unknown = true
            continue
        end
        low_scope = transition_view(concrete,state)
        high_scope = transition_view(abstracted,partition[state])
        if !low_scope.complete || !high_scope.complete || !all(t->haskey(partition,t),low_scope.states)
            unknown = true
            continue
        end
        low = Set(partition[t] for t in low_scope.states)
        high = high_scope.states
        if low != high || low_scope.failed != high_scope.failed
            return (truth=disproven,witness=(;state,low,high))
        end
    end
    unknown && return (truth=unknown_truth,witness=nothing)
    return (truth=proven, witness=nothing)
end

check_causal_square(concrete, abstracted, partition, states) =
    causal_square_witness(concrete, abstracted, partition, states).truth

# Publicly parameterized commands with the same verb may refine one abstract
# intervention. Their role and coordinate choices remain in rho at each input.
public_operation(action) = action
public_operation(action::Tuple{Int,Int,Int}) = first(action)

function projected_transition(scope,alpha)
    targets = Tuple(sort!(unique([alpha[t] for t in scope.states])))
    mass = nothing
    if !isnothing(scope.weights)
        isempty(targets) && return nothing
        mass = map(targets) do c
            subset = Set(t for t in scope.states if alpha[t] == c)
            return c=>transition_goal(scope,subset).mass
        end
        any(group->isnothing(last(group)),mass) && return nothing
    end
    return (scope.kind,targets,mass)
end

"""Check the state/action square for every underlying refinement and query.

The two relation graphs are compared in the same typed order domain. A
refinement must preserve both inclusions, all enabled commands, the
observation projection and any qualified mass on the mapped successors.
"""
function verify_control_map(model,quotient,alpha,rho,labels,queries;max_work=typemax(Int))
    work = 0
    states = sort!(collect(model.states);by=repr)
    facts = [factor_query(alpha,q;max_work=max(1,length(states))) for q in queries]
    all(f->f.sufficient,facts) || return (;truth=unknown_truth,facts,witness=:unresolved_query)
    for s in states
        c = alpha[s]
        low_observations = Set(labels[o] for o in model.observations[s])
        low_observations==quotient.observations[c] ||
            return (;truth=disproven,facts,witness=(state=s,reason=:observation))
        refinements = Set()
        for op in quotient.enabled[c]
            actions = get(rho,(s,op),())
            isempty(actions) && return (;truth=unknown_truth,facts,witness=(state=s,op,reason=:missing_refinement))
            high = transition_view(quotient,c,op)
            # Source and target are represented using their shared quotient
            # variable IDs. Exact typed sets are collision-independent.
            upper = order_value(:mechanism,"mapped-successor",[(c,op,t) for t in high.states])
            for action in actions
                work==max_work && return (;truth=unknown_truth,facts,witness=:work_limit,work)
                work+=1
                low = transition_view(model,s,action)
                low.domain==proven && low.complete && high.domain==proven && high.complete ||
                    return (;truth=unknown_truth,facts,witness=(state=s,action,reason=:open_intervention))
                lower = order_value(:mechanism,"mapped-successor",[(c,op,alpha[t]) for t in low.states])
                image = projected_transition(low,alpha)
                goal_mass = projected_transition(high,Dict(t=>t for t in high.states))
                if order_truth(lower,upper)!=proven || order_truth(upper,lower)!=proven ||
                        image!=goal_mass || low.failed!=high.failed
                    return (;truth=disproven,facts,witness=(state=s,action,op,reason=:transition,low=lower,high=upper))
                end
                push!(refinements,action)
            end
        end
        refinements == model.enabled[s] || return (;truth=disproven,facts,witness=(state=s,reason=:action_coverage))
    end
    return (;truth=proven,facts,witness=nothing,work)
end

"""Induce and validate a query- and intervention-preserving finite quotient.

Refinement starts with the public observation and named queries (including
goal membership). Each refinement checks every enabled intervention. Equal
action images may share an operation while their concrete refinements are
retained per input. No sample frequency serves as a transition probability.
"""
function induce_control_abstraction(model::PlanningModel{S,A,O},queries;max_work=typemax(Int),operation=public_operation,observation=identity,query_reads=String[]) where {S,A,O}
    positive_integer(max_work) || throw(ArgumentError("Invalid abstraction budget"))
    states = sort!(collect(model.states);by=repr)
    labels = Dict(o=>observation(o) for os in values(model.observations) for o in os)
    raw = Dict(s=>(Tuple(sort!(unique([labels[o] for o in get(model.observations,s,Set{O}())]);by=repr)),
        Tuple(get(q,s,nothing) for q in queries)) for s in states)
    unresolved = Set{S}(s for s in states if !haskey(model.enabled,s) || isempty(raw[s][1]) ||
        any(v->isnothing(v) || v === unknown_truth,(raw[s][1]...,raw[s][2]...)))
    reads = Set{String}(query_reads)
    revisions = NamedTuple[]
    groups = Dict()
    alpha = Dict(s=>get!(groups,raw[s],length(groups)+1) for s in states)
    early(reason) = (;status=:unknown,reason,alpha,reads,unresolved,revisions)
    work = 0
    while true
        updated = Dict{S,Int}()
        representatives = Dict{Int,S}()
        rho = Dict{Tuple{S,Int},Set{A}}()
        operation_ids = Dict()
        descriptions = Dict{S,Dict{Int,Any}}()
        empty!(groups)
        for s in states
            local_actions = Dict{Int,Any}()
            descriptions[s] = local_actions
            for a in sort!(collect(common_actions(model,[s]));by=repr)
                work == max_work && return early(:work_limit)
                work += 1
                scope = transition_view(model,s,a)
                union!(reads,scope.dependencies)
                if scope.domain != proven || !scope.complete || scope.failed || isempty(scope.states)
                    push!(unresolved,s)
                    continue
                end
                image = projected_transition(scope,alpha)
                if isnothing(image)
                    push!(unresolved,s)
                    continue
                end
                token = get!(operation_ids,(operation(a),image),length(operation_ids)+1)
                push!(get!(Set{A},rho,(s,token)),a)
                local_actions[token] = image
            end
            signature = (alpha[s],Tuple(sort!(collect(keys(local_actions)))))
            updated[s] = get!(groups,signature,length(groups)+1)
            representative = get!(representatives,alpha[s],s)
            if updated[representative] != updated[s] && s ∉ unresolved && representative ∉ unresolved
                left,right = keys(descriptions[representative]),keys(local_actions)
                for separating in sort!(collect(symdiff(Set(left),Set(right))))
                    loc = separating in left ? representative : s
                    push!(revisions,(left=representative,right=s,actions=copy(rho[(loc,separating)]),
                        reason=:intervention,source=loc,query=descriptions[loc][separating]))
                end
            end
        end
        isempty(unresolved) || return early(:incomplete_intervention)
        if length(Set(values(updated))) != length(Set(values(alpha)))
            alpha = updated
            continue
        end
        # Alpha class integers remain stable since both groupings are assigned
        # at the first representative in the same deterministic input order.
        alpha == updated || error("Noncanonical quotient numbering")
        domain = Set(values(alpha))
        enabled = Dict(c=>Set{Int}() for c in domain)
        observations = Dict{Int,Set{Any}}()
        effects = Dict{Tuple{Int,Int},SuccessorScope{Int}}()
        for s in states
            c = alpha[s]
            observations[c] = Set{Any}(labels[o] for o in model.observations[s])
            for (op,(kind,image,mass)) in descriptions[s]
                push!(enabled[c],op)
                refs = get!(effects,(c,op)) do
                    SuccessorScope(Set{Int}(image),proven,true,Set{String}();
                        kind,weights=isnothing(mass) ? nothing : Dict(mass))
                end
                for a in rho[(s,op)]
                    union!(refs.dependencies,transition_view(model,s,a).dependencies)
                end
            end
        end
        quotient = PlanningModel(domain,enabled,effects,observations,model.versions)
        certificate = verify_control_map(model,quotient,alpha,rho,labels,queries;max_work=max_work-work)
        certificate.truth==proven || return (;status=:unknown,reason=:unproved_mapping,alpha,reads,
            unresolved,revisions,certificate)
        return (;status=:qualified,alpha,rho,quotient,reads,revisions,work=work+certificate.work,labels,facts=certificate.facts,certificate)
    end
end

function lift_abstract_policy(model::PlanningModel{S,A,O},view,node,belief) where {S,A,O}
    all(s->view.alpha[s] in node.belief,belief) || return nothing
    versions = Dict(ref=>model.versions[ref] for ref in view.reads)
    branches = Dict{O,PolicyNode{S,A,O}}()
    isnothing(node.action) && return PolicyNode{S,A,O}(belief,nothing,branches,versions)
    refs = reduce(intersect,(get(view.rho,(s,node.action),Set{A}()) for s in belief))
    for a in sort!(collect(refs);by=repr)
        empty!(branches)
        step = observable_successors(model,belief,a)
        step.complete && all(label->haskey(node.branches,view.labels[label]),keys(step.branches)) || continue
        for (label,states) in step.branches
            child = lift_abstract_policy(model,view,node.branches[view.labels[label]],states)
            isnothing(child) && break
            branches[label] = child
        end
        length(branches) == length(step.branches) &&
            return PolicyNode{S,A,O}(belief,a,branches,versions)
    end
    return nothing
end
