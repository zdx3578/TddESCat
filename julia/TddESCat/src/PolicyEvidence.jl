"""Confirmation roots in the exact trajectory available at synthesis launch."""
function policy_confirmation_snapshot(entries,seen)
    return Dict{String,Union{String,Nothing}}(entry.event["event_id"]=>
        confirmation_group(seen,entry.event["event_id"]) for entry in entries)
end

function check_policy_sources(source,seen,required;prefix=nothing)
    frozen=get(source,:confirmation_groups,nothing)
    if required
        !isempty(source.entries) && source.snapshot==last(source.entries).event["event_id"] &&
            frozen==policy_confirmation_snapshot(source.entries,seen) && length(frozen)==length(source.entries) ||
            error("Restored policy changed its witness prefix or confirmation roots")
        if !isnothing(prefix)
            length(prefix)>=length(source.entries) || error("Policy exceeds recorded trajectory")
            for (saved,actual) in zip(source.entries,prefix)
                saved.event==actual.event && all(k->isequal(getfield(saved.observation,k),
                    getfield(actual.observation,k)),fieldnames(PublicObservation)) ||
                    error("Restored policy substituted an observation")
            end
        end
    elseif !isnothing(frozen)
        error("Unexpected policy confirmation contract")
    end
    return source
end

# Two holdouts need different components and the rest must still contain
# both labels. With the positive component fixed, at most two negatives
# are forbidden: itself and the sole remaining positive component.
function policy_reservations(rows,components)
    positive=unique(Int[components[i] for i in reverse(eachindex(rows)) if rows[i].positive])
    negative=unique(Int[components[i] for i in reverse(eachindex(rows)) if !rows[i].positive])
    negative_set=Set(negative)
    for a in positive
        length(positive)>1 && length(negative)-Int(a in negative_set)>1 || continue
        for b in negative
            (b==a || length(positive)==2 && b in positive) && continue
            return [findlast(i->rows[i].positive && components[i]==a,eachindex(rows)),
                findlast(i->!rows[i].positive && components[i]==b,eachindex(rows))]
        end
    end
    return Int[]
end

"""Connect every use of a common root, including indirect chains through
other labels. Reserve whole components before inspecting feature values."""
function policy_partition(rows,groups,snapshot)
    owner=Dict{String,Int}()
    roots=Dict{String,Union{String,Nothing}}()
    parent=collect(eachindex(rows))
    function representative(i)
        while parent[i]!=i
            parent[i]=parent[parent[i]]
            i=parent[i]
        end
        return i
    end
    for (i,row) in enumerate(rows)
        row.event in row.reads && !isempty(row.steps) && all(in(row.reads),row.steps) ||
            error("Incomplete source of a policy observation")
        for ref in row.reads
            origin=get!(roots,ref) do
                root=confirmation_group(groups,ref)
                !isnothing(root) && confirmation_group(groups,root)==root ? root : nothing
            end
            # A missing confirmation is never an independent observation.
            isnothing(origin) && continue
            left=representative(get!(owner,origin,i))
            right=representative(i)
            parent[max(left,right)]=min(left,right)
        end
    end
    components=representative.(eachindex(rows))
    missing=sort!([k for (k,v) in roots if isnothing(v)])
    reserved=isempty(missing) ? policy_reservations(rows,components) : Int[]
    status=!isempty(missing) ? :missing_sources : isempty(reserved) ? :insufficient_groups : :separate
    training=Int[]
    held=copy(reserved)
    if !isempty(reserved)
        groups_held=components[reserved]
        for i in eachindex(rows)
            i in reserved && continue
            push!(components[i] in groups_held ? held : training,i)
        end
    end
    return (;version=1,snapshot,rows,roots,components,status,missing,training,held)
end

function policy_source_receipt(family,status,body)
    isnothing(OPERATION_RECEIPTS[]) && return
    # A negative admission is itself a decision, even when larger than the
    # optional diagnostic sample. Its address deduplicates identical refusals.
    reference=Ref{Union{Nothing,String}}(nothing)
    record_operation!(() -> body,family,string(status),0;required=true,reference)
    return reference[]
end

