# Calls below are identified by visible operands and consumer predicates.
# Per-call ids, event names, observed outcomes and elapsed times are never
# available as discriminating fields. Dates and authority stay on the host.
const HANDLER_DSL_VERSION=1
const HANDLER_FIELDS=(:lower,:past,:numeric)

"""A closed interval of distinct row counts. 'past' is the first
excluded count (zero means no finite upper bound). Numeric requests need
an exact count instead of an interval test."""
function handler_condition(lower=1,upper=nothing;numeric=false)
    lower isa Int && lower>=0 && (isnothing(upper) || upper isa Int && lower<=upper<typemax(Int)) &&
        numeric isa Bool && (!numeric || lower==0 && isnothing(upper)) ||
        throw(ArgumentError("Malformed distinct-count predicate"))
    return (;lower,past=isnothing(upper) ? 0 : upper+1,numeric)
end

function check_handler_condition(c)
    c.past isa Int && c.past>=0 &&
        c===handler_condition(c.lower,iszero(c.past) ? nothing : c.past-1;numeric=c.numeric) ||
        throw(ArgumentError("Noncanonical handler predicate"))
    return c
end

handler_predicate_term(c)=Call("count_interval",Slot(0),Literal("Integer",c.lower),
    Literal("Integer",c.past),Literal("Integer",Int(c.numeric)))

# Align the consumer expressions. Only a varying free operand can become
# an extra request argument. Reexpand both calls before accepting a split.
function handler_operands(conditions)
    calls=unique(conditions)
    registry=Dict("count_interval"=>primitive(fill("Integer",4),"Boolean"))
    slots=["Integer"]
    left=handler_predicate_term(first(calls))
    varying=Set{Symbol}()
    derivations=NamedTuple[]
    for condition in Iterators.drop(calls,1)
        right=handler_predicate_term(condition)
        scheme=anti_unify(left,right,registry;left_slots=slots,right_slots=slots)
        isnothing(scheme) && error("Incompatible handler expressions")
        for (call,args) in ((left,scheme.left_args),(right,scheme.right_args))
            render_term(instantiate_term(scheme.pattern,args))==render_term(call) ||
                error("Invalid request abstraction")
        end
        for (name,t) in zip(HANDLER_FIELDS,Iterators.drop(scheme.pattern.children,1))
            t isa Parameter && push!(varying,name)
        end
        push!(derivations,(;pattern=render_term(scheme.pattern),left=render_term.(scheme.left_args),
            right=render_term.(scheme.right_args),scheme.sorts))
    end
    return (;varying,derivations)
end

handler_values(c,fields)=Tuple(getproperty(c,f) for f in fields)
function handler_obligation(base,condition,allowed;complete=true)
    base isa Tuple && immutable_computation_value(base) && complete isa Bool &&
        all(a->a isa String && !isempty(a) && !(a in ("wait","unknown","more")),allowed) ||
        throw(ArgumentError("Only terminal replies may satisfy a request"))
    return (;base,condition=check_handler_condition(condition),allowed=Tuple(sort!(unique(String[allowed...]))),complete)
end

"""Find an irredundant signature for a finite reply relation, keeping
joint tables intact. A total table accepted by all callers is not an
expressiveness counterexample. No fitted answer table is executable."""
function discover_request_signature(calls;tables=(),exposed=(),prices=NamedTuple(),max_work=100000)
    isempty(calls) && return (;status=:empty_domain)
    all(c->c.complete===true,calls) || return (;status=:incomplete)
    allunique(exposed) && issubset(exposed,HANDLER_FIELDS) && issubset(keys(prices),HANDLER_FIELDS) ||
        throw(ArgumentError("Undeclared requirement field"))
    all(c->c===handler_obligation(c.base,c.condition,c.allowed),calls) ||
        throw(ArgumentError("Unbound request constraint"))
    conditions=[c.condition for c in calls]
    operands=handler_operands(conditions)
    domains=[collect(String,c.allowed) for c in calls]
    public_keys=[(c.base,handler_values(c.condition,HANDLER_FIELDS)) for c in calls]
    summaries=[(c.base,handler_values(c.condition,exposed)) for c in calls]
    work=DiscoveryWork(max_work)
    solve(rs)=discover_section(domains,tables;public_keys,summaries,reads=rs,work)
    old=solve(())
    old.status in (:solved,:insufficient_reads) || return (;status=old.status,old)
    candidates=[(;name=f,cost=get(prices,f,1),
        values=[getproperty(c,f) for c in conditions]) for f in HANDLER_FIELDS
        if f in operands.varying && !(f in exposed)]
    new=old.status==:solved ? old : solve(candidates)
    new.status==:solved || return (;status=new.status,old,new)
    selected=candidates[new.selected]
    deletions=NamedTuple[]
    for r in selected
        without=solve(filter(s->s.name!=r.name,selected))
        without.status==:work_limit && return (;status=:work_limit,old,new)
        without.status==:insufficient_reads || error("Nonessential handler field")
        push!(deletions,(;r.name,without.rounds))
    end
    extra=Tuple(r.name for r in selected)
    fields=(exposed...,extra...)
    types=Tuple(f===:numeric ? :flag : :natural for f in fields)
    # A field that varied but was not needed to satisfy the reply relation
    # cannot secretly enter the interpreter. A shared table is still legal.
    omitted=Tuple(f for f in HANDLER_FIELDS if f in operands.varying && !(f in fields))
    fixed=Tuple(f for f in HANDLER_FIELDS if !(f in operands.varying) && !(f in fields))
    body=(;fields=string.(fields),fixed=string.(fixed),values=handler_values(first(conditions),fixed),
        unread=string.(omitted))
    d=DimensionDefinition(:decide_rows,:range,"row-judgment";program=body,uses=(:filter,))
    answer=any(c->c.numeric,conditions) || !isempty(omitted) ||
        any(a->!(a in ("yes","no")),Iterators.flatten(domains)) ? :row : :truth
    operation=ComputationOperation(d,(:name,:range,types...),answer)
    readable=isempty(omitted)
    category=old.status==:solved ? :shared_reply : :expressive
    return (;status=:solved,category,old,new,extra,deletions,operands.derivations,operation,readable,work=work.used)
