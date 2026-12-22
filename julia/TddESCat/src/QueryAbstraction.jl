unresolved_mapping_value(value) = isnothing(value) || ismissing(value) || value === unknown_truth

observation_class_key(candidate,signature,complete) = complete ? (true,signature) : (false,candidate)

function dynamic_transition(row)
    unresolved_mapping_value(row) && return nothing
    row.legal === false && return (;legal=false,output=nothing,next=nothing)
    row.legal === true || throw(ArgumentError("A declared change needs a known legality"))
    return (;legal=true,output=row.output,next=row.next)
end

function dynamic_change_difference(left,right,class)
    (isnothing(left) || isnothing(right)) && return (;kind=:unknown,left,right)
    left.legal != right.legal && return (;kind=:legality,left=left.legal,right=right.legal)
    left.legal || return (;kind=:agree,left=nothing,right=nothing)
    read_output = !unresolved_mapping_value(left.output) && !unresolved_mapping_value(right.output)
    read_output && !isequal(left.output,right.output) && return (;kind=:output,left=left.output,right=right.output)
    a = unresolved_mapping_value(left.next) ? nothing : class(left.next)
    b = unresolved_mapping_value(right.next) ? nothing : class(right.next)
    read_next = !unresolved_mapping_value(a) && !unresolved_mapping_value(b)
    read_next && !isequal(a,b) && return (;kind=:successor,left=left.next,right=right.next)
    kind = read_output && read_next ? :agree : :unknown
    return (;kind,left=nothing,right=nothing)
end

"""Find a difference under the same declared change. Unread outcomes remain open."""
function dynamic_distinction(left,right,labels,transition;class=identity)
    pending = false
    for label in labels
        a = dynamic_transition(transition(left,label))
        b = dynamic_transition(transition(right,label))
        result = dynamic_change_difference(a,b,class)
        if result.kind == :unknown
            pending = true
        elseif result.kind != :agree
            return (;status=:distinguished,witness=(;label,result...))
        end
    end
    return (;status=pending ? :unresolved : :agree,witness=nothing)
end

function dynamic_partition_round(states::AbstractVector{S},previous,signatures,unresolved) where S
    groups = Dict{Any,Int}()
    updated = Dict{S,Int}()
    representatives = Dict{Any,S}()
    split = Tuple{S,S}[]
    for state in states
        parent = previous[state]
        key = observation_class_key(state,(parent,signatures(state)),state ∉ unresolved)
        updated[state] = get!(groups,key,length(groups)+1)
        first_state = get!(representatives,parent,state)
        if updated[first_state] != updated[state] && first_state ∉ unresolved && state ∉ unresolved
            push!(split,(first_state,state))
        end
    end
    return (;updated,split)
end

function dynamic_formula(left,right,queries,labels,transition,depth)
    first_read,second_read = queries[left],queries[right]
    if !unresolved_mapping_value(first_read) && !unresolved_mapping_value(second_read) && !isequal(first_read,second_read)
        return (;kind=:query,left=first_read,right=second_read)
    end
    depth == 0 && return nothing
    for label in labels
        a,b = transition(left,label),transition(right,label)
        here = dynamic_change_difference(a,b,_ -> ())
        here.kind in (:output,:legality) && return (;label,here...)
        if here.kind == :agree && a.legal && !isequal(a.next,b.next) && haskey(queries,a.next) && haskey(queries,b.next)
            next = dynamic_formula(a.next,b.next,queries,labels,transition,depth-1)
            isnothing(next) || return (;kind=:successor,label,left=a.next,right=b.next,continuation=next)
        end
    end
    return nothing
end

"""Refine a declared state domain under fixed change labels and necessary queries."""
function dynamic_state_partition(states,labels,query,transition;complete_domain=false,max_work=typemax(Int))
    order = sort!(collect(states);by=repr)
    actions = sort!(collect(labels);by=repr)
    !isempty(order) && allunique(order) && allunique(actions) && !any(unresolved_mapping_value,order) &&
        positive_integer(max_work) ||
        throw(ArgumentError("Invalid dynamic state or change domain"))
    values_at = Dict(state=>query(state) for state in order)
    unresolved = Set{eltype(order)}(state for state in order if unresolved_mapping_value(values_at[state]))
    classes = Dict(state=>1 for state in order)
    initial = dynamic_partition_round(order,classes,state->values_at[state],unresolved)
    partition = initial.updated
    splits = NamedTuple[]
    for (left,right) in initial.split
        formula = dynamic_formula(left,right,values_at,actions,transition,0)
        push!(splits,(;left,right,round=0,formula))
    end
    edges = Dict{Tuple{eltype(order),eltype(actions)},Any}()
    work = 0
    for state in order, label in actions
        work == max_work && return (;partition,status=:work_limit,complete=false,coarsest=false,splits,unresolved,work)
        work += 1
        row = dynamic_transition(transition(state,label))
        edges[(state,label)] = row
        if isnothing(row) || row.legal && (unresolved_mapping_value(row.output) || !haskey(partition,row.next))
            push!(unresolved,state)
        end
    end
    cached(state,label) = edges[(state,label)]
    for round in 1:length(order)
        function signatures(state)
            # The ordered signature is built once and never mutated. Its
            # length and which updates are legal vary with the data. Encoding
            # all of those choices in a Tuple type compiled a separate
            # dictionary insertion for each proof/legality pattern.
            result=Any[]
            sizehint!(result,length(actions))
            for label in actions
                edge = cached(state,label)
                push!(result,isnothing(edge) || !edge.legal ? edge : (edge.output,get(partition,edge.next,nothing)))
            end
            return result
        end
        next = dynamic_partition_round(order,partition,signatures,unresolved)
        for (left,right) in next.split
            formula = dynamic_formula(left,right,values_at,actions,cached,round)
            isnothing(formula) || push!(splits,(;left,right,round,formula))
        end
        stable = length(Set(values(next.updated))) == length(Set(values(partition)))
        partition = next.updated
        if stable
            complete = complete_domain && isempty(unresolved)
            return (;partition,status=complete ? :stable : :unresolved,complete,coarsest=complete,splits,unresolved,work)
        end
    end
    error("Finite refinement did not stabilize")
