struct PlanningModel{S,A,O}
    states::Set{S}
    enabled::Dict{S,Set{A}}
    effects::Dict{Tuple{S,A},SuccessorScope{S}}
    observations::Dict{S,Set{O}}
    versions::Dict{String,String}
end

struct PolicyNode{S,A,O}
    belief::Set{S}
    action::Union{Nothing,A}
    branches::Dict{O,PolicyNode{S,A,O}}
    dependencies::Dict{String,String}
end

function common_actions(model::PlanningModel{S,A,O},belief) where {S,A,O}
    isempty(belief) && return Set{A}()
    return reduce(intersect,(get(model.enabled,state,Set{A}()) for state in belief))
end

function transition_view(model::PlanningModel{S,A,O},state,action) where {S,A,O}
    state in model.states || throw(ArgumentError("Planning input escaped its domain"))
    action in get(model.enabled,state,Set{A}()) ||
        return SuccessorScope(Set{S}(),disproven,true,Set{String}())
    scope = get(model.effects,(state,action),nothing)
    isnothing(scope) && return SuccessorScope(Set{S}(),unknown_truth,false,Set{String}())
    issubset(scope.states,model.states) || throw(ArgumentError("Planning successor escaped its domain"))
    return scope
end

function observable_successors(model::PlanningModel{S,A,O},belief,action;goal=model.states) where {S,A,O}
    observations = Dict{O,Set{S}}()
    reads = Set{String}()
    reason = "exhausted"
    possible,guaranteed = Set{S}(),Set{S}()
    probabilities = Dict{S,Real}()
    for state in belief
        scope = transition_view(model,state,action)
        union!(reads,scope.dependencies)
        answer = transition_goal(scope,goal)
        answer.possible && push!(possible,state)
        answer.guaranteed && push!(guaranteed,state)
        isnothing(answer.mass) || (probabilities[state] = answer.mass)
        if scope.domain != proven || !scope.complete || scope.failed || isempty(scope.states)
            reason = !(action in get(model.enabled,state,Set{A}())) ? "action_unavailable" : "unknown_successor_scope"
        end
        for successor in scope.states
            labels = get(model.observations,successor,Set{O}())
            isempty(labels) && (reason = "unknown_observation")
            for label in labels
                push!(get!(Set{S},observations,label),successor)
            end
        end
    end
    return (branches=observations,complete=!isempty(belief) && reason=="exhausted",reason,dependencies=reads,
        possible,guaranteed,probabilities)
end

