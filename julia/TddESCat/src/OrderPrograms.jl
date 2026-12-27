# Projections are hypotheses for finding comparable occurrences. All projections
# operate within one incidence row, including the upper bound when it is known.
function incidence_projection(columns)
    cols=collect(columns)
    !isempty(cols) && all(i->positive_integer(i) && i<=5,cols) && issorted(cols) &&
        allunique(cols) || throw(ArgumentError("Noncanonical incidence projection"))
    program=(op="project",input="object",columns=cols)
    return DimensionDefinition(Symbol("projection_"*semantic_hash(program)),:member,"incidence";
        comparison=:subset,program)
end

function incidence_columns(d)
    isnothing(d.program) && throw(ArgumentError("Missing dimension program"))
    code=parse_json(d.program)
    code isa AbstractDict && get(code,"columns",nothing) isa AbstractVector &&
        incidence_projection(code["columns"])==d || throw(ArgumentError("Wrong incidence program signature"))
    return code["columns"]
end

function incidence_row(member)
    row=parse_json(member)
    row isa AbstractVector && length(row)==5 && row[1:2]==["selected","contains"] &&
        all(strict_integer,row[3:5]) && 0<=row[5]<=15 ||
        throw(ArgumentError("Invalid object incidence"))
    return row
end

function project_incidence(members,columns)
    isnothing(members) && return nothing
    projected=String[]
    for member in members
        row=incidence_row(member)
        push!(projected,canonical_bytes([row[i] for i in columns]))
    end
    return sort!(unique!(projected))
end

function evaluate_dimension(d::DimensionDefinition,input::OrderValue;use=:recall,
        clock=:command,frame=:subject,phase=:before,bindings,reads,observed_at,cutoff)
    cols=incidence_columns(d)
    function unresolved(reason)
        (;truth=unknown_truth,reason,value=nothing,bindings,reads)
    end
    input.definition==ASSOCIATION_VIEWS.object && endswith(input.domain,"/object") ||
        return unresolved(:incompatible_definition)
    use in d.uses && use in input.definition.uses || return unresolved(:unsupported_use)
    (clock,frame,phase)==(d.clock,d.frame,d.phase) || return unresolved(:unavailable_phase)
    all(strict_integer,(observed_at,cutoff)) && 0<=observed_at<=cutoff || return unresolved(:outside_prefix)
    haskey(bindings,"subject") && all(k->get(bindings,k,nothing) isa String &&
        !isempty(bindings[k]) && bindings[k] in reads,("event","instance")) ||
        return unresolved(:missing_provenance)
    domain=chop(input.domain;tail=length("object"))*String(d.name)
    known=project_incidence(input.known,cols)
    possible=order_finite(input) ? copy(known) : project_incidence(input.possible,cols)
    value=OrderValue(d,domain,known,possible)
    closed=order_finite(value)
    return (;truth=closed ? proven : unknown_truth,reason=closed ? :projection : :open_bounds,
        value,bindings=deepcopy(bindings),reads=copy(reads))
end

# Only columns 3:5 vary in the search. Preserve the entire tuple until the
# comparison, so that two different pairings never collapse to marginals.
function incidence_coordinates(member)
    row=incidence_row(member)
    return (row[3]::Integer,row[4]::Integer,row[5]::Integer)
end

function contrast_members(rows,columns)
    return Set(map(i->row[i-2],columns) for row in rows)
end