end

"""Find the first proved split of a prior class without pairing all states.
An unread state is compatible with both cells, never an extra hidden answer.
"""
function possible_query_cells(states,query,classes)
    positive,negative,unread=Int[],Int[],Int[]
    representative=Dict{Any,Int}()
    split=nothing
    for state in states
        value=get(query,state,nothing)
        if unresolved_mapping_value(value)
            push!(unread,state)
            continue
        end
        value isa Bool || throw(ArgumentError("Planning predicate must be boolean or unread"))
        push!(value ? positive : negative,state)
        if isnothing(split)
            other=get!(representative,classes[state],state)
            query[other]==value || (split=(other,state))
        end
    end
    return (;positive,negative,unread,split)
end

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
        if unresolved_mapping_value(group) || unresolved_mapping_value(value)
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
        signatures = Dict{S,Any}()
        for state in states
            enabled = sort!(collect(common_actions(model,Set([state])));by=repr)
            own = [get(query,state,nothing) for query in queries]
            any(unresolved_mapping_value,own) && push!(unresolved,state)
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
            signatures[state] = (Tuple(own),Tuple(successors))
        end
        round = dynamic_partition_round(states,classes,state->signatures[state],unresolved)
        if length(Set(values(round.updated))) == length(Set(values(classes)))
            return (;partition=round.updated,complete=isempty(unresolved),
                reason=isempty(unresolved) ? "stable" : "unknown_values",reads,unresolved,work)
        end
        classes = round.updated
    end
end

# Keep the lower bounds even when a side is open. An observed output excluded
# by the other side's complete contract already refutes preservation.
function mapped_support(low,high,alpha,source,op)
    missing = Set(t for t in low.states if unresolved_mapping_value(get(alpha,t,nothing)))
    mapped = Set(alpha[t] for t in low.states if t ∉ missing)
    # The finite comparison at a fixed (source,op) uses one shared coordinate
    # for each distinct typed successor. Replay the original values via targets;
    # a Symbol, a string and a user-defined state need no JSON coercion.
    targets = sort!(collect(union(mapped,high.states));by=repr)
    slots = Dict(t=>i for (i,t) in enumerate(targets))
    triples(values) = [(1,1,slots[t]) for t in values]
    domain = string("mapped-successor ",repr((source,op,targets)))
    lower_closed = low.domain == proven && low.complete && isempty(missing)
    upper_closed = high.domain == proven && high.complete
    lower = order_value(:mechanism,domain,triples(mapped);
        possible=lower_closed ? triples(mapped) : nothing)
    upper = order_value(:mechanism,domain,triples(high.states);
        possible=upper_closed ? triples(high.states) : nothing)
    comparisons = (order_truth(lower,upper),order_truth(upper,lower))
    failed = low.failed != high.failed && (low.failed ? upper_closed : lower_closed)
    truth = if low.domain != proven || high.domain != proven
        unknown_truth
    elseif disproven in comparisons || failed
        disproven
    elseif lower_closed && upper_closed && all(==(proven),comparisons)
        proven
    else
        unknown_truth
    end
    return (;truth,lower,upper,mapped,missing,source,op,targets,concrete=low.states,abstracted=high.states,
        concrete_failed=low.failed,abstract_failed=high.failed,reads=union(low.dependencies,high.dependencies))
end

function causal_square_witness(concrete::FiniteRelation, abstracted::FiniteRelation, partition, states)
    isempty(states) && return (truth=unknown_truth,witness=nothing)
    pending = nothing
    targets = Dict(s=>c for (s,c) in partition if c in abstracted.target)
    for state in sort!(collect(states);by=repr)
        class = get(partition,state,nothing)
        if unresolved_mapping_value(class) || class ∉ abstracted.source
            isnothing(pending) && (pending=(;state,reason=:missing_state_mapping,class))
            continue
        end
        low = transition_view(concrete,state)
        high = transition_view(abstracted,class)
        support = mapped_support(low,high,targets,class,nothing)
        witness = (;state,class,low=support.mapped,high=support.abstracted,
            reason=support.truth==disproven ? :transition : :open_intervention,support)
        support.truth==disproven && return (;truth=disproven,witness)
        support.truth==unknown_truth && isnothing(pending) && (pending=witness)
    end
    return isnothing(pending) ? (truth=proven,witness=nothing) : (truth=unknown_truth,witness=pending)