function solve_policy(model::PlanningModel{S,A,O},belief,goal;depth=nothing,max_work=nothing,abstract=true,on_revision=nothing,observation=identity,queries=(),query_reads=String[]) where {S,A,O}
    (isnothing(depth) || strict_integer(depth) && depth >= 0) &&
        (isnothing(max_work) || positive_integer(max_work)) || throw(ArgumentError("Invalid policy query limit"))
    issubset(belief,model.states) && issubset(goal,model.states) ||
        throw(ArgumentError("Policy query is outside the model"))
    isempty(belief) && return (status="belief_needs_revision",policy=nothing,work=0)
    if abstract && isnothing(max_work)
        query = Dict(s=>(s in goal) for s in model.states)
        features = [(Set(observation(o) for o in get(model.observations,s,Set{O}())),query[s],
            Tuple(get(q,s,nothing) for q in queries)) for s in model.states]
        if !allunique(features)
            ledger = COMPRESSION_RUN[]
            material = isnothing(ledger) ? "" : repr((model.states,model.enabled,model.effects,model.observations,
                model.versions,belief,goal,depth,queries,query_reads,
                [(o,observation(o)) for os in values(model.observations) for o in os]))
            construct() = induce_control_abstraction(model,[query,queries...];observation,query_reads,roots=belief,goals=goal)
            build = isnothing(ledger) ? (;value=construct(),ns=0,bytes=0) : compression_view(construct,ledger,material)
            view = build.value
            isnothing(on_revision) || foreach(on_revision,view.revisions)
            if view.status == :qualified && length(view.quotient.states) < length(model.states)
                function use_quotient()
                    high = solve_policy(view.quotient,Set(view.alpha[s] for s in belief),
                        Set(view.alpha[s] for s in goal if haskey(view.alpha,s));depth,abstract=false)
                    isnothing(high.policy) && return nothing
                    policy = lift_abstract_policy(model,view,high.policy,Set{S}(belief))
                    return isnothing(policy) || !finite_policy_certificate(model,policy,belief,goal) ? nothing : merge(high,(;policy,backend="validated_quotient",
                        abstraction=view,work=high.work+view.work))
                end
                if isnothing(COMPRESSION_RUN[])
                    result = use_quotient()
                else
                    reads = [content_hash(material),query_reads...]
                    function certified(low,high)
                        (isnothing(low.policy) || isnothing(high) || view.certificate.truth!=proven) && return nothing
                        return finite_policy_certificate(model,low.policy,belief,goal) &&
                            finite_policy_certificate(model,high.policy,belief,goal)
                    end
                    physical = compression_choice(:state,"verified-future-interventions",reads,
                        ()->solve_policy(model,belief,goal;depth,abstract=false),use_quotient,certified;
                        consumer="grounded-goal-policy",validation_context=()->(;belief,goal,
                            model.states,model.enabled,model.observations,model.versions,
                            transitions=[(;state=s,action=a,scope=transition_view(model,s,a))
                                for s in model.states for a in get(model.enabled,s,Set{A}())]),
                        setup_ns=build.ns,
                        setup_allocated=build.bytes)
                    # The learned state map also serves abstraction experiments.
                    # Keep it when the concrete planner is cheaper to execute.
                    result = physical.alternate ? physical.value : merge(physical.value,(;abstraction=view))
                end
                isnothing(result) || return result
            end
        end
    end
    if isnothing(depth) && isnothing(max_work)
        determined = policy_from_deterministic_plan(model,belief,goal)
        isnothing(determined) || return determined
    end

    beliefs = [Set{S}(belief)]
    ids = Dict(first(beliefs)=>1)
    edges = Vector{NamedTuple}[NamedTuple[]]
    goals = Set{Int}()
    missing = false
    interrupted = false
    work = 0
    index = 1
    while index <= length(beliefs)
        selected = beliefs[index]
        if issubset(selected,goal)
            push!(goals,index)
        else
            for action in sort!(collect(common_actions(model,selected));by=repr)
                if work == max_work
                    interrupted = true
                    break
                end
                work += 1
                successor = observable_successors(model,selected,action;goal)
                if !successor.complete
                    missing = true
                    continue
                end
                children = Dict{O,Int}()
                for label in sort!(collect(keys(successor.branches));by=repr)
                    states = successor.branches[label]
                    children[label] = get!(ids,states) do
                        push!(beliefs,states)
                        push!(edges,NamedTuple[])
                        length(beliefs)
                    end
                end
                # A calibrated joint distribution can break ties between equally safe
                # plans. Uncalibrated alternatives keep their deterministic order.
                mass = length(successor.probabilities) == length(selected) ? minimum(values(successor.probabilities)) : nothing
                push!(edges[index],(;action,children,dependencies=successor.dependencies,mass))
            end
        end
        index += 1
    end

    nodes = Dict(i=>PolicyNode{S,A,O}(beliefs[i],nothing,Dict(),Dict()) for i in goals)
    ranks = Dict(i=>0 for i in goals)
    while !haskey(nodes,1)
        discovered = Dict{Int,Tuple{Int,PolicyNode{S,A,O}}}()
        for i in eachindex(beliefs)
            haskey(nodes,i) && continue
            available = filter(edge->!isempty(edge.children) &&
                all(haskey(nodes,j) for j in values(edge.children)),edges[i])
            isempty(available) && continue
            calibrated = all(edge->!isnothing(edge.mass),available)
            edge = argmin(edge->(maximum(j->ranks[j],values(edge.children)),calibrated ? -edge.mass : 0,repr(edge.action)),available)
            rank = 1 + maximum(j->ranks[j],values(edge.children))
            branches = Dict(label=>nodes[j] for (label,j) in edge.children)
            reads = Dict(ref=>model.versions[ref] for ref in edge.dependencies)
            for node in values(branches)
                merge!(reads,node.dependencies)
            end
            discovered[i] = (rank,PolicyNode{S,A,O}(beliefs[i],edge.action,branches,reads))
        end
        isempty(discovered) && break
        for (i,(rank,node)) in discovered
            ranks[i] = rank
            nodes[i] = node
        end
    end

    if haskey(nodes,1)
        !isnothing(depth) && ranks[1] > depth &&
            return (status="depth_limit",policy=nothing,work)
        return (status=ranks[1] == 0 ? "achieved" : "policy",policy=nodes[1],work,rank=ranks[1])
    end
    status = interrupted ? "work_limit" : missing ? "incomplete" : "no_policy_in_scope"
    return (;status,policy=nothing,work)
