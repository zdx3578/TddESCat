# A factored root has several interpretations of the SAME public input.
# Neither its state number nor a mechanism id can separate them. Reopen
# the prior receipts supporting each outcome and inspect only what had
# been visible *before* their respective commands.
function lift_support_histories(comparisons,command,store,before_ref,game,level)
    entries=Dict{String,Any}()
    load(ref)=get!(entries,ref) do
        experiment_entry(store,experiment_event(store,ref))
    end
    current=load(before_ref)
    refs=Set{String}()
    function trace(ref)
        history=Int[]
        seen=Set{String}()
        while !isnothing(ref)
            ref in seen && error("Cyclic projection history")
            push!(seen,ref)
            push!(refs,ref)
            row=load(ref)
            prior=row.event["before_ref"]
            guard_command(row.event["action"]["id"]) && !isnothing(prior) || break
            previous=load(prior)
            previous.event["sequence"]<row.event["sequence"] || error("Forward projection history")
            push!(refs,prior)
            receipt_query_boundary(previous.observation,row.observation).history==:continuous || break
            push!(history,row.event["action"]["id"])
            ref=prior
        end
        return reverse!(history)
    end
    function support(c)
        rows=NamedTuple[]
        outcomes=comparison_outcomes(c)
        for ref in sort!(String[r for (r,v) in c["versions"] if r==v])
            item=load(ref)
            previous=item.event["before_ref"]
            item.event["sequence"]<=current.event["sequence"] || error("Future lift source")
            !isnothing(previous) && action_key(item.event["action"])==Tuple(command) || continue
            start=load(previous)
            raw=start.observation
            raw.game_id==game && raw.levels_completed==level && frame_key(last(raw.frames))==c["before"] &&
                size(last(raw.frames))==Tuple(c["source_shape"]) && sort(raw.available_actions)==c["source_actions"] || continue
            tail=receipt_action_history(k->load(k).event,previous,length(c["history"])).value
            tail==Tuple(c["history"]) || continue
            next=item.observation
            receipt_query_boundary(raw,next).history==:continuous || continue
            label=observable_successor(last(next.frames),next.available_actions)
            successor_key(label) in outcomes || continue
            push!(refs,ref)
            push!(rows,(;event=ref,before=previous,history=trace(previous)))
        end
        return rows
    end
    sources=map(support,comparisons)
    current_history=trace(before_ref)
    return (;sources,current_history,reads=sort!(collect(refs)))
end

function lift_attribute(feature,history,actions,shape,roles)
    kind=feature["kind"]
    if kind=="lag"
        n=feature["lag"]
        length(history)>=n && all(guard_command,last(history,n)) || return nothing
        return history[end-n+1]
    elseif kind=="menu"
        return sort(actions)
    elseif kind=="shape"
        return collect(shape)
    end
    anchors=get(roles,feature["role"],())
    kind=="anchors" && return sort!(collect.(collect(anchors)))
    kind=="count" && return length(anchors)
    kind=="offset" || error("Unknown joint attribute")
    reference=get(roles,feature["reference"],())
    length(anchors)==length(reference)==1 || return nothing
    return collect(only(anchors).-only(reference))
end

function lift_feature_domain(inputs)
    width=minimum(length(i.history) for i in inputs)
    features=Any[Dict("kind"=>"lag","lag"=>n) for n in 1:width]
    append!(features,[Dict("kind"=>"menu"),Dict("kind"=>"shape")])
    roles=sort!(collect(union((Set(keys(r.roles)) for r in inputs)...)))
    common=filter(k->all(r->length(get(r.roles,k,()))==1,inputs),roles)
    for role in roles
        push!(features,Dict("kind"=>"anchors","role"=>role),Dict("kind"=>"count","role"=>role))
        role in common || continue
        # Scan only incident relations of displaced, shared roles.
        allequal(only(r.roles[role]) for r in inputs) && continue
        for reference in common
            reference==role && continue
            reference<role && !allequal(only(r.roles[reference]) for r in inputs) && continue
            push!(features,Dict("kind"=>"offset","role"=>role,"reference"=>reference))
        end
    end
    return features
end