end

check_causal_square(concrete, abstracted, partition, states) =
    causal_square_witness(concrete, abstracted, partition, states).truth

# Publicly parameterized commands with the same verb may refine one abstract
# intervention. Their role and coordinate choices remain in rho at each input.
public_operation(action) = action
public_operation(action::Tuple{Int,Int,Int}) = first(action)

function executable_abstraction_split(model,left,right)
    witnesses = NamedTuple[]
    for action in sort!(collect(common_actions(model,[left,right]));by=repr)
        l = observable_successors(model,[left],action)
        r = observable_successors(model,[right],action)
        l.complete && r.complete || continue
        a,b = Set(keys(l.branches)),Set(keys(r.branches))
        a==b && continue
        domain=union(a,b)
        facts=[(;input,targets=Set([label]),quantifier=:exists,answer=label in accepted ? proven : disproven,
            reads=dependencies) for (input,accepted,dependencies) in ((left,a,l.dependencies),(right,b,r.dependencies))
            for label in domain]
        bounds=constrain_relation(finite_relation([left,right],domain,();complete=false),facts)
        bounds.unique || error("Complete public singleton queries did not determine the response relation")
        lread,rread=bounds.required[left],bounds.required[right]
        push!(witnesses,(;action,left=sort!(collect(lread);by=repr),right=sort!(collect(rread);by=repr),
            guaranteed=isdisjoint(lread,rread),reads=sort!(collect(union(l.dependencies,r.dependencies)))))
    end
    return witnesses
end

function public_deterministic_change(model::PlanningModel{S,A,O},state,action) where {S,A,O}
    scope = transition_view(model,state,action)
    scope.domain == proven && scope.complete && !scope.failed && length(scope.states) == 1 || return nothing
    (isnothing(scope.weights) || transition_goal(scope,scope.states).mass == 1) || return nothing
    target = only(scope.states)
    output = get(model.observations,target,Set{O}())
    length(output) == 1 && !unresolved_mapping_value(only(output)) || return nothing
    return (;legal=true,output=(only(output),),next=target,reads=scope.dependencies)
end

function future_public_distinction(model::PlanningModel{S,A},left,right,queries;
                                   accept=nothing,prefix=nothing,depth=nothing) where {S,A}
    internal = nothing
    nodes = Tuple{S,S}[(left,right)]
    levels = Int[0]
    parents = Int[0]
    steps = NamedTuple[]
    seen = Set(nodes)
    function evidence(index,last_step,answer)
        trace = NamedTuple[last_step]
        while parents[index] != 0
            push!(trace,steps[index-1])
            index = parents[index]
        end
        reverse!(trace)
        refs = sort!(unique([ref for row in trace for ref in Iterators.flatten((row.left_reads,row.right_reads))]))
        return (;steps=trace,distinction=answer,reads=refs,
            versions=Dict(ref=>get(model.versions,ref,nothing) for ref in refs),qualification=:declared_model)
    end
    for (i,(first_state,second_state)) in enumerate(nodes)
        !isnothing(depth) && levels[i]>=depth && continue
        for action in sort!(collect(common_actions(model,[first_state,second_state]));by=repr)
            a = public_deterministic_change(model,first_state,action)
            b = public_deterministic_change(model,second_state,action)
            (isnothing(a) || isnothing(b)) && continue
            readings(state,_) = state == first_state ? a : b
            answer = dynamic_distinction(first_state,second_state,(action,),readings;class=_ -> ())
            step = (;action,left=first_state,right=second_state,left_successor=a.next,right_successor=b.next,
                left_output=a.output,right_output=b.output,left_reads=sort!(collect(a.reads)),right_reads=sort!(collect(b.reads)))
            if answer.status == :distinguished
                if i!=1
                    trial=evidence(i,step,answer.witness)
                    (isnothing(accept) || accept(trial)) && return trial
                end
                continue
            end
            for (index,query) in enumerate(queries)
                l,r = get(query,a.next,nothing),get(query,b.next,nothing)
                (unresolved_mapping_value(l) || unresolved_mapping_value(r) || isequal(l,r)) && continue
                # An internal split can justify a representation change but
                # cannot close the search for a later observable experiment.
                if isnothing(internal)
                    internal=evidence(i,step,(;kind=:query,index,left=l,right=r))
                end
                break
            end
            pair = (a.next,b.next)
            isequal(pair[1],pair[2]) && continue
            if isnothing(accept)
                pair in seen && continue
                push!(seen,pair)
            else
                # Distinct prefixes can carry different receipts and commands
                # to the same pair. Suppress only cycles on this exact path.
                j=i
                while j!=0 && nodes[j]!=pair
                    j=parents[j]
                end
                j==0 || continue
                !isnothing(prefix) && !prefix(step,levels[i]+1) && continue
            end
            push!(nodes,pair)
            push!(levels,levels[i]+1)
            push!(parents,i)
            push!(steps,step)
        end
    end
    return internal