end

"""Compose the chosen action with each observed successor policy on the
exact same intermediate state and public label. Unknown branches remain open."""
function policy_step_composition(model::PlanningModel{S,A,O},node,belief,goal) where {S,A,O}
    middle=Set{Tuple{S,O}}()
    prefix=Tuple{S,Tuple{S,O},Set{String}}[]
    prefix_known,prefix_failed=Set{S}(),Set{S}()
    for x in belief
        scope=transition_view(model,x,node.action)
        known=scope.complete && scope.domain!=unknown_truth
        (scope.failed || scope.domain==disproven) && push!(prefix_failed,x)
        for y in scope.states
            labels=get(model.observations,y,Set{O}())
            isempty(labels) && (known=false)
            for label in labels
                joint=(y,label)
                push!(middle,joint)
                push!(prefix,(x,joint,scope.dependencies))
            end
        end
        known && push!(prefix_known,x)
    end
    suffix=Tuple{Tuple{S,O},S,Set{String}}[]
    suffix_known,suffix_failed=Set{Tuple{S,O}}(),Set{Tuple{S,O}}()
    for m in middle
        y,label=m
        child=get(node.branches,label,nothing)
        isnothing(child) && continue
        y in child.belief && all(get(model.versions,k,nothing)==v for (k,v) in child.dependencies) || continue
        if isnothing(child.action)
            push!(suffix_known,m)
            y in goal ? push!(suffix,(m,y,Set{String}())) : push!(suffix_failed,m)
            continue
        end
        scope=transition_view(model,y,child.action)
        scope.complete && scope.domain!=unknown_truth && push!(suffix_known,m)
        (scope.failed || scope.domain==disproven) && push!(suffix_failed,m)
        for z in scope.states
            push!(suffix,(m,z,scope.dependencies))
        end
    end
    left=finite_relation(belief,middle,prefix;covered=prefix_known,failed=prefix_failed)
    right=finite_relation(middle,model.states,suffix;covered=suffix_known,failed=suffix_failed)
    # The bounded join has one row per observed successor pair here. Never
    # enumerate the Cartesian product of all finite model states.
    fanout=Dict{Tuple{S,O},Int}()
    for (m,_,_) in suffix
        fanout[m]=get(fanout,m,0)+1
    end
    work=sum((get(fanout,m,0) for (_,m,_) in prefix);init=1)
    composition=compose_relations(left,right;max_work=work)
    record_operation!("composition","sequential",length(prefix)+length(suffix)+composition.work) do
        (;starts=collect(belief),intermediates=collect(middle),action=node.action,
            left=prefix,right=suffix,left_covered=collect(prefix_known),left_failed=collect(prefix_failed),
            right_covered=collect(suffix_known),right_failed=collect(suffix_failed),
            successors=collect(keys(composition.relation.evidence)),ready=collect(composition.execution_complete),
            blocked=[(x,collect(m)) for (x,m) in composition.blocked],
            unresolved=[(x,collect(m)) for (x,m) in composition.unresolved],
            dependencies=sort!(unique([r for (_,_,reads) in Iterators.flatten((prefix,suffix)) for r in reads])),
            consumer="finite_policy_certificate")
    end
    return composition
