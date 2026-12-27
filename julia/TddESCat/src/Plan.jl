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

function observable_successors(model::PlanningModel{S,A,O},belief,action;goal=model.states,threshold=nothing,
        observed_only=false,policy_rows=nothing,policy_node=0) where {S,A,O}
    observations = Dict{O,Set{S}}()
    reads = Set{String}()
    reason = "exhausted"
    possible,guaranteed = Set{S}(),Set{S}()
    probabilities = Dict{S,Real}()
    preimages = Dict{S,NamedTuple}()
    ordinal=0
    for state in belief
        scope = transition_view(model,state,action)
        union!(reads,scope.dependencies)
        answer = preimages[state] = transition_goal(scope,goal;threshold).preimage
        answer.possible==proven && push!(possible,state)
        answer.guaranteed==proven && push!(guaranteed,state)
        isnothing(answer.mass) || (probabilities[state] = answer.mass)
        if scope.domain != proven || (!observed_only && !scope.complete) || scope.failed || isempty(scope.states)
            reason = !(action in get(model.enabled,state,Set{A}())) ? "action_unavailable" : "unknown_successor_scope"
        end
        missing=false
        for successor in scope.states
            labels = get(model.observations,successor,Set{O}())
            if isempty(labels)
                reason="unknown_observation"
                missing=true
            end
            for label in labels
                push!(get!(Set{S},observations,label),successor)
            end
        end
        if !isnothing(policy_rows)
            ordinal+=1
            push!(policy_rows,(2,policy_node,ordinal,Int(action in get(model.enabled,state,())),
                Int(scope.domain==proven),Int(scope.complete),Int(scope.failed),Int(!isempty(scope.states)),Int(missing),0,0))
        end
    end
    return (branches=observations,complete=!isempty(belief) && reason=="exhausted",reason,dependencies=reads,
        possible,guaranteed,probabilities,preimages)
end

"""For open transition scopes, `observed_only` searches conditionally over the
explicitly supplied successors and reports an observed policy, never a guarantee."""
function solve_policy(model::PlanningModel{S,A,O},belief,goal;depth=nothing,max_work=nothing,abstract=true,on_revision=nothing,lift_context=nothing,observation=identity,queries=(),query_reads=String[],observed_only=false,root_frontier=false,prepare_comparison=false) where {S,A,O}
    (isnothing(depth) || strict_integer(depth) && depth >= 0) &&
        (isnothing(max_work) || positive_integer(max_work)) || throw(ArgumentError("Invalid policy query limit"))
    issubset(belief,model.states) && issubset(goal,model.states) ||
        throw(ArgumentError("Policy query is outside the model"))
    isempty(belief) && return (status="belief_needs_revision",policy=nothing,work=0)
    if !prepare_comparison && !root_frontier && !observed_only && abstract && isnothing(max_work)
        query = Dict(s=>(s in goal) for s in model.states)
        features = [(Set(observation(o) for o in get(model.observations,s,Set{O}())),query[s],
            Tuple(get(q,s,nothing) for q in queries)) for s in model.states]
        if !allunique(features)
            ledger = COMPRESSION_RUN[]
            material = isnothing(ledger) ? "" : repr((model.states,model.enabled,model.effects,model.observations,
                model.versions,belief,goal,depth,queries,query_reads,
                [(o,observation(o)) for os in values(model.observations) for o in os]))
            construct() = planning_abstractions(model,[query,queries...],belief,goal,observation,query_reads)
            build = isnothing(ledger) ? (;value=construct(),ns=0,bytes=0) : compression_view(construct,ledger,material)
            view = build.value
            isnothing(on_revision) || foreach(on_revision,view.revisions)
            if view.status == :qualified && length(view.quotient.states) < length(model.states)
                function use_quotient()
                    high = solve_policy(view.quotient,Set(view.alpha[s] for s in belief),
                        Set(view.alpha[s] for s in goal if haskey(view.alpha,s));depth,abstract=false)
                    isnothing(high.policy) && return nothing
                    policy = lift_abstract_policy(model,view,high.policy,Set{S}(belief);on_revision,lift_context)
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
    if !prepare_comparison && !root_frontier && !observed_only && isnothing(depth) && isnothing(max_work)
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
        # A comparison needs the whole co-observable input, including
        # the rival. Reaching a convenient subset would lose the question.
        reached=prepare_comparison ? selected==goal : issubset(selected,goal)
        reached && push!(goals,index)
        if !reached || root_frontier && index==1
            for action in sort!(collect(common_actions(model,selected));by=repr)
                if work == max_work
                    interrupted = true
                    break
                end
                work += 1
                successor = observable_successors(model,selected,action;goal,observed_only)
                if !successor.complete
                    missing = true
                    continue
                end
                if prepare_comparison
                    # Same possible public answers from every live source.
                    # Different answers can require different continuations.
                    all(s->keys(observable_successors(model,(s,),action).branches)==keys(successor.branches),
                        selected) || continue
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
    while root_frontier || !haskey(nodes,1)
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

    if root_frontier
        return (;nodes,ranks,ids,beliefs,edges,missing,interrupted,work)
    end
    if haskey(nodes,1)
        !isnothing(depth) && ranks[1] > depth &&
            return (status="depth_limit",policy=nothing,work)
        status = ranks[1] == 0 ? "achieved" : observed_only ? "observed_policy" : "policy"
        return (;status,policy=nodes[1],work,rank=ranks[1])
    end
    status = interrupted ? "work_limit" : missing || observed_only ? "incomplete" : "no_policy_in_scope"
    return (;status,policy=nothing,work)