end

function projected_transition(scope,alpha)
    scope.domain == proven && scope.complete || return nothing
    all(t -> !unresolved_mapping_value(get(alpha,t,nothing)),scope.states) || return nothing
    targets = Tuple(sort!(unique([alpha[t] for t in scope.states]);by=repr))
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
    strict_integer(max_work) && max_work >= 0 || throw(ArgumentError("Invalid mapping budget"))
    states = sort!(collect(model.states);by=repr)
    classes = Dict(s=>alpha[s] for s in states if !unresolved_mapping_value(get(alpha,s,nothing)) &&
        alpha[s] in quotient.states)
    work = 0
    facts = NamedTuple[]
    pending = nothing
    answer(truth,witness) = (;truth,facts,witness,work)
    if isempty(states)
        record_operation!("planning","empty_abstraction",1) do
            (;states,query_count=length(queries),truth=string(unknown_truth),consumer="verify_control_map")
        end
        return answer(unknown_truth,:empty_scope)
    end
    for (index,query) in enumerate(queries)
        work == max_work && return answer(unknown_truth,:work_limit)
        fact = factor_query(classes,query;max_work=max_work-work)
        push!(facts,fact)
        work += fact.work
        if !isempty(fact.disagreements)
            class = first(sort!(collect(keys(fact.disagreements));by=repr))
            return answer(disproven,merge((reason=:query_disagreement,query=index,class),
                fact.disagreements[class]))
        end
        fact.complete || return answer(unknown_truth,:work_limit)
        if !isempty(fact.unresolved) && isnothing(pending)
            pending = (reason=:unresolved_query,query=index,classes=fact.unresolved)
        end
    end
    for s in states
        if !haskey(classes,s)
            isnothing(pending) && (pending=(state=s,reason=:missing_state_mapping))
            continue
        end
        c = classes[s]
        raw = get(model.observations,s,nothing)
        high_obs = get(quotient.observations,c,nothing)
        if isnothing(raw) || isempty(raw) || isnothing(high_obs) || isempty(high_obs)
            isnothing(pending) && (pending=(state=s,class=c,reason=:unobserved_state))
        else
            missing_labels = Set(o for o in raw if unresolved_mapping_value(get(labels,o,nothing)))
            low_obs = Set(labels[o] for o in raw if o ∉ missing_labels)
            known_high = Set(o for o in high_obs if !unresolved_mapping_value(o))
            if (length(known_high)==length(high_obs) && !issubset(low_obs,known_high)) ||
                    (isempty(missing_labels) && !issubset(known_high,low_obs))
                return answer(disproven,(state=s,class=c,reason=:observation,concrete=raw,
                    mapped=low_obs,abstracted=high_obs))
            end
            if (!isempty(missing_labels) || length(known_high)!=length(high_obs)) && isnothing(pending)
                pending=(state=s,class=c,reason=:missing_observation_mapping,missing_labels)
            end
        end
        if !haskey(model.enabled,s) || !haskey(quotient.enabled,c)
            isnothing(pending) && (pending=(state=s,class=c,reason=:unknown_actions))
            continue
        end
        refinements = Set()
        complete_refinements = true
        for op in sort!(collect(quotient.enabled[c]);by=repr)
            actions = get(rho,(s,op),())
            if unresolved_mapping_value(actions) || isempty(actions)
                complete_refinements = false
                isnothing(pending) && (pending=(state=s,op=op,reason=:missing_refinement))
                continue
            end
            high = transition_view(quotient,c,op)
            for action in sort!(collect(actions);by=repr)
                work == max_work && return answer(unknown_truth,:work_limit)
                work += 1
                action in model.enabled[s] || return answer(disproven,
                    (state=s,class=c,action=action,op=op,reason=:unavailable_refinement))
                push!(refinements,action)
                low = transition_view(model,s,action)
                support = mapped_support(low,high,classes,c,op)
                witness = (state=s,class=c,action=action,op=op,reason=:transition,
                    low=support.lower,high=support.upper,support=support)
                support.truth == disproven && return answer(disproven,witness)
                if support.truth != proven
                    isnothing(pending) && (pending=merge(witness,(reason=:open_intervention,)))
                    continue
                end
                low.kind != high.kind && return answer(disproven,merge(witness,
                    (reason=:effect_scope,concrete_kind=low.kind,abstract_kind=high.kind)))
                # A missing or unfinished distribution is not a negative observation.
                if !isnothing(low.weights) || !isnothing(high.weights)
                    image = projected_transition(low,classes)
                    upper_image = projected_transition(high,Dict(t=>t for t in high.states))
                    if isnothing(image) || isnothing(upper_image) || isnothing(image[3]) || isnothing(upper_image[3])
                        isnothing(pending) && (pending=merge(witness,(reason=:unresolved_mass,)))
                    elseif image[3] != upper_image[3]
                        return answer(disproven,merge(witness,(reason=:probability,
                            concrete_mass=image[3],abstract_mass=upper_image[3])))
                    end
                end
            end
        end
        if complete_refinements && refinements != model.enabled[s]
            return answer(disproven,(state=s,class=c,reason=:action_coverage,
                refinements=refinements,enabled=model.enabled[s]))
        end
    end
    return isnothing(pending) ? answer(proven,nothing) : answer(unknown_truth,pending)