end

function finite_policy_certificate(model,node,belief,goal)
    validity = revalidate_policy(model,node,belief)
    isnothing(node.action) && return validity=="achieved" && issubset(belief,goal)
    validity=="ready" || return false
    consent=policy_step_composition(model,node,belief,goal)
    issubset(belief,consent.execution_complete) || return false
    edges = observable_successors(model,belief,node.action;goal)
    return edges.complete && all(finite_policy_certificate(model,node.branches[o],states,goal)
        for (o,states) in edges.branches)
end

function revalidate_policy(model,node,current_belief)
    isempty(current_belief) && return "belief_needs_revision"
    issubset(current_belief,node.belief) || return "belief_changed"
    all(get(model.versions,key,nothing)==value for (key,value) in node.dependencies) ||
        return "dependency_changed"
    isnothing(node.action) && return "achieved"
    parts = observable_successors(model,current_belief,node.action)
    parts.complete || return parts.reason
    all(haskey(node.branches,label) && issubset(states,node.branches[label].belief)
        for (label,states) in parts.branches) || return "successors_changed"
    return "ready"
end

function continue_policy(model,node,label,current_belief)
    child = get(node.branches,label,nothing)
    isnothing(child) && return (status="unpredicted_observation",policy=nothing)
    status = revalidate_policy(model,child,current_belief)
    return (status,policy=status in ("ready","achieved") ? child : nothing)
end

mutable struct DependencyIndex
    readers::Dict{String,Set{String}}
    invalid::Set{String}
end

DependencyIndex() = DependencyIndex(Dict(),Set())

function track_reads!(index::DependencyIndex,consumer,reads)
    for ref in reads
        push!(get!(Set{String},index.readers,ref),consumer)
    end
    return consumer
end

function invalidate_dependents!(index::DependencyIndex,changed)
    queue = collect(String,changed)
    seen = Set{String}()
    while !isempty(queue)
        ref = pop!(queue)
        ref in seen && continue
        push!(seen,ref)
        append!(queue,get(index.readers,ref,Set{String}()))
    end
    union!(index.invalid,seen)
    return sort!(collect(seen))
end

function propose_condition_plan(item,command)
    target = item.follow
    support = item.chosen.model
    first,second = action_key(item.action),action_key(target.action)
    helper_id, target_id = support.rule.id,target.model.rule.id
    versions = Dict(helper_id=>active_id(support),target_id=>active_id(target.model))
    A = typeof(first)
    domain = Set(0:2)
    available = Dict(0=>Set([first]),1=>Set([second]),2=>Set{A}())
    forward = Dict((0,first)=>SuccessorScope(Set([1]),proven,true,Set([helper_id])),
        (1,second)=>SuccessorScope(Set([2]),proven,true,Set([target_id])))
    model = PlanningModel(domain,available,forward,
        Dict(0=>Set(["condition_closed"]),1=>Set(["condition_observed"]),2=>Set(["bounded_effect"])),versions)
    planned = solve_policy(model,Set([0]),Set([2]))
    isnothing(planned.policy) && return nothing
    return (; command,target,model,policy=planned.policy)
end

function recheck_condition_plan(knowledge,prior,current)
    successor = findfirst(item->item.action == prior.target.action &&
        !isnothing(item.chosen) && item.chosen.model.rule.id == prior.target.model.rule.id &&
        item.chosen.expected == prior.target.expected,current)
    isnothing(successor) && return (status="live_binding_unproved",item=nothing)
    versions = Dict(item.rule.id=>active_id(item) for item in knowledge.active)
    all(get(versions,key,nothing)==value for (key,value) in prior.policy.dependencies) ||
        return (status="dependency_changed",item=nothing)
    fresh = PlanningModel(prior.model.states,prior.model.enabled,prior.model.effects,
        prior.model.observations,versions)
    branch = continue_policy(fresh,prior.policy,"condition_observed",Set([1]))
    branch.status == "ready" || return (status=branch.status,item=nothing)
    return (status="ready",item=current[successor])
end