end

"""Find every first command that gives one public response but needs incompatible
continuations. The failed whole core must already have been proved minimal.
A deletion may prefer another action, including one that finishes sooner."""
function future_distinctions(model,core,frontiers)
    length(core)==length(frontiers)>1 || return NamedTuple[]
    commands=reduce(intersect,(Set(keys(rows)) for rows in frontiers))
    result=NamedTuple[]
    for action in sort!(collect(commands);by=repr)
        next=observable_successors(model,core,action)
        next.complete && length(next.branches)==1 || continue
        answer,states=only(next.branches)
        length(states)>=2 || continue
        # A winning child on any full-core branch would contradict the
        # minimal failure. Attach the actual reduced cells and their ranks.
        deletion=[(;state,frontiers[i][action]...) for (i,state) in enumerate(core)]
        all(r->r.answer==answer && issubset(r.successors,states) && length(r.successors)<length(states),deletion) ||
            error("A shared command did not recover a distinct continuation after deletion")
        push!(result,(;action,answer,successors=sort!(collect(states)),deletion))
    end
    return result
end

function deletion_frontier(scan)
    out=Dict{Any,NamedTuple}()
    # A zero-step answer needs no initial command.
    iszero(scan.ranks[1]) && return out
    for edge in scan.edges[1]
        length(edge.children)==1 || continue
        answer,child=only(edge.children)
        haskey(scan.ranks,child) || continue
        out[edge.action]=(;answer,successors=sort!(collect(scan.beliefs[child])),rank=scan.ranks[child])
    end
    return out
end

"""Reduce a proven common-policy failure, not merely disagreement on the first command.
On an open model, interruption or missing successor remains unresolved. Re-solve
each deletion over the final core to keep checkable, minimal witnesses."""
function common_policy_conflict(model,belief,goal,queries;max_work=nothing,future=nothing)
    isempty(belief) && return (;status=:empty_belief)
    function inspect(group;save=false)
        scan=solve_policy(model,group,goal;abstract=false,max_work,root_frontier=true)
        node=get(scan.nodes,1,nothing)
        if !isnothing(node)
            finite_policy_certificate(model,node,group,goal) || return (;status=:uncertified)
            save && return (;status=:solved,rank=scan.ranks[1],action=node.action,starts=deletion_frontier(scan))
            return (;status=:solved,rank=scan.ranks[1],action=node.action)
        end
        return (;status=scan.interrupted ? :work_limit : scan.missing ? :incomplete : :conflict)
    end
    initial=inspect(belief)
    initial.status==:conflict || return initial
    core=sort!(collect(belief);by=repr)
    for state in copy(core)
        length(core)==1 && break
        others=setdiff(core,[state])
        answer=inspect(others)
        answer.status==:solved && continue
        answer.status==:conflict || return answer
        core=others
    end
    length(core)==1 && return (;status=:needs_operation,core)
    deletion=NamedTuple[]
    frontiers=Dict{Any,NamedTuple}[]
    for state in core
        other=setdiff(core,[state])
        answer=inspect(other;save=!isnothing(future))
        answer.status==:solved || return answer
        isnothing(future) || push!(frontiers,answer.starts)
        push!(deletion,(;state,other,answer.action,answer.rank))
    end
    isnothing(future) || append!(future,future_distinctions(model,core,frontiers))
    varying=Int[]
    for (i,query) in enumerate(queries)
        values=[get(query,s,nothing) for s in core]
        !any(unresolved_mapping_value,values) && !allequal(values) && push!(varying,i)
    end
    cover=minimal_distinction_cover([varying];sources=[core])
    return (;status=:conflict,core,deletion,cover)