end

"""Induce and validate a query- and intervention-preserving finite quotient.

Refinement starts with the public observation and named queries (including
goal membership). Each refinement checks every enabled intervention. Equal
action images may share an operation while their concrete refinements are
retained per input. No sample frequency serves as a transition probability.
"""
function task_abstraction_domain(model::PlanningModel{S,A,O},roots,goals,queries,observation) where {S,A,O}
    known(s)=!isempty(get(model.observations,s,Set{O}())) &&
        all(o->!unresolved_mapping_value(observation(o)),model.observations[s]) &&
        all(q->!unresolved_mapping_value(get(q,s,nothing)),queries)
    states=Set{S}(roots)
    queue=collect(states)
    enabled=Dict{S,Set{A}}()
    edges=Dict{Tuple{S,A},SuccessorScope{S}}()
    boundary=NamedTuple[]
    at=1
    while at<=length(queue)
        state=queue[at];at+=1
        commands=get(model.enabled,state,nothing)
        allowed=enabled[state]=Set{A}()
        if isnothing(commands) || !known(state) || state in goals
            reason=state in goals ? :goal_boundary : isnothing(commands) ? :unexpanded : :unknown_observation_or_query
            push!(boundary,(;state,reason,actions=isnothing(commands) ? nothing : copy(commands)))
            continue
        end
        for action in commands
            scope=transition_view(model,state,action)
            if scope.domain!=proven || !scope.complete || scope.failed || isempty(scope.states) || !all(known,scope.states)
                push!(boundary,(;state,action,reason=:open_successor,successors=copy(scope.states),reads=copy(scope.dependencies)))
                continue
            end
            push!(allowed,action)
            edges[(state,action)]=scope
            for target in scope.states
                target in states && continue
                push!(states,target);push!(queue,target)
            end
        end
    end
    local_model=PlanningModel(states,enabled,edges,
        Dict(s=>model.observations[s] for s in states if haskey(model.observations,s)),model.versions)
    query_scope=[Dict(s=>get(query,s,nothing) for s in states) for query in queries]
    return (;local_model,state_scope=states,intervention_scope=enabled,query_scope,boundary,
        outside=setdiff(model.states,states),starts=Set{S}(roots),goals=intersect(states,goals))
end

function induce_control_abstraction(model::PlanningModel{S,A,O},queries;max_work=typemax(Int),operation=public_operation,
                                    observation=identity,query_reads=String[],roots=nothing,goals=Set{S}()) where {S,A,O}
    positive_integer(max_work) || throw(ArgumentError("Invalid abstraction budget"))
    if !isnothing(roots)
        issubset(roots,model.states) || error("Local certificate roots escaped the planning model")
        domain=task_abstraction_domain(model,roots,goals,queries,observation)
        view=induce_control_abstraction(domain.local_model,domain.query_scope;max_work,operation,observation,query_reads)
        certificate=(state_scope=domain.state_scope,intervention_scope=domain.intervention_scope,
            query_scope=domain.query_scope,boundary=domain.boundary,outside=domain.outside,
            starts=domain.starts,goals=domain.goals,
            versions=Dict(ref=>get(model.versions,ref,nothing) for ref in view.reads))
        return merge(view,(task_scope=certificate,))
    end
    states = sort!(collect(model.states);by=repr)
    labels = Dict(o=>observation(o) for os in values(model.observations) for o in os)
    visible = Dict(s=>Tuple(sort!(unique([labels[o] for o in get(model.observations,s,Set{O}())]);by=repr))
        for s in states)
    unresolved = Set{S}(s for s in states if !haskey(model.enabled,s) || isempty(visible[s]) ||
        any(unresolved_mapping_value,visible[s]))
    reads = Set{String}(query_reads)
    revisions = NamedTuple[]
    observation_classes = Dict(s=>visible[s] for s in states if !isempty(visible[s]) &&
        !any(unresolved_mapping_value,visible[s]))
    groups = Dict()
    alpha = Dict(s=>get!(groups,observation_class_key(s,visible[s],s ∉ unresolved),length(groups)+1) for s in states)
    early(reason) = (;status=:unknown,reason,alpha,reads,unresolved,revisions)
    work = 0
    for (index,query) in enumerate(queries)
        work == max_work && return early(:work_limit)
        fact = factor_query(observation_classes,query;max_work=max_work-work)
        work += fact.work
        for class in sort!(collect(keys(fact.disagreements));by=repr)
            pair = fact.disagreements[class]
            # The public query itself separates these states. Do not propose a
            # command unless intervention refinement below finds an actual split.
            push!(revisions,(left=pair.left,right=pair.right,actions=Set{A}(),source=pair.left,
                reason=:query_disagreement,query=merge((;index,class),pair)))
        end
        fact.complete || return early(:work_limit)
        # An added complete test refines its prior class. Keep a candidate's
        # identity when its own value is missing, including from other unknowns.
        empty!(groups)
        for s in states
            value=get(query,s,nothing)
            unresolved_mapping_value(value) && push!(unresolved,s)
            key=observation_class_key(s,(alpha[s],value),s ∉ unresolved)
            alpha[s]=get!(groups,key,length(groups)+1)
        end
    end
    while true
        rho = Dict{Tuple{S,Int},Set{A}}()
        operation_ids = Dict()
        descriptions = Dict{S,Dict{Int,Any}}()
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
        end
        round = dynamic_partition_round(states,alpha,s->Tuple(sort!(collect(keys(descriptions[s])))),unresolved)
        updated = round.updated
        for (left,right) in round.split
            distinctions = executable_abstraction_split(model,left,right)
            actions = Set{A}(r.action for r in distinctions)
            query = (;left_operators=sort!(collect(keys(descriptions[left]))),
                right_operators=sort!(collect(keys(descriptions[right]))),distinctions)
            if isempty(actions) && max_work == typemax(Int)
                future = future_public_distinction(model,left,right,queries)
                if !isnothing(future)
                    union!(reads,future.reads)
                    query = merge(query,(;future))
                end
            end
            push!(revisions,(;left,right,actions,source=left,
                reason=isempty(actions) ? :no_public_distinguishing_command : :intervention,query))
        end
        if !isempty(unresolved)
            alpha=updated
            return early(:incomplete_intervention)
        end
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
        certificate.truth==proven || return (;status=certificate.truth==disproven ? :refuted : :unknown,reason=:unproved_mapping,alpha,reads,
            unresolved,revisions,certificate)
        return (;status=:qualified,alpha,rho,quotient,reads,revisions,work=work+certificate.work,labels,facts=certificate.facts,certificate)
    end
