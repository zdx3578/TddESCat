# A request may have no known rows and still denote an open relation.
# Only physical, already present rows enter this observation. Never ask
# the producer to enumerate a range or open an index for the observer.
const MEMBER_REVISION_VERSION=1
const MEMBER_LIMIT_PREFIX="rows_at_most_"

function member_input_size(request,e)
    total=0
    for key in request.context.rights
        t=get(e.atoms,key,nothing)
        isnothing(t) || (total=Base.checked_add(total,length(t.rows)))
    end
    return total
end

function member_limit(field)
    startswith(field,MEMBER_LIMIT_PREFIX) || throw(ArgumentError("Unrecognized observer operand"))
    n=tryparse(Int,chopprefix(field,MEMBER_LIMIT_PREFIX))
    !isnothing(n) && n>=0 && field==string(MEMBER_LIMIT_PREFIX,n) ||
        throw(ArgumentError("Noncanonical observation bound"))
    return n
end

# A learned field list is data, not a new method specialization. The
# initial sample and each later deployment use this same interpreter.
# Inspect the licensed headers only at the first quantitative operand.
Base.@nospecializeinfer function member_read_fields(request,e,compiled,@nospecialize(fields))
    amount=nothing
    values=Vector{Bool}(undef,length(fields))
    for i in eachindex(values)
        field=fields[i]::String
        if startswith(field,MEMBER_LIMIT_PREFIX)
            limit=member_limit(field)
            isnothing(amount) && (amount=member_input_size(request,e))
            values[i]=amount<=limit
        else
            values[i]=member_observation(field,request,e,compiled)
        end
    end
    return Tuple(values)
end

function member_price_key(row,fields)
    return Tuple(begin
        i=findfirst(==(f),MEMBER_OBSERVATIONS)
        isnothing(i) ? row.input_size<=member_limit(f) : row.features[i]
    end for f in fields)
end

function member_price_cells(rows,fields)
    bins=Dict{Tuple,Vector{NamedTuple}}()
    for r in rows
        push!(get!(Vector{NamedTuple},bins,member_price_key(r,fields)),r)
    end
    return [(;key,member_average(bins[key])...) for key in sort!(collect(keys(bins)))]
end

# Price each confirmation group only once. A repeated row in a group
# must not outvote an independent counterexample.
function member_input_cells(rows)
    bins=Dict{Tuple,Vector{NamedTuple}}()
    for r in rows
        r.input_size isa Int && r.input_size>=0 || error("Missing bound input size")
        push!(get!(Vector{NamedTuple},bins,(r.features,r.input_size)),r)
    end
    return [(;features=k[1],input_size=k[2],member_average(bins[k])...) for k in sort!(collect(keys(bins)))]
end

function member_boundary_reads(raw)
    # Sorted adjacent bins suffice: separating each change of sign within
    # one five-field class separates all unlike decisions in that class.
    edges=Int[]
    for i in 2:length(raw)
        a,b=raw[i-1],raw[i]
        a.features==b.features && (a.ns>0)!=(b.ns>0) && push!(edges,a.input_size)
    end
    return sort!(unique!(edges))
end

function member_policy(program,approved=nothing)
    permitted=isnothing(approved) ? filter(c->c.ns>0,program.cells) : approved
    return (;fields=program.fields,demand=Tuple(c.key for c in permitted))
end
member_wants(policy,r)=member_price_key(r,policy.fields) in policy.demand