end

"""Recheck every nonempty information cell. A column that splits one
minimal conflict need not restore a policy on the rest of the belief.
Use only predicates readable across the whole input. The result describes
the cost of information, never authority to branch on a hidden state."""
function policy_read_refinement(model,belief,goal,queries;max_work=nothing,initial=nothing)
    roots=sort!(collect(belief);by=repr)
    columns=[[get(q,s,nothing) for s in roots] for q in queries]
    readable=findall(col->all(x->x isa Bool,col),columns)
    clauses=BitSet[]
    cores=NamedTuple[]
    selected=Int[]
    rounds=NamedTuple[]
    groups=NamedTuple[]
    answer(status)=(;version=1,status,roots,columns,readable,rounds,groups,
        cover=minimal_distinction_cover(clauses;sources=[c.core for c in cores]))
    isempty(roots) && return answer(:empty_belief)
    while true
        cells=Dict{Tuple,Vector{eltype(roots)}}()
        for (i,state) in enumerate(roots)
            key=Tuple(columns[j][i] for j in selected)
            push!(get!(() -> eltype(roots)[],cells,key),state)
        end
        groups=NamedTuple[]
        failed=NamedTuple[]
        for signature in sort!(collect(keys(cells)))
            members=cells[signature]
            result=isempty(rounds) && !isnothing(initial) ? initial :
                common_policy_conflict(model,Set(members),goal,queries;max_work)
            push!(groups,(;signature,members,result))
            result.status==:conflict && push!(failed,result)
        end
        push!(rounds,(;selected,groups))
        stop=findfirst(g->g.result.status ∉ (:solved,:conflict),groups)
        isnothing(stop) || return answer(groups[stop].result.status)
        isempty(failed) && return answer(isempty(selected) ? :common_policy : :separated)
        for result in failed
            # A previously hit core cannot be monochromatic under this cover.
            any(c->c.core==result.core,cores) && error("Policy refinement repeated an already separated conflict")
            push!(cores,result)
            push!(clauses,intersect(BitSet(readable),BitSet(only(result.cover.requirements).columns)))
        end
        cover=minimal_distinction_cover(clauses;sources=[c.core for c in cores])
        cover.status==:covered || return answer(:unseparated)
        selected=cover.selected
    end
end

"""A direct observable test must be legal and fully interpretable at
every root. Put the falsifiable side first for the existing refutation
reader. Retain overlaps, including observations that settle neither side."""
function policy_conflict_probes(model,refinement)
    probes=NamedTuple[]
    refinement.status==:unseparated || return probes
    cores=[g.result.core for g in refinement.groups if g.result.status==:conflict]
    for action in sort!(collect(common_actions(model,refinement.roots));by=repr)
        view=observable_successors(model,refinement.roots,action)
        view.complete || continue
        labels=Dict(s=>Set(keys(observable_successors(model,[s],action).branches)) for s in refinement.roots)
        # A core is cut on a branch if at least one of its members is
        # incompatible with that observation. No probability prior is assumed.
        guaranteed=minimum(count(c->any(s->o ∉ labels[s],c),cores) for o in keys(view.branches))
        for core in cores
            for left in core, right in core
                left==right && continue
                length(labels[left])==1 && !issubset(labels[right],labels[left]) || continue
                push!(probes,(;state=left,other=right,action,guaranteed,
                    disjoint=isdisjoint(labels[left],labels[right])))
            end
        end
    end
    return sort!(unique(probes);by=p->(-p.guaranteed,!p.disjoint,repr(p.action),repr(p.state),repr(p.other)))
end