end

include("PlanningMechanisms.jl")

const CONTROL_PARTITION = DimensionDefinition(:control_partition,:state,"equivalence-class";
    comparison=:refines,frame=:task,uses=(:plan,))

# Slot numbers only have meaning on this one task domain. The state and class
# types need not have a JSON encoding, and equal printed labels need not denote
# the same class. Keep each original state for decoding a split witness.
function control_partition(model,states,domain,view)
    get(view,:status,:unknown)==:qualified && !isempty(states) || return nothing
    versions=hasproperty(view,:task_scope) ? view.task_scope.versions : view.quotient.versions
    all(k->get(versions,k,nothing)==get(model.versions,k,nothing),view.reads) || return nothing
    classes=Dict{Any,Int}()
    rows=Tuple{Int,Int}[]
    for (slot,s) in pairs(states)
        c=get(view.alpha,s,nothing)
        (unresolved_mapping_value(c) || c ∉ view.quotient.states) && return nothing
        push!(rows,(slot,get!(classes,c,length(classes)+1)))
    end
    return order_value(CONTROL_PARTITION,domain,rows)
end

function control_partition_comparison(states,fine,parent)
    result=compare_dimension_scopes(fine,parent;use=:plan)
    function decode(proof)
        isnothing(proof.witness) && return proof
        left,right=map(slot->states[parse(Int,slot)],proof.witness)
        return merge(proof,(witness=(;left,right),))
    end
    return (;definition=dimension_material(CONTROL_PARTITION),fine.domain,result.relation,
        forward=decode(result.forward),backward=decode(result.backward))
end

