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

function project_incidence(members,columns)
    isnothing(members) && return nothing
    projected=String[]
    for member in members
        row=parse_json(member)
        row isa AbstractVector && length(row)==5 && row[1:2]==["selected","contains"] &&
            all(strict_integer,row[3:5]) && 0<=row[5]<=15 ||
            throw(ArgumentError("Invalid object incidence"))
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

# Search the active action/role slice only. Test a wider combination only if
# every cheaper projection failed to separate the observed effect endpoints.
function distinguishing_projection(orders,ids,ref)
    ref in ids && length(ids)>1 || return nothing
    object=orders.records[ref*"/object"].value
    outcome=orders.records[ref*"/mechanism"].value
    order_finite(object) && order_finite(outcome) && !isempty(object.known) || return nothing
    rivals=String[]
    for id in ids
        other=orders.records[id*"/mechanism"].value
        members=orders.records[id*"/object"].value
        order_finite(other) && other.known!=outcome.known && order_finite(members) &&
            !isempty(members.known) && members.known!=object.known && push!(rivals,id)
    end
    isempty(rivals) && return nothing
    # The first two fields are literal incidence tags. Never enumerate their
    # combinations or build the Cartesian product of positions and colours.
    for columns in ((5,),(4,),(3,),(4,5),(3,5),(3,4))
        target=project_incidence(object.known,columns)
        for id in rivals
            members=orders.records[id*"/object"].value.known
            if !issubset(target,project_incidence(members,columns))
                return incidence_projection(columns)
            end
        end
    end
    return nothing
end

function refresh_projection!(orders,ids,ref)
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
    d=distinguishing_projection(orders,ids,ref)
    # Drop unused views as a unit, keeping each authoritative input and its
    # counterexamples. A withdrawal changes the old domain epoch for readers.
    for id in ids
        for key in copy(get(orders.readers,id,Set{String}()))
            row=orders.records[key]
            isnothing(row.value.definition.program) && continue
            row.value.definition==d || withdraw_order_record!(orders,key,row)
        end
    end
    isnothing(d) && return nothing
    suffix="/"*String(d.name)
    for id in ids
        row=orders.records[id*"/object"]
        # Standalone callers supply a single simultaneous finite slice.
        t=isnothing(capture) ? 0 : sequence[row.bindings["event"]]
        proof=evaluate_dimension(d,row.value;bindings=row.bindings,reads=row.reads,
            observed_at=t,cutoff=isnothing(capture) ? 0 : cutoff)
        isnothing(proof.value) && error("Unbound association projection")
        revise_order!(orders,id*suffix,proof.value,proof.bindings;reads=proof.reads,indexed=row.indexed)
    end
    value=orders.records[ref*suffix].value
    if order_group(orders.records[ref*"/object"].value) in orders.closed
        close_order_domain!(orders,order_group(value)...)
    end
    return value
end