"""Compare complete bindings at a future public decision. Recompute the
continuation on each *observable branch*, including every interpretation
that can produce it. A contrast needs both a finite solution and a closed
failure. Its preparation must preserve the comparison on every route.
The rank is local to the future branch, never a guarantee at the root."""
function prepared_policy_probes(model,roots,goal;allow_open=false,
                                graph=solve_policy(model,roots,goal;abstract=false,root_frontier=true))
    probes=NamedTuple[]
    ((!allow_open && graph.missing) || graph.interrupted || haskey(graph.nodes,1)) && return probes
    for i in 2:length(graph.beliefs)
        haskey(graph.nodes,i) && continue
        group=graph.beliefs[i]
        belief=sort!(collect(group))
        for edge in graph.edges[i]
            wins=filter(o->haskey(graph.nodes,edge.children[o]),collect(keys(edge.children)))
            (isempty(wins) || length(wins)==length(edge.children)) && continue
            # Each projected edge carries a single observable result. A
            # multi-labelled state cannot stand for an individual prediction.
            alternatives=[(s,t,only(model.observations[t])) for s in belief
                for t in transition_view(model,s,edge.action).states if length(model.observations[t])==1]
            for (state,left,positive) in alternatives, (other,right,negative) in alternatives
                positive in wins && negative ∉ wins || continue
                rank=graph.ranks[edge.children[positive]]
                push!(probes,(;state,other,edge.action,targets=(left,right),belief,rank))
            end
        end
    end
    routes=Dict{Set{eltype(roots)},Union{Nothing,Int}}()
    prepared=NamedTuple[]
    for probe in probes
        target=Set(probe.belief)
        preparation_rank=get!(routes,target) do
            route=solve_policy(model,roots,target;abstract=false,prepare_comparison=true)
            isnothing(route.policy) ? nothing : route.rank
        end
        isnothing(preparation_rank) || push!(prepared,(;probe...,preparation_rank))
    end
    return sort!(prepared;by=p->(p.preparation_rank,p.rank,repr(p.action),p.state,p.other,p.targets,p.belief))
end

"""When other commands remain open, ask about a complete command only.
A rank on one visible branch and no current rank on another is an
experiment opportunity. Neither global failure nor control follows."""
function pending_policy_contrasts(model,roots,goal;frontier=false)
    probes=NamedTuple[]
    empty_result=(;probes,prepared=NamedTuple[])
    isempty(goal) && return empty_result
    graph=solve_policy(model,roots,goal;abstract=false,root_frontier=true)
    (graph.interrupted || haskey(graph.nodes,1) || !(frontier || graph.missing)) && return empty_result
    for edge in graph.edges[1]
        ranks=Dict(o=>get(graph.ranks,i,nothing) for (o,i) in edge.children)
        any(isnothing,values(ranks)) && !all(isnothing,values(ranks)) || continue
        # Only single-outcome bindings identify one side of a direct test.
        # The rank itself is over the whole set giving this public answer.
        cases=Tuple[]
        for s in sort!(collect(roots))
            targets=transition_view(model,s,edge.action).states
            length(targets)==1 || continue
            labels=model.observations[only(targets)]
            length(labels)==1 && push!(cases,(s,ranks[only(labels)]))
        end
        for (state,rank) in cases, (other,unknown) in cases
            (isnothing(rank) || !isnothing(unknown)) && continue
            push!(probes,(;state,other,edge.action,rank,pending=true))
        end
    end
    sort!(probes;by=p->(p.rank,repr(p.action),p.state,p.other))
    prepared=[merge(p,(;pending=true)) for p in prepared_policy_probes(model,roots,goal;allow_open=true,graph)]
    return (;probes,prepared)
end

function planning_wire(model::PlanningModel{S,A,O},belief,goal,max_work) where {S,A,O}
    states=sort!(collect(model.states);by=repr)
    return (;states,max_work,goal=sort!(collect(goal);by=repr),belief=sort!(collect(belief);by=repr),
        observations=[(;state,labels=sort!(collect(get(model.observations,state,Set{O}()));by=repr)) for state in states],
        enabled=[(;state,actions=sort!(collect(get(model.enabled,state,Set{A}()));by=repr)) for state in states],
        transitions=[(;state,action,successors=sort!(collect(t.states);by=repr),domain=string(t.domain),t.complete,t.failed,
            reads=sort!(collect(t.dependencies))) for (state,action) in sort!(collect(keys(model.effects));by=repr)
            for t in (model.effects[(state,action)],)],versions=model.versions)
end