function policy_partition_guard(partition,scenes,solver)
    if partition.status!=:separate
        policy_source_receipt("policy_sources",partition.status,(;partition))
        return nothing
    end
    if !isnothing(solver)
        return typed_policy_guard(solver,scenes,partition)
    end
    # The exact shape reader follows the same split when the solver is absent.
    positives=[scenes[i] for i in partition.training if partition.rows[i].positive]
    negatives=[scenes[i] for i in partition.training if !partition.rows[i].positive]
    guard=separating_feature(positives,negatives)
    if isnothing(guard)
        policy_source_receipt("policy_sources",:no_separator,(;partition))
        return nothing
    end
    valid=all(i->((guard["feature"] in scenes[i])==guard["present"])==partition.rows[i].positive,partition.held)
    if !valid
        policy_source_receipt("policy_sources",:held_out_failed,(;partition,guard))
        return nothing
    end
    return Dict{String,Any}("feature"=>guard["feature"],"present"=>guard["present"],
        "partition"=>parse_json(JSON.json(partition)))
end

function typed_policy_guard(worker,scenes,partition)
    partition.status==:separate || return nothing
    length(scenes)==length(partition.rows) &&
        all(i->scenes[i].event==partition.rows[i].event,eachindex(scenes)) ||
        error("Policy inputs changed after withholding confirmation sources")
    examples=scenes[partition.training]
    held=scenes[partition.held]
    expected=Bool[partition.rows[i].positive for i in partition.held]
    positive_count=count(i->partition.rows[i].positive,partition.training)
    return fit_policy_guard(worker,examples,positive_count,held,expected,partition.snapshot,true,partition)
end

"""Read only the checks belonging to this source run. Never infer a fresh
confirmation from an event name or from a reset."""
function recorded_policy_groups(store,entries)
    seen=Dict{String,Union{String,Nothing}}()
    for entry in entries
        event=entry.event
        ref=event["event_id"]
        path=store_path(store,"checks",event["command_ref"]*".json")
        if !isfile(path)
            seen[ref]=nothing
            continue
        end
        check=read_json(path)
        check["event_ref"]==ref || error("Changed policy source event")
        coverage=get(check,"coverage",nothing)
        if isnothing(coverage)
            seen[ref]=nothing
            continue
        end
        coverage["before"]==event["before_ref"] && coverage["action"]==event["action"] ||
            error("Changed policy source action")
        root=get(coverage,"confirmation_group",nothing)
        isnothing(root) || root==ref || get(seen,root,nothing)==root ||
            error("Unbound source confirmation in policy evidence")
        seen[ref]=root
    end
    return seen
end

function policy_held_assessment(layout,held,expected)
    history=layout["determinacy"]["history"]
    outcomes=map(eachindex(held)) do i
        if !isnothing(history)
            key=policy_command(held[i])
            isnothing(key) && return :unreadable_command
            any(c->Tuple(c)==key,history["domain"]) || return :unseen_command
        end
        value=policy_guard_value(layout,held[i])
        return isnothing(value) ? :unknown : value===expected[i] ? :matched : :contradicted
    end
    status=:contradicted in outcomes ? :held_out_failed :
        all(==(:matched),outcomes) ? :verified : :held_out_unreadable
    return (;outcomes,status)
end

"""A live branch needs a fresh public observation, outside both the fit
and validation sets. Offline trajectory checking explicitly has no live use."""
function policy_guard_source(layout,cursor,context)
    isnothing(context) && return NamedTuple()
    partition=get(get(layout,"determinacy",layout),"partition",nothing)
    isnothing(partition) && return nothing
    partition["status"]=="separate" || return nothing
    roots=partition["roots"]
    groups=context.groups
    independent(ref)=begin
        root=confirmation_group(groups,ref)
        !isnothing(root) && confirmation_group(groups,root)==root &&
            !haskey(roots,ref) && root ∉ values(roots)
    end
    event=context.event
    independent(event) || return nothing
    all(p->confirmation_group(groups,first(p))==last(p),roots) || return nothing
    writer=isempty(cursor.outputs) ? nothing : last(cursor.observed)
    isnothing(writer) || independent(writer) || return nothing
    return (source=(;event,root=groups[event],writer,support=copy(cursor.outputs)),)
end