end

function bind_handler_request(operation,term,pattern,condition;reads=(),instance=nothing)
    check_handler_condition(condition)
    spec=operation.dimension
    spec.name===:decide_rows && spec.phase===:before && !isnothing(spec.program) ||
        throw(ArgumentError("Wrong response operation"))
    b=parse_json(spec.program)
    isempty(b["unread"]) || error("Only the common reply relation, not this predicate, was learned")
    fields,fixed=Tuple(Symbol.(b["fields"])),Tuple(Symbol.(b["fixed"]))
    allunique((fields...,fixed...)) && Set((fields...,fixed...))==Set(HANDLER_FIELDS) &&
        handler_values(condition,fixed)===Tuple(b["values"]) || error("Outside the discovered request domain")
    return computation_site(operation,(term,pattern,handler_values(condition,fields)...);instance,reads)
end

# Each witness instance supports a row through a conjunction of premises.
# Several witnesses for that row are alternatives, never additional rows.
function handler_proof(key,ref,roots=(ref,))
    key isa Tuple && immutable_computation_value(key) && ref isa String && !isempty(ref) &&
        !isempty(roots) && all(r->r isa String && !isempty(r),roots) ||
        throw(ArgumentError("Missing row proof"))
    return (;key,ref,roots=Tuple(sort!(unique(String[roots...]))))
end

function handler_snapshot(proofs;closed=false)
    closed isa Bool || throw(ArgumentError("Invalid completion"))
    values=sort!(unique(collect(proofs));by=p->p.ref)
    allunique(p.ref for p in values) && all(p->p===handler_proof(p.key,p.ref,p.roots),values) ||
        throw(ArgumentError("Aliased or malformed proof"))
    return (;proofs=values,closed)
end

"""A deletion challenge acts on every available prefix including ones
that did not use that source. A no-op is legal. The declared domain is just
one subsequent edit, never the transitive closure of an open history."""
function discover_handler_state(samples,sources;max_work=100000,prices=NamedTuple())
    isempty(samples) && return (;status=:empty_domain)
    isempty(sources) && return (;status=:no_opportunity)
    all(x->x isa String && !isempty(x),sources) && allunique(sources) ||
        throw(ArgumentError("Invalid change alphabet"))
    inputs=unique(samples)
    length(inputs)<=max_work÷length(sources) || return (;status=:work_limit)
    function count_rows(s,cut=nothing)
        keys=Set{Tuple}()
        for p in s.proofs
            (p.ref==cut || cut in p.roots) || push!(keys,p.key)
        end
        return length(keys)
    end
    query(i)=count_rows(inputs[i])
    function transition(i,source)
        # The terminal observation on an edit is the number still proved.
        # Return to the same frozen root for the next independent challenge.
        return (;legal=true,output=count_rows(inputs[i],source),next=i)
    end
    classes=dynamic_state_partition(collect(eachindex(inputs)),sources,query,transition;
        complete_domain=true,max_work)
    classes.complete || return (;status=classes.status,classes)
    names=(:multiplicity,:members,:premises,:supports)
    ports=[(;name,cost=get(prices,name,cost)) for (name,cost) in zip(names,(1,2,3,5))]
    rows=NamedTuple[]
    for (i,s) in enumerate(inputs)
        members=sort!(unique([p.key for p in s.proofs]);by=canonical_bytes)
        premises=sort!(unique(String[root for p in s.proofs for root in p.roots]))
        supports=[(p.key,p.ref,p.roots) for p in s.proofs]
        push!(rows,(;public_key=(s.closed,supports),summary=(s.closed,length(members)),
            values=(length(s.proofs),members,premises,supports),answer=classes.partition[i]))
    end
    classes.work<max_work || return (;status=:work_limit,classes)
    learned=separate_readings(rows,ports;work=DiscoveryWork(max_work-classes.work))
    return (;learned.status,classes,learned,fields=Tuple(ports[i].name for i in learned.selected))
end

include("HandlerPrograms.jl")