function root_action_consequences(model::PlanningModel{S,A,O},belief,goal,actions;
                                  before_ref,goal_ref,max_work=nothing,projected_inputs=nothing) where {S,A,O}
    isempty(belief) && return nothing
    graph=solve_policy(model,belief,goal;root_frontier=true,max_work)
    common=common_actions(model,belief)
    wire=planning_wire(model,belief,goal,max_work)
    isnothing(projected_inputs) || (wire=merge(wire,(;projected_inputs)))
    incomplete=graph.missing || !isnothing(projected_inputs) && !isempty(projected_inputs.frontier)
    domain=(;before_ref,goal_ref,wire.belief,wire.goal,projection=semantic_hash(wire))
    policies=Dict{A,PolicyNode{S,A,O}}()
    results=Dict{A,NamedTuple}()
    certified=Dict{Int,Bool}()
    for action in unique(actions)
        status=:action_unavailable
        branches=NamedTuple[]
        cost=nothing
        if action in common
            outcome=observable_successors(model,belief,action;goal)
            status=Symbol(outcome.reason)
            if outcome.complete && !isempty(outcome.branches)
                children=Dict{O,PolicyNode{S,A,O}}()
                reads=Dict(ref=>model.versions[ref] for ref in outcome.dependencies)
                for (label,states) in sort!(collect(outcome.branches);by=p->repr(first(p)))
                    id=get(graph.ids,states,0)
                    child=get(graph.nodes,id,nothing)
                    qualified=!isnothing(child) && get!(() -> finite_policy_certificate(model,child,states,goal),certified,id)
                    if qualified
                        children[label]=child
                        merge!(reads,child.dependencies)
                    end
                    push!(branches,(;label,belief=sort!(collect(states);by=repr),
                        guaranteed=qualified ? graph.ranks[id] : nothing))
                end
                if length(children)==length(branches)
                    node=PolicyNode{S,A,O}(Set{S}(belief),action,children,reads)
                    policies[action]=node
                    cost=1+maximum(b.guaranteed for b in branches)
                    status=graph.interrupted || incomplete ? :guaranteed_bound : :minimal_guarantee
                else
                    status=graph.interrupted ? :work_limit : incomplete ? :incomplete : :no_policy_in_scope
                end
            end
        end
        results[action]=(;domain,action,status,branches,guaranteed=cost,
            reads=haskey(policies,action) ? policies[action].dependencies : Dict{String,String}())
    end
    return (;domain,proof=wire,results,policies)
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
    # A certificate one transition from every terminal branch has a known
    # result relation. Use that requirement to check the actual shared interface.
    terminal_horizon=all(c->isnothing(c.action) || all(k->isnothing(k.action),values(c.branches)),values(node.branches))
    interface=if terminal_horizon
        bound=right_relation_residual(left,goal,Dict(x=>goal for x in belief))
        observed=Dict(x=>Set{S}() for x in belief)
        for (x,z) in keys(composition.relation.evidence)
            push!(observed[x],z)
        end
        absent=residual_coverage(left,bound,observed)
        (;goal=sort!(collect(goal);by=repr),absent,exact=bound.exact)
    else
        nothing
    end
    record_operation!("composition","sequential",length(prefix)+length(suffix)+composition.work) do
        (;starts=collect(belief),intermediates=collect(middle),action=node.action,
            left=prefix,right=suffix,left_covered=collect(prefix_known),left_failed=collect(prefix_failed),
            right_covered=collect(suffix_known),right_failed=collect(suffix_failed),
            successors=collect(keys(composition.relation.evidence)),ready=collect(composition.execution_complete),
            blocked=[(x,collect(m)) for (x,m) in composition.blocked],
            unresolved=[(x,collect(m)) for (x,m) in composition.unresolved],
            dependencies=sort!(unique([r for (_,_,reads) in Iterators.flatten((prefix,suffix)) for r in reads])),
            consumer="finite_policy_certificate",interface)
    end
    return merge(composition,(;interface))
end