"""Check both paths from each concrete state and legal command through the common refinement."""
function control_parent_paths(model,fine,parents,queries)
    certificates=NamedTuple[]
    states=sort!(collect(model.states);by=repr)
    versions=[(k,get(model.versions,k,nothing)) for k in sort!(collect(fine.reads))]
    domain=semantic_hash(["control-partition",repr.(states),versions])
    common=control_partition(model,states,domain,fine)
    for (id,parent) in parents
        candidate=control_partition(model,states,domain,parent)
        order=isnothing(common) || isnothing(candidate) ? nothing :
            control_partition_comparison(states,common,candidate)
        function check()
            get(parent,:status,:unknown)==:qualified || return (;truth=unknown_truth,witness=:unfinished_parent)
            isnothing(order) && return (;truth=unknown_truth,witness=:incomplete_partition)
            # A parent must be a function of the common classes. A split is
            # refuted by two concrete states. The reverse need not hold, and
            # even equivalence does not prove control or intervention legality.
            if order.forward.truth==disproven
                (;left,right)=order.forward.witness
                return (;truth=disproven,witness=(;reason=:state_composition,left,right,state=right,
                    fine=fine.alpha[right],parent=parent.alpha[right],previous=parent.alpha[left]))
            end
            order.forward.truth==proven || return (;truth=unknown_truth,witness=order.forward.reason)
            own=verify_control_map(model,parent.quotient,parent.alpha,parent.rho,parent.labels,queries)
            own.truth==proven || return own
            alpha=Dict()
            labels=Dict()
            commands=Dict()
            command_origins=Dict()
            reads=Set{String}()
            for s in states
                f,c=fine.alpha[s],parent.alpha[s]
                alpha[f]=c
                for o in model.observations[s]
                    low,high=fine.labels[o],parent.labels[o]
                    get!(labels,low,high)==high || return (;truth=disproven,witness=(;reason=:label_composition,state=s,observation=o))
                end
                for op in fine.quotient.enabled[f]
                    actions=get(fine.rho,(s,op),())
                    isempty(actions) && return (;truth=unknown_truth,witness=(;reason=:missing_fine_actions,state=s,op))
                    for a in actions
                        image=Set(k for k in parent.quotient.enabled[c] if a in get(parent.rho,(s,k),()))
                        isempty(image) && return (;truth=unknown_truth,witness=(;reason=:missing_parent_action,state=s,action=a,op))
                        previous=get!(commands,(f,op),image)
                        left=get!(command_origins,(f,op),s)
                        previous==image || return (;truth=disproven,
                            witness=(;reason=:action_composition,state=s,left,right=s,action=a,op,previous,image))
                        union!(reads,transition_view(model,s,a).dependencies)
                    end
                end
            end
            rho=Dict()
            for ((f,op),image) in commands, k in image
                push!(get!(Set,rho,(f,k)),op)
            end
            projected=[Dict(f=>q[s] for (s,f) in fine.alpha) for q in queries]
            square=verify_control_map(fine.quotient,parent.quotient,alpha,rho,labels,projected)
            square.truth==proven || return merge(square,(;reads,alpha,rho))
            source=semantic_hash((;domain,parent=id,versions=[(k,get(model.versions,k,nothing))
                for k in sort!(collect(union(reads,parent.reads)))]))
            mechanism=planning_mechanism_order(fine.quotient,parent.quotient,alpha,rho,labels;source)
            union!(reads,mechanism.reads)
            witness=mechanism.truth==proven ? square.witness : (;reason=:mechanism_order,detail=mechanism.reason)
            return merge(square,(;reads,alpha,rho,mechanism,truth=mechanism.truth,witness,work=square.work+mechanism.work))
        end
        result=check()
        push!(certificates,(;parent=id,result,partition_order=order))
    end
    return certificates
end

function planning_abstractions(model,queries,belief,goal,observation,query_reads)
    fine=induce_control_abstraction(model,queries;observation,query_reads,roots=belief,goals=goal)
    (length(queries)<2 || fine.status!=:qualified) && return fine
    domain=task_abstraction_domain(model,belief,goal,queries,observation)
    local_model=domain.local_model
    parents=map(eachindex(queries)) do i
        refs=i==1 || length(query_reads)!=length(queries)-1 ? query_reads : [query_reads[i-1]]
        key=i==1 ? "goal" : "query-"*string(i-1)
        key=>induce_control_abstraction(local_model,[domain.query_scope[i]];observation,query_reads=refs)
    end
    certificates=control_parent_paths(local_model,fine,parents,domain.query_scope)
    chosen=fine
    selected="common_refinement"
    revisions=copy(fine.revisions)
    for ((id,parent),c) in zip(parents,certificates)
        if c.result.truth==proven
            if length(parent.quotient.states)<=length(chosen.quotient.states)
                chosen=parent
                selected=id
            end
            continue
        end
        w=c.result.witness
        c.result.truth==disproven && w isa NamedTuple && hasproperty(w,:left) && hasproperty(w,:right) || continue
        left,right=w.left,w.right
        distinctions=executable_abstraction_split(local_model,left,right)
        actions=empty(domain.local_model.enabled[left])
        union!(actions,(r.action for r in distinctions))
        push!(revisions,(;left,right,actions,source=left,reason=:parent_mapping_disagreement,
            query=(;parent=id,witness=w,distinctions,c.partition_order)))
    end
    reads=union(fine.reads,chosen.reads)
    # Charge each materialized partition once, including the shared input.
    partition_reads=length(local_model.states)*(1+count(c->!isnothing(c.partition_order),certificates))
    return merge(chosen,(;reads,task_scope=fine.task_scope,revisions,parent_paths=certificates,partition_reads,
        selected_parent=selected,common_refinement=fine.alpha,work=fine.work+partition_reads+sum(get(c.result,:work,0) for c in certificates)+
            sum(get(last(p),:work,0) for p in parents)))
end

function lift_conflict(model,choices,token;interventions=model.enabled,context=nothing)
    states=sort!(collect(keys(choices));by=repr)
    family=length(states)>2 ? lift_probe_family(model,choices,token,interventions;context) : nothing
    evidence=if !isnothing(family) && !isempty(family.cores)
        first(family.cores)
    else
        # Preserve the single witness when the bounded family search
        # was interrupted before the first witness could be certified.
        core=copy(states)
        common(ids)=reduce(intersect,(choices[s] for s in ids))
        for state in reverse(states)
            length(core)>1 || break
            rest=filter(!=(state),core)
            isempty(common(rest)) && (core=rest)
        end
        lift_core_evidence(choices,core)
    end
    left,right=first(evidence.core),last(evidence.core)
    source=left
    if !isnothing(family)
        # Carry *all* the belief states, including non-core states that may
        # rule out an otherwise attractive experiment.
        distinctions=filter(p->p.usable,family.probes)
        query=(;lift_conflict=(;token,evidence...),lift_family=family,distinctions)
    else
        distinctions=length(evidence.core)==2 ? executable_abstraction_split(model,left,right) : NamedTuple[]
        filter!(p->all(s->p.action in get(interventions,s,()),states),distinctions)
        query=(;lift_conflict=(;token,evidence...),distinctions)
    end
    actions=Set(r.action for r in distinctions)
    return (;left,right,actions,source,
        reason=isempty(actions) ? :no_public_distinguishing_command : :intervention,query)
