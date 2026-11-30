# Inspect finite relations of confirmed public receipt prefixes. A closed set of
# logged transitions here describes the recorded rows only.
include(joinpath(@__DIR__,"v14_recorded_click_programs.jl"))

function recorded_abstraction(public,limit,catalog)
    game,entries = confirmed_prefix(public,limit,catalog)
    ids = [r.event["event_id"] for r in entries]
    states = Set(ids)
    observations = Dict(r.event["event_id"]=>T.frame_key(last(r.observation.frames)) for r in entries)
    # These provisional classes preserve a genuinely observed public label.
    stage = Dict(r.event["event_id"]=>(r.observation.levels_completed,size(last(r.observation.frames))) for r in entries)
    commands = Dict(r.event["event_id"]=>T.action_key(r.observation.action) for r in entries)
    action_type = valtype(commands)
    enabled = Dict(s=>Set{action_type}() for s in states)
    effects = Dict{Tuple{String,action_type},T.SuccessorScope{String}}()
    versions = Dict(r.event["event_id"]=>r.event["response_blob"] for r in entries)
    roster = Dict(s=>Set([observations[s]]) for s in states)
    rho = Dict{Tuple{String,action_type},Set{action_type}}()
    edges = Tuple{String,String,Vector{String}}[]
    for (from,to) in zip(ids,Iterators.drop(ids,1))
        a = commands[to]
        push!(enabled[from],a)
        # This singleton is the mass of the actual receipt in this recorded row.
        effects[(from,a)] = T.SuccessorScope(Set([to]),T.proven,true,Set([to]);weights=Dict(to=>1//1))
        rho[(from,a)] = Set([a])
        push!(edges,(from,to,[to]))
    end
    isempty(edges) && error("The original prefix contains no confirmed transitions")
    model = T.PlanningModel(states,enabled,effects,roster,versions)
    identity_map = Dict(s=>s for s in ids)
    labels = Dict(o=>o for o in values(observations))
    exact = T.verify_control_map(model,model,identity_map,rho,labels,[observations])
    @assert exact.truth == T.proven

    # The same recorded support can be available while the probability inputs
    # cover only the earlier public prefix. Preserve the missing mass on both sides.
    from,to,refs = last(edges)
    a = commands[to]
    previous = Set(ids[1:end-1])
    weights = filter(p->first(p) in previous,effects[(from,a)].weights)
    partial_effects = copy(effects)
    partial_effects[(from,a)] = T.SuccessorScope(Set([to]),T.proven,true,Set(refs);weights)
    growing = T.PlanningModel(states,enabled,partial_effects,roster,versions)
    unfinished = T.verify_control_map(growing,growing,identity_map,rho,labels,[])
    @assert unfinished.truth == T.unknown_truth && unfinished.witness.reason == :unresolved_mass
    @assert unfinished.witness.action == a && unfinished.witness.state == from && to in unfinished.witness.support.reads
    prefix_map = Dict(s=>s for s in previous)
    @assert T.verify_control_map(model,model,prefix_map,rho,labels,[]).truth == T.unknown_truth
    prefix_rho = Dict(key=>value for (key,value) in rho if key[1] != from)
    missing_refinement = T.verify_control_map(model,model,identity_map,prefix_rho,labels,[])
    @assert missing_refinement.truth == T.unknown_truth && missing_refinement.witness.reason == :missing_refinement
    first_label = observations[first(ids)]
    earlier_labels = Dict(first_label=>first_label)
    limited_labels = T.verify_control_map(model,model,identity_map,rho,earlier_labels,[])
    @assert limited_labels.truth == (length(labels)>1 ? T.unknown_truth : T.proven)
    @assert T.verify_control_map(model,model,identity_map,rho,labels,[observations];max_work=1).truth == T.unknown_truth

    # Project the recorded action/observation interfaces instead of synthesizing
    # outcomes or silently declaring absent public commands impossible in the game.
    classes = Set(values(stage))
    ops = Dict(c=>Set{action_type}() for c in classes)
    outs = Dict{Tuple{valtype(stage),action_type},Set{valtype(stage)}}()
    witnesses = Dict{Tuple{valtype(stage),action_type},Set{String}}()
    for (left,right,event_refs) in edges
        op = commands[right]
        push!(ops[stage[left]],op)
        push!(get!(Set{valtype(stage)},outs,(stage[left],op)),stage[right])
        union!(get!(Set{String},witnesses,(stage[left],op)),event_refs)
    end
    coarse_effects = Dict(key=>T.SuccessorScope(v,T.proven,true,witnesses[key]) for (key,v) in outs)
    observed = Dict(c=>Set(observations[s] for s in ids if stage[s]==c) for c in classes)
    coarse = T.PlanningModel(classes,ops,coarse_effects,observed,versions)
    conflict = T.verify_control_map(model,coarse,stage,rho,labels,[observations])
    measured_conflict = any(c->length(observed[c])>1,classes)
    if measured_conflict
        w = conflict.witness
        @assert conflict.truth == T.disproven && w.reason == :query_disagreement
        @assert stage[w.left] == stage[w.right] == w.class
        @assert observations[w.left] == w.left_value != w.right_value == observations[w.right]
        earlier_query = Dict(s=>observations[s] for s in previous)
        earlier_conflict = any(c->length(Set(earlier_query[s] for s in keys(earlier_query) if stage[s]==c))>1,classes)
        if earlier_conflict
            @assert T.verify_control_map(model,coarse,stage,rho,labels,[earlier_query]).truth==T.disproven
        end
    end
    # Replay the planner's own transition refinement. Its pre-action observation
    # drops absolute position; the real frame query can independently split a class.
    signatures = Dict(r.event["event_id"]=>T.projected_roles(last(r.observation.frames)).observation for r in entries)
    projected = Dict(observations[s]=>signatures[s] for s in ids)
    callback = NamedTuple[]
    goal = Set([last(ids)])
    T.solve_policy(model,Set([first(ids)]),goal;observation=o->projected[o],
        queries=[observations],query_reads=ids,on_revision=w->push!(callback,w))
    for w in filter(w->w.reason==:query_disagreement,callback)
        @assert w.left in states && w.right in states && w.query.left_value != w.query.right_value
        @assert isempty(w.actions)
    end

    covered = Set(first(row) for row in edges)
    low = T.finite_relation(states,states,edges;complete=false,covered)
    concrete_conflicts = 0
    first_square = nothing
    for partition in (stage,observations,commands,signatures)
        mapped = [(partition[x],partition[y],refs) for (x,y,refs) in edges]
        upper = T.finite_relation(values(partition),values(partition),mapped;complete=false,covered=Set(first(row) for row in mapped))
        result = T.causal_square_witness(low,upper,partition,covered)
        if result.truth == T.disproven
            w = result.witness
            @assert w.low != w.high && w.state in covered && !isempty(w.support.reads)
            @assert Set(partition[t] for t in w.support.concrete)==w.low
            concrete_conflicts += 1
            isnothing(first_square) && (first_square=(state=w.state,events=sort!(collect(w.support.reads))))
        end
    end
    last_edge_square = T.causal_square_witness(low,low,prefix_map,Set([from]))
    @assert last_edge_square.truth == T.unknown_truth
    return (;game,events=length(ids),transitions=length(edges),probability_deferred=(;from,to),query_disagreement=measured_conflict,
        witness=measured_conflict ? conflict.witness : nothing,planner_revisions=length(callback),
        planner_query_witnesses=count(w->w.reason==:query_disagreement,callback),concrete_conflicts,first_square)
end

if abspath(PROGRAM_FILE)==@__FILE__
    length(ARGS)>=2 || error("Provide a positive command limit followed by original public receipt directories")
    limit = parse(Int,first(ARGS))
    limit>0 || error("Expected a positive command limit")
    catalog = T.read_json(normpath(joinpath(@__DIR__,"../../config/official-public25-sources.json")))
    reports = [recorded_abstraction(abspath(path),limit,catalog) for path in ARGS[2:end]]
    println(T.JSON.json(reports))
end