# The wire contains only reached (policy, belief) pairs. Distinct
# labels can reference the same pair, without dropping either edge.
function native_policy_verdict(model,root,initial,goal)
    shallow=isnothing(goal)
    rows=NTuple{11,Int}[]
    queue=Tuple[]
    seen=IdDict{Any,Dict{Any,Int}}()
    function identify(node,belief)
        states=get!(Dict{Any,Int},seen,node)
        get!(states,belief) do
            push!(queue,(node,belief))
            length(queue)
        end
    end
    identify(root,initial)
    id=0
    while id<length(queue)
        id+=1
        node,belief=queue[id]
        n=length(belief)
        kept=count(in(node.belief),belief)
        current=all(get(model.versions,key,nothing)==value for (key,value) in node.dependencies)
        leaf=isnothing(node.action)
        accepted=shallow || !leaf ? 0 : count(in(goal),belief)
        header=length(rows)+1
        push!(rows,ntuple(_->0,11))
        edges=execution=absent=0
        if n>0 && n==kept && current && !leaf
            parts=observable_successors(model,belief,node.action;policy_rows=rows,policy_node=id)
            if parts.complete
                matched=true
                for (label,states) in parts.branches
                    child=get(node.branches,label,nothing)
                    bound=isnothing(child) ? 0 : count(in(child.belief),states)
                    matched &= bound==length(states)
                    next=shallow || !matched ? 0 : identify(child,states)
                    edges+=1
                    push!(rows,(3,id,edges,next,length(states),bound,0,0,0,0,0))
                    matched || break
                end
                if matched && !shallow
                    composition=policy_step_composition(model,node,belief,goal)
                    execution=count(in(composition.execution_complete),belief)
                    absent=isnothing(composition.interface) ? 0 : length(composition.interface.absent)
                end
            end
        end
        rows[header]=(1,id,n,kept,Int(current),Int(leaf),accepted,edges,execution,absent,Int(shallow))
    end
    w=NativeActionCategory.CHANNEL[]
    lock(w.kernel.guard) do
        process_running(w.kernel.process) || error("Missing native policy worker")
        get!(w.ledger.policies,rows) do
            answer=authority_request(26,rows).reply
            length(answer)==2 && first(answer)==26 && answer[2] in 0:10 || error("Malformed finite policy verdict")
            ("ready","belief_needs_revision","belief_changed","dependency_changed","achieved",
                "action_unavailable","unknown_successor_scope","unknown_observation","successors_changed",
                "incomplete_execution","cyclic_policy")[answer[2]+1]
        end
    end
end

function finite_policy_certificate(model,node,belief,goal)
    if goal_authority_active()
        return native_policy_verdict(model,node,belief,goal) in ("achieved","ready")
    end
    validity = revalidate_policy(model,node,belief)
    isnothing(node.action) && return validity=="achieved" && issubset(belief,goal)
    validity=="ready" || return false
    consent=policy_step_composition(model,node,belief,goal)
    issubset(belief,consent.execution_complete) || return false
    isnothing(consent.interface) || isempty(consent.interface.absent) || return false
    edges = observable_successors(model,belief,node.action;goal)
    return edges.complete && all(finite_policy_certificate(model,node.branches[o],states,goal)
        for (o,states) in edges.branches)
end

function revalidate_policy(model,node,current_belief)
    goal_authority_active() && return native_policy_verdict(model,node,current_belief,nothing)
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

# Recheck the grant even while the retired model is still waiting for the
# next construction pass to remove its entry from the active vector.
planning_withdrawals(knowledge)=hasproperty(knowledge,:dependencies) ? knowledge.dependencies.invalid : ()
planning_model_live(knowledge,model)=model.rule.id ∉ planning_withdrawals(knowledge) && joint_model_live(knowledge,model)

function live_planning_versions(knowledge)
    Dict{String,String}(m.rule.id=>active_id(m) for m in knowledge.active if planning_model_live(knowledge,m))
end

function recheck_condition_plan(knowledge,prior,current)
    successor = findfirst(item->item.action == prior.target.action &&
        !isnothing(item.chosen) && item.chosen.model.rule.id == prior.target.model.rule.id &&
        item.chosen.expected == prior.target.expected,current)
    isnothing(successor) && return (status="live_binding_unproved",item=nothing)
    versions = live_planning_versions(knowledge)
    all(get(versions,key,nothing)==value for (key,value) in prior.policy.dependencies) ||
        return (status="dependency_changed",item=nothing)
    fresh = PlanningModel(prior.model.states,prior.model.enabled,prior.model.effects,
        prior.model.observations,versions)
    branch = continue_policy(fresh,prior.policy,"condition_observed",Set([1]))
    branch.status == "ready" || return (status=branch.status,item=nothing)
    return (status="ready",item=current[successor])
end