function lift_separator(comparisons,verdicts,direct,support)
    length(comparisons)==length(verdicts)==length(direct) || error("Unaligned joint trial")
    missing=any(==("unknown"),verdicts) || !any(direct)
    status=missing ? "unread" : !("compatible" in verdicts) ? "all_rejected" :
        !("counterexample" in verdicts) ? "no_rejection" : nothing
    reads=isnothing(support) ? String[] : support.reads
    isnothing(status) || return (;status,reads,feature=nothing)
    inputs=NamedTuple[]
    bindings=NamedTuple[]
    choices=Set{Int}[]
    function add(i,history,source,flag)
        row=comparisons[i]
        push!(inputs,(;history,actions=row["source_actions"],shape=row["source_shape"],roles=row["public_roles"]))
        push!(bindings,(;state=row["state"],source))
        push!(choices,Set([Int(flag)]))
    end
    for (i,row) in pairs(comparisons)
        active=verdicts[i]=="compatible"
        receipts=isnothing(support) ? () : support.sources[i]
        if isempty(receipts)
            add(i,row["history"],nothing,active)
        else
            for r in receipts
                add(i,r.history,r.event,active)
            end
        end
    end
    if !isnothing(support)
        # The new positive sample is the actual input. It never provides a
        # made-up positive label to a surviving rule on another input.
        add(findfirst(direct),support.current_history,"current",true)
    end
    features=Any[]
    columns=Vector{Int}[]
    dictionaries=Any[]
    for spec in lift_feature_domain(inputs)
        values=[lift_attribute(spec,r.history,r.actions,r.shape,r.roles) for r in inputs]
        (any(isnothing,values) || allequal(values)) && continue
        classes=unique(values)
        push!(features,spec)
        push!(columns,Int[findfirst(==(v),classes) for v in values])
        push!(dictionaries,classes)
    end
    proof=witnessed_joint_refinements(columns,choices;bindings)
    while !isnothing(proof.cursor)
        proof=witnessed_joint_refinements(columns,choices;bindings,resume=proof.cursor)
    end
    tests=map(proof.minimal) do key
        values(i)=[dictionaries[j][columns[j][i]] for j in key]
        part(flag)=unique([values(i) for i in eachindex(inputs) if flag in choices[i]])
        Dict("attributes"=>features[key],"positive"=>part(1),"negative"=>part(0))
    end
    feature=isempty(tests) ? nothing : Dict("kind"=>"joint_partition","tests"=>tests)
    status=isnothing(feature) ? "missing_dimension" : "separated"
    return (;status,reads,bindings,features,columns,first=proof.first,deletions=proof.deletions,feature)
end

function joint_query(test,states,projection,role_maps)
    query=Dict{Int,Bool}()
    for (i,state) in pairs(states)
        roles=isnothing(role_maps) ? projected_roles(state.frame).roles :
            role_maps[only(projection.model.observations[i])].roles
        values=[lift_attribute(spec,state.history,state.actions,size(state.frame),roles) for spec in test["attributes"]]
        any(isnothing,values) && return nothing
        positive=values in test["positive"]
        negative=values in test["negative"]
        positive!=negative || return nothing
        query[i]=positive
    end
    return query
end

# Re-solve the same finite task with and without the new columns. Use a
# read-only comparison outside the adaptive compression ledger. The
# ordinary selected policy is recorded separately and never replaced by
# this comparison. Neither arm is a payment for an alternative command.
function lift_policy_outcome(projection,solved,depth)
    node=solved.policy
    tree=family_tree(node)
    rank=isnothing(node) ? nothing : projected_rank(node)
    valid=!isnothing(node) && finite_policy_certificate(projection.model,node,projection.roots,projection.goals) &&
        obligation_certificate(node,projection.obligations) && (isnothing(depth) || rank<=depth)
    return (;solved.status,tree,rank,valid,first=isnothing(node) ? nothing : node.action)
end

function compare_lift_queries!(decision,projection,learned,role_maps,goal,ordinary,depth)
    isempty(learned.joint) && return
    model=projection.model
    removed=Set(item.index for item in learned.joint)
    function arm(keep)
        indices=[i for i in eachindex(learned.queries) if keep || i ∉ removed]
        failures=NamedTuple[]
        function observe(w)
            conflict=get(w.query,:lift_conflict,nothing)
            isnothing(conflict) && return
            push!(failures,(;prefix=w.audit_prefix,conflict))
        end
        measurement=@timed Base.ScopedValues.with(COMPRESSION_RUN=>nothing) do
            solve_policy(model,projection.roots,projection.goals;depth,queries=learned.queries[indices],
                query_reads=learned.reads[indices],observation=o->role_maps[o].observation,
                lift_context=(audit=true,),on_revision=observe)
        end
        sort!(failures;by=r->length(r.prefix),alg=Base.Sort.MergeSort)
        return (;indices,failures,lift_policy_outcome(projection,measurement.value,depth)...,
            elapsed_ns=compression_ns(measurement),allocated=measurement.bytes)
    end
    views=projection_inputs(projection;prefix_depth=depth)
    proof=merge(planning_wire(model,projection.roots,projection.goals,nothing),(projected_inputs=views,))
    pixels=Dict{String,String}()
    for v in views.views
        get!(() -> bytes2hex(vec(projection.states[v.id].frame)),pixels,v.frame)
    end
    columns=[[q[i] for i in eachindex(projection.states)] for q in learned.queries]
    with_read=arm(true)
    without_read=arm(false)
    live=lift_policy_outcome(projection,ordinary,depth)
    push!(decision.lift_comparisons,(;before=decision.family_before,goal,depth,proof,pixels,
        learned.joint,learned.reads,columns,with_read,without_read,live))
end