# A non-containment test is monotone under adding columns. A rival which
# contains the *entire* query incidence therefore cannot be separated by
# any projection. Retain that conflict for role/history discovery.
function projection_contrasts(orders,ids,ref)
    eligible=String[]
    unresolved=NamedTuple[]
    alternatives=NamedTuple[]
    function result()
        selected=length(alternatives)==1 ? only(alternatives).columns : Int[]
        return (;ref,eligible,unresolved,alternatives,selected)
    end
    ref in ids && length(ids)>1 || return result()
    object=orders.records[ref*"/object"].value
    outcome=orders.records[ref*"/mechanism"].value
    for id in sort!(unique(ids))
        id==ref && continue
        other=orders.records[id*"/mechanism"].value
        members=orders.records[id*"/object"].value
        if !order_finite(outcome) || !order_finite(other)
            push!(unresolved,(;id,reason="open_outcome"))
        elseif other.known==outcome.known
            continue
        elseif !order_finite(object) || !order_finite(members) || isempty(object.known) || isempty(members.known)
            push!(unresolved,(;id,reason="unread_subject"))
        elseif object.known==members.known
            push!(unresolved,(;id,reason="same_subject"))
        elseif issubset(object.known,members.known)
            push!(unresolved,(;id,reason="contained_subject"))
        else
            push!(eligible,id)
        end
    end
    isempty(eligible) && return result()
    # Search by increasing cost. The two incidence tags are constants. A
    # failed deletion has a concrete surviving rival, so an already proven
    # subset prunes every larger superset. Keep all incomparable minima.
    # Decode on first comparison only. This table belongs to this call:
    # revisions or withdrawals cannot leave projections alive in the index.
    source=incidence_coordinates.(object.known)
    decoded=Dict{String,Vector}()
    failed=Dict{Tuple,String}(()=>first(eligible))
    for columns in ((5,),(4,),(3,),(4,5),(3,5),(3,4),(3,4,5))
        any(a->issubset(a.columns,columns),alternatives) && continue
        target=contrast_members(source,columns)
        witness=findfirst(eligible) do id
            members=get!(decoded,id) do
                incidence_coordinates.(orders.records[id*"/object"].value.known)
            end
            issubset(target,contrast_members(members,columns))
        end
        if !isnothing(witness)
            failed[columns]=eligible[witness]
            continue
        end
        deletions=[(;column,rival=failed[filter(!=(column),columns)]) for column in columns]
        push!(alternatives,(;columns=collect(columns),deletions))
    end
    return result()
end

include("OrderContext.jl")

# A separator is local to its current counterexamples. Removing one
# direction must not erase a sibling proved by the same original objects.
function prune_projections!(orders,id,active)
    for key in copy(get(orders.readers,id,Set{String}()))
        row=orders.records[key]
        d=row.value.definition
        isnothing(d.program) && continue
        get(row.bindings,"instance",nothing)==id || continue
        d in active && continue
        get(parse_json(d.program),"op",nothing)=="project" || continue
        incidence_columns(d)
        withdraw_order_record!(orders,key,row)
    end
end

function refresh_projections!(orders,ids,ref;report=nothing)
    capture=OPERATION_RECEIPTS[]
    if !isnothing(capture)
        recorder=capture.recorder
        sequence=recorder.sequence_by_event
        cutoff=get(sequence,recorder.before_ref,-1)
        for id in ids
            row=orders.records[id*"/object"]
            event=row.bindings["event"]
            t=get(sequence,event,-1)
            0<=t<=cutoff && all(r->r==event || r==id || 0<=get(sequence,r,-1)<t,row.reads) ||
                throw(ArgumentError("Association source outside the frozen public prefix"))
        end
    end
    cases=projection_contrasts(orders,ids,ref)
    isnothing(report) || (report[]=cases)
    active=[incidence_projection(a.columns) for a in cases.alternatives]
    for id in ids
        prune_projections!(orders,id,active)
        isempty(active) && continue
        row=orders.records[id*"/object"]
        # Standalone callers supply a single simultaneous finite slice.
        t=isnothing(capture) ? 0 : sequence[row.bindings["event"]]
        for d in active
            proof=evaluate_dimension(d,row.value;bindings=row.bindings,reads=row.reads,
                observed_at=t,cutoff=isnothing(capture) ? 0 : cutoff)
            isnothing(proof.value) && error("Unbound association projection")
            revise_order!(orders,id*"/"*String(d.name),proof.value,proof.bindings;
                reads=proof.reads,indexed=row.indexed)
        end
    end
    result=OrderValue[orders.records[ref*"/"*String(d.name)].value for d in active]
    if !isempty(result) && order_group(orders.records[ref*"/object"].value) in orders.closed
        for value in result
            close_order_domain!(orders,order_group(value)...)
        end
    end
    return result
end