function member_price_change(before,after,rows)
    gains=Dict{String,Tuple{Int128,Int}}()
    changed=0
    for r in rows
        delta=Int(member_wants(after,r))-Int(member_wants(before,r))
        changed+=!iszero(delta)
        old,n=get(gains,r.group,(Int128(0),0))
        gains[r.group]=(old+Int128(delta)*member_saving(r),n+1)
    end
    total=sum(x//big(n) for (x,n) in values(gains))
    return (;changed,ns=round(Int,total/length(gains)),better=count(x->x[1]>0,values(gains)),
        worse=count(x->x[1]<0,values(gains)))
end

"""Refine a settled physical choice from two opposing prices in a
previously shared cell. The pre-query measurements, not dates, game
identities, witness names or elapsed time, are the available operands."""
function revise_member_observer(parent,rows;approved=nothing,max_work=100000)
    domain=member_domain(rows)
    domain===:measured || return (;status=domain)
    firstrow=first(rows)
    (firstrow.family,firstrow.handler,firstrow.caller)==(parent.family,parent.handler,parent.caller) ||
        return (;status=:incomparable)
    all(r->hasproperty(r,:input_size),rows) || return (;status=:missing_measurement)
    max_work>0 && length(rows)<=max_work || return (;status=:work_limit)
    raw=member_input_cells(rows)
    # The old full reading may itself lack an operand. Build numerical
    # predicates only where that specific loss actually occurred.
    seen=Dict{Tuple,Int}()
    collision=nothing
    for (i,r) in pairs(raw)
        earlier=get!(seen,member_price_key(r,parent.fields),i)
        if (raw[earlier].ns>0)!=(r.ns>0)
            collision=(earlier,i)
            break
        end
    end
    isnothing(collision) && return (;status=:no_distinction)
    edges=member_boundary_reads(raw)
    width=length(MEMBER_OBSERVATIONS)+length(edges)
    length(raw)<=(max_work-length(rows))÷width || return (;status=:work_limit)
    charged=length(rows)+length(raw)*width
    charged<max_work || return (;status=:work_limit)
    ports=NamedTuple[(;name=f,cost=1) for f in MEMBER_OBSERVATIONS]
    append!(ports,[(;name=string(MEMBER_LIMIT_PREFIX,n),cost=1,inputs=(("rows",1),)) for n in edges])
    observations=[(;public_key=(r.features,r.input_size),summary=(),
        values=(r.features...,(r.input_size<=n for n in edges)...),answer=r.ns>0) for r in raw]
    fit=separate_readings(observations,ports;work=DiscoveryWork(max_work-charged))
    fit.status===:solved || return (;fit.status)
    fields=Tuple(ports[i].name for i in fit.selected)
    cells=Tuple(member_price_cells(rows,fields))
    old=member_policy(parent,approved)
    proposed=member_policy((;fields,cells))
    change=member_price_change(old,proposed,rows)
    change.changed>0 && change.ns>0 || return (;status=:no_improvement,change)
    code=(;version=2,firstrow.family,firstrow.handler,firstrow.caller,fields,cells,
        source=member_origins(rows),through=maximum(r.order for r in rows),parent=parent.definition,old)
    program=(;code...,definition=semantic_hash(code))
    witness=Tuple((;w.conflict,cut=Tuple(w.cut),omitted=Tuple(w.selected)) for w in fit.witnesses)
    return (;status=:candidate,program,raw,collision,thresholds=Tuple(edges),change,
        work=charged+fit.work,witness)
end

# Rejection of a first observation is not authorization to reuse its
# trials. All revised cells require independent support in at least two
# later groups. Keep only cells that saved money in every such group.
function revised_member_cells(program,rows,eligible)
    pergroup=Dict{Tuple,Dict{String,Int128}}()
    for r in rows
        key=member_price_key(r,program.fields)
        bygroup=get!(Dict{String,Int128},pergroup,key)
        bygroup[r.group]=get(bygroup,r.group,Int128(0))+member_saving(r)
    end
    approved=Tuple(c for c in eligible if c.groups>=2 && all(>(0),values(pergroup[c.key])))
    change=member_price_change(program.old,member_policy(program,approved),rows)
    return change.better>=2 && change.worse==0 && change.ns>0 ? approved : ()
end

# A correction may use failed trials as new learning evidence, but can
# never use them again to validate the resulting program. The compact
# history is a partition of one append-only training sequence. A restart
# must recover every earlier split and refusal, including its first cause.
function member_revision_cause(program,validation,audit)
    length(unique(r.group for r in validation))>=2 || return nothing
    outcome=member_challenge(program,validation)
    if outcome.status===:no_verified_saving
        isempty(audit) || return nothing
        return (;reason="no_verified_saving",accepted=nothing)
    end
    outcome.status===:verified && !isempty(audit) || return nothing
    all(r->r.order>outcome.through &&
        all(s->r.group!=s.group && r.event!=s.event,outcome.source),audit) || return nothing
    review=member_challenge(program,audit)
    review.status in (:verified,:no_verified_saving) || return nothing
    allowed=outcome.approved
    loss=any(s->s.ns<=0 && any(c->c.key==s.key,allowed),review.stats)
    missed=any(s->s.ns>0 && s.groups>=2 && all(c->c.key!=s.key,allowed),review.stats)
    loss || missed || return nothing
    return (;reason=loss ? "measured_regression" : "repeated_miss",accepted=allowed)
end

member_lineage(record)=get(record,:revisions,())
function member_revision_entry(program,discovery,validation,audit,cause)
    return (;parent=program.definition,discovery=length(discovery),validation=length(validation),
        audit=length(audit),cause.reason)
end

function reconstruct_member_observer(rows,history;available=MEMBER_OBSERVATIONS)
    isempty(history) && return discover_member_observer(rows;available)
    available==MEMBER_OBSERVATIONS || error("Cannot hide an ancestor's observations")
    recovered=nothing
    previous=0
    for step in history
        a=step.discovery
        b=Base.checked_add(a,step.validation)
        n=Base.checked_add(b,step.audit)
        0<a<b<=n<=length(rows) && (previous==0 || previous==a) || error("Changed observer split")
        initial,validation,audit=rows[1:a],rows[a+1:b],rows[b+1:n]
        if isnothing(recovered)
            length(unique(r.group for r in initial))>=2 || error("Missing initial discovery")
            recovered=discover_member_observer(initial)
        end
        recovered.status===:candidate || error("Missing prior observation")
        cause=member_revision_cause(recovered.program,validation,audit)
        !isnothing(cause) && step===member_revision_entry(recovered.program,initial,validation,audit,cause) ||
            error("Unreproducible observer counterexample")
        recovered=revise_member_observer(recovered.program,rows[1:n];approved=cause.accepted)
        recovered.status===:candidate || error("Unreproducible observer correction")
        previous=n
    end
    previous==length(rows) || error("Unaccounted member evidence")
    return recovered
end