end

function lift_abstract_policy(model::PlanningModel{S,A,O},view,node,belief;on_revision=nothing,
                              lift_context=nothing,prefix=NamedTuple[]) where {S,A,O}
    !isempty(belief) && all(s->haskey(view.alpha,s) && view.alpha[s] in node.belief,belief) || return nothing
    certificate=get(view,:task_scope,nothing)
    if !isnothing(certificate)
        issubset(belief,certificate.state_scope) || return nothing
        all(p->!isnothing(p.second) && get(model.versions,p.first,nothing)==p.second,certificate.versions) || return nothing
        all(q->all(s->!unresolved_mapping_value(get(q,s,nothing)),belief),certificate.query_scope) || return nothing
    end
    all(ref->haskey(model.versions,ref),view.reads) || return nothing
    versions = Dict(ref=>model.versions[ref] for ref in view.reads)
    branches = Dict{O,PolicyNode{S,A,O}}()
    isnothing(node.action) && return PolicyNode{S,A,O}(belief,nothing,branches,versions)
    choices=Dict(s=>intersect(get(view.rho,(s,node.action),Set{A}()),get(model.enabled,s,Set{A}()))
                 for s in belief)
    if !isnothing(certificate)
        for (s,commands) in choices
            intersect!(commands,certificate.intervention_scope[s])
        end
    end
    refs=reduce(intersect,values(choices))
    if isempty(refs)
        if !isnothing(on_revision)
            interventions=isnothing(certificate) ? model.enabled : certificate.intervention_scope
            if !isnothing(lift_context) && get(lift_context,:audit,false)
                # The paired reader needs the shortest failing prefix
                # and a deletion certificate, without re-issuing probes.
                core=sort!(collect(keys(choices));by=repr)
                for s in reverse(core)
                    length(core)==1 && break
                    trial=filter(!=(s),core)
                    isempty(reduce(intersect,(choices[t] for t in trial))) && (core=trial)
                end
                conflict=(;token=node.action,lift_core_evidence(choices,core)...)
                on_revision((;audit_prefix=prefix,query=(;lift_conflict=conflict)))
                return nothing
            end
            context=if !isnothing(lift_context) && length(choices)>2
                function scope()
                    states=sort!(collect(keys(choices));by=repr)
                    mapping=[(;state,commands=sort!(collect(get(view.rho,(state,node.action),Set{A}()));by=repr))
                        for state in states]
                    allowed=[(;state,commands=sort!(collect(get(interventions,state,Set{A}()));by=repr)) for state in states]
                    wire=lift_context.proof()
                    proof=merge(wire,(versions=copy(wire.versions),))
                    base=(;lift_context.target,prefix,mapping,allowed,proof,task_domain=!isnothing(certificate))
                    isnothing(certificate) && return base
                    ordered=sort!(collect(certificate.state_scope);by=repr)
                    classes=[(;state=s,cell=view.alpha[s],
                        public=sort!(unique([view.labels[o] for o in model.observations[s]]);by=repr),
                        queries=[q[s] for q in certificate.query_scope]) for s in ordered]
                    special=[(;state=s,action=a,t.kind,t.weights) for s in ordered
                        for a in sort!(collect(interventions[s]);by=repr) for t in (transition_view(model,s,a),)
                        if t.kind!=:sufficient || !isnothing(t.weights)]
                    merge(base,(;classes,special))
                end
                (;lift_context.target,lift_context.cursors,scope)
            end
            if isnothing(context)
                on_revision(lift_conflict(model,choices,node.action;interventions))
            else
                measured=@timed lift_conflict(model,choices,node.action;interventions,context)
                price=(elapsed_ns=compression_ns(measured),allocated=measured.bytes)
                on_revision(merge(measured.value,(;price)))
            end
        end
        return nothing
    end
    pending=NamedTuple[]
    for a in sort!(collect(refs);by=repr)
        empty!(branches)
        step = observable_successors(model,belief,a)
        step.complete && all(label->haskey(view.labels,label) && haskey(node.branches,view.labels[label]),keys(step.branches)) || continue
        for (label,states) in step.branches
            path=isnothing(lift_context) ? prefix : [prefix; (;action=a,label)]
            child = lift_abstract_policy(model,view,node.branches[view.labels[label]],states;
                lift_context,prefix=path,on_revision=isnothing(on_revision) ? nothing : w->push!(pending,w))
            isnothing(child) && break
            branches[label] = child
        end
        length(branches) == length(step.branches) &&
            return PolicyNode{S,A,O}(belief,a,branches,versions)
    end
    isnothing(on_revision) || foreach(on_revision,unique(pending))
    return nothing
end
