# Observer language for a bound, existential query. Neither the result nor
# a cost from the current call is an operand of an observation.
const MEMBER_OBSERVATIONS=("retained_term","indexed_input","observed_input","active_cut","repeated_input")
const MEMBER_TRUTH_CONSUMERS=(:effect_condition,:repair_transfer,:operand_screen,:candidate_screen)
const MEMBER_OBSERVER_VERSION=1
const MEMBER_REVIEW_VERSION=1
# A public receipt can trigger more read-only work. This scope grants no
# access to the response, action dispatcher or the frozen choice.
const MEMBER_REVIEW=Base.ScopedValues.ScopedValue{Union{Nothing,String}}(nothing)

# Keep ordered occurrences, column types, join wiring and selection type.
# The particular bound target, constant and frame are actual arguments,
# never keys with which the scheduler can remember a successful answer.
function member_family(compiled)
    out=Any[]
    function visit(node)
        name=node["operator"]
        if haskey(compiled.definitions,name)
            return visit(instantiate_wire(compiled.definitions[name]["body"],node["args"]))
        end
        op=compiled.registry[name]
        desc=op["descriptor"]
        kind=desc["kind"]
        kind in PULL_KINDS || return false
        layout=desc["layout"]
        shape=kind=="SelectEqual" ? (layout["left"],get(layout,"right",nothing)) :
            kind=="Atom" ? (layout["phase"],only(node["args"])["index"]) : layout
        push!(out,(kind,query_columns(compiled.signature,op["output"]),length(node["args"]),shape))
        return kind=="Atom" || all(visit,node["args"])
    end
    visit(compiled.wire) || return nothing
    return semantic_hash((MEMBER_RELATION_INTERFACE.definition,out))
end

function member_observation(field,request,e,compiled)
    reads=request.site.reads
    if field=="retained_term"
        # Potential hit only. The original interpreter still checks the
        # proof DAG and all range dependencies before using any entry.
        key=relation_expression_id(e,compiled.slots,:observation)
        return haskey(e.expressions,(key,first(request.site.args)))
    elseif field=="indexed_input"
        return any(reads) do name
            table=get(e.atoms,name,nothing)
            index=isnothing(table) ? nothing : get(e.postings,table,nothing)
            !isnothing(index) && !isempty(index.columns)
        end
    elseif field=="observed_input"
        return any(name->haskey(e.atoms,name),reads)
    elseif field=="active_cut"
        return !isempty(e.withdrawn)
    elseif field=="repeated_input"
        return !allunique(reads)
    end
    throw(ArgumentError("Not a pre-query observation"))
end

member_fields(request,e,compiled,fields=MEMBER_OBSERVATIONS)=
    Tuple(member_observation(name,request,e,compiled) for name in fields)

function member_proposition(job,e)
    step=advance_relation_demand!(job,e,typemax(Int))
    step.status===:completed && step.work.deliveries==1 || error("Undelivered membership query")
    result=step.result
    target=only(last(job.run.nodes).range)
    verdict,witness=if result.reply=="yes"
        key,proof=only(result.proofs)
        key==(target,) || error("Wrong membership subject")
        proven,proof
    elseif result.reply=="no"
        result.exhausted && isempty(result.proofs) && !isnothing(result.completion) ||
            error("Missing domain proof")
        disproven,result.completion
    else
        result.reply=="unknown" && isempty(result.proofs) && isnothing(result.completion) ||
            error("Unexpected membership response")
        unknown_truth,nothing
    end
    if !isnothing(witness)
        status=relation_support(e,witness)
        status.valid && all(id->get(e.sequence_by_event,id,e.cutoff)<e.cutoff,status.events) ||
            error("Invalid membership witness")
    end
    return (;answer=(;verdict,witness),step.work)
end

# Cost samples carry the independent confirmation roots of their public
# inputs. One repeated invocation does not supply a new source group.
function member_sample(family,handler,event,group,features,direct_ns,demand_ns,observe_ns;
        equivalent=true,caller=:effect_condition,order=1)
    caller in MEMBER_TRUTH_CONSUMERS || throw(ArgumentError("Missing membership consumer"))
    length(features)==length(MEMBER_OBSERVATIONS) && all(x->x isa Bool,features) ||
        throw(ArgumentError("Incomplete observer inputs"))
    all(x->x isa String && !isempty(x),(family,handler,event,group)) ||
        throw(ArgumentError("A paired observation requires a source group"))
    all(x->x isa Int && x>0,(direct_ns,demand_ns,order)) && observe_ns isa Int && observe_ns>=0 ||
        throw(ArgumentError("Invalid membership price"))
    equivalent isa Bool || throw(ArgumentError("Missing verifier result"))
    return (;family,handler,event,group,order,caller=string(caller),features,direct_ns,demand_ns,observe_ns,equivalent)
end

# Subtract the observer only once. Timing of a selected arm includes all
# of its own checks and preparation, including the cold expression path.
member_saving(r)=r.direct_ns-r.demand_ns-r.observe_ns

function member_average(rows)
    totals=Dict{String,Tuple{Int128,Int}}()
    for r in rows
        n,count=get(totals,r.group,(Int128(0),0))
        totals[r.group]=(n+member_saving(r),count+1)
    end
    isempty(totals) && throw(ArgumentError("No membership observations"))
    total=sum(n//big(count) for (n,count) in values(totals))
    return (;ns=round(Int,total/length(totals)),samples=length(rows),groups=length(totals))
end

function member_buckets(rows,selected)
    buckets=Dict{Tuple,Vector{NamedTuple}}()
    for r in rows
        key=Tuple(r.features[i] for i in selected)
        push!(get!(Vector{NamedTuple},buckets,key),r)
    end
    return [(;key,member_average(buckets[key])...) for key in sort!(collect(keys(buckets)))]
end

function member_origins(rows)
    origins=Dict{String,String}()
    for r in rows
        get!(origins,r.event,r.group)==r.group || error("One event had different confirmation roots")
    end
    return Tuple((;event=e,group=origins[e]) for e in sort!(collect(keys(origins))))
end

function member_domain(rows)
    isempty(rows) && return :no_opportunity
    any(r->r.equivalent!==true,rows) && return :counterexample
    ref=first(rows)
    all(r->r.family==ref.family && r.handler==ref.handler && r.caller==ref.caller,rows) || return :incomparable
    return :measured
end

# Split only when the estimated best arm differs, not for every variance in
# nanoseconds. Coalesce a pre-call cell by independent group before asking
# the common reading solver for the minimum distinguishing set.
function discover_member_observer(rows;max_work=100000,available=MEMBER_OBSERVATIONS)
    state=member_domain(rows)
    state===:measured || return (;status=state)
    allunique(available) && issubset(available,MEMBER_OBSERVATIONS) ||
        throw(ArgumentError("Unknown or aliased observer input"))
    allowed=Tuple(only(findall(==(f),MEMBER_OBSERVATIONS)) for f in available)
    raw=member_buckets(rows,allowed)
    evidence=[(;public_key=r.key,values=r.key,summary=(),answer=r.ns>0) for r in raw]
    ports=[(;name,cost=1) for name in available]
    fit=separate_readings(evidence,ports;work=DiscoveryWork(max_work))
    fit.status===:solved || return (;fit.status,fit.work)
    indices=Tuple(allowed[i] for i in fit.selected)
    fields=Tuple(MEMBER_OBSERVATIONS[i] for i in indices)
    cells=Tuple(member_buckets(rows,indices))
    source=member_origins(rows)
    r=first(rows)
    code=(;version=MEMBER_OBSERVER_VERSION,r.family,r.handler,r.caller,fields,cells,source,
        through=maximum(r.order for r in rows))
    program=(;code...,definition=semantic_hash(code))
    witness=Tuple((;w.conflict,cut=Tuple(w.cut),omitted=Tuple(w.selected)) for w in fit.witnesses)
    return (;status=:candidate,program,fit.work,witness,raw,old=member_average(rows))
end

function member_cell(program,values)
    return findfirst(c->c.key==values,program.cells)
end

function member_prevision(program,values)
    i=member_cell(program,values)
    isnothing(i) && return (;choice=:uncovered,estimate_ns=nothing)
    cell=program.cells[i]
    return (;choice=cell.ns>0 ? :demand : :direct,estimate_ns=cell.ns)
end

include("MembershipRefinement.jl")

function member_challenge(program,rows)
    state=member_domain(rows)
    state===:measured || return (;status=state)
    first(rows).family==program.family && first(rows).handler==program.handler &&
        first(rows).caller==program.caller || return (;status=:incomparable)
    roots=Set(x.group for x in program.source)
    events=Set(x.event for x in program.source)
    any(r->r.group in roots || r.event in events || r.order<=program.through,rows) &&
        return (;status=:overlap)
    stats=member_price_cells(rows,program.fields)
    missed=mistaken=uncovered=0
    for r in rows
        prediction=member_prevision(program,member_price_key(r,program.fields))
        if prediction.choice===:uncovered
            uncovered+=1
        elseif prediction.choice===:direct
            missed+=member_saving(r)>0
        else
            mistaken+=member_saving(r)<=0
        end
    end
    approved=Tuple(s for s in stats if s.ns>0 && member_prevision(program,s.key).choice===:demand)
    if program.version==2
        approved=revised_member_cells(program,rows,approved)
    end
    return (;status=isempty(approved) ? :no_verified_saving : :verified,approved,missed,mistaken,uncovered,
        source=member_origins(rows),through=maximum(r.order for r in rows),stats)
end

# The checked tables remain the evidence. Project just their authorization
# fields into immutable runtime values once, so a different number of
# sources or cells never specializes the query on a new evidence record.
struct MemberRoutePrice
    key::Tuple{Vararg{Bool}}
    predicted::Int
    approved::Union{Nothing,Int}
end

# The only constructor takes both sets of independently collected samples.
# A boolean, a handler definition or an unverified observer is insufficient.
struct MemberPermit
    handler::VerifiedRowHandler
    program::NamedTuple
    approval::NamedTuple
    key::Tuple{String,String}
    through::Int
    origins::Tuple{Vararg{Pair{String,String}}}
    fields::Tuple{Vararg{String}}
    prices::Tuple{Vararg{MemberRoutePrice}}
    function MemberPermit(handler::VerifiedRowHandler,training,validation;available=MEMBER_OBSERVATIONS,seeds=(),
            revisions=())
        found=reconstruct_member_observer(training,revisions;available)
        found.status===:candidate || throw(ArgumentError("Unverified computation observer"))
        program=found.program
        program.handler==handler.program.definition && handler_condition() in handler.program.conditions ||
            throw(ArgumentError("Foreign membership handler"))
        result=member_challenge(program,validation)
        result.status===:verified || throw(ArgumentError("No independent net saving"))
        roots=Tuple((;event=String(r.event),group=String(r.group)) for r in seeds)
        all(x->!isempty(x.group) && !isempty(x.event),roots) &&
            all(s->all(r->r.event!=s.event && r.group!=s.group,(result.source...,program.source...)),roots) ||
            throw(ArgumentError("Handler source reused for observation"))
        code=(;observer=program.definition,result.source,result.through,result.approved,roots)
        origins=Tuple(s.event=>s.group for group in (program.source,result.source,roots) for s in group)
        prices=map(program.cells) do c
            i=findfirst(s->s.key==c.key,result.approved)
            MemberRoutePrice(c.key,c.ns,isnothing(i) ? nothing : result.approved[i].ns)
        end
        new(handler,program,(;code...,definition=semantic_hash(code)),(program.family,program.caller),
            result.through,origins,program.fields,prices)
    end
end

function current_member_permit(permit::MemberPermit,groups,event,order,invalid=nothing)
    order>permit.through || return false
    origin=confirmation_group(groups,event)
    isnothing(origin) && return false
    !isnothing(invalid) && (event in invalid || origin in invalid) && return false
    for (source,group) in permit.origins
        source!=event && origin!=group && confirmation_group(groups,source)==group || return false
        !isnothing(invalid) && (source in invalid || group in invalid) && return false
    end
    return true
end

function member_recommendation(permit,compiled,e,request,caller;family=member_family(compiled))
    (family,string(caller))==permit.key || return (;choice=:incomparable,estimate_ns=nothing,values=())
    values=member_read_fields(request,e,compiled,permit.fields)
    for cell in permit.prices
        cell.key===values || continue
        cell.predicted>0 || return (;choice=:direct,estimate_ns=cell.predicted,values)
        isnothing(cell.approved) && return (;choice=:unverified,estimate_ns=nothing,values)
        return (;choice=:demand,estimate_ns=cell.approved,values)
    end
    return (;choice=:uncovered,estimate_ns=nothing,values)
end

# A scoped, task-owned table of physical realizations. It has no operation
# that can submit a command, change a public receipt, or edit an ontology.
mutable struct MemberRouter
    owner::Task
    groups::Dict{String,Union{Nothing,String}}
    order::Int
    permits::Dict{Tuple{String,String},MemberPermit}
    mode::Symbol
    learning::Union{Nothing,NamedTuple}
end
function MemberRouter(groups,order,permits;mode=:combined,learning=nothing)
    mode in (:combined,:observe,:baseline,:restored) || throw(ArgumentError("Unsupported observer arm"))
    table=Dict{Tuple{String,String},MemberPermit}()
    for permit in permits
        key=(permit.program.family,permit.program.caller)
        haskey(table,key) && throw(ArgumentError("Ambiguous membership permit"))
        table[key]=permit
    end
    return MemberRouter(current_task(),groups,order,table,mode,learning)
end
const MEMBER_ROUTER=Base.ScopedValues.ScopedValue{Union{Nothing,MemberRouter}}(nothing)

function membership_route_live()
    service=MEMBER_ROUTER[]
    return !isnothing(service) && service.owner===current_task() && isnothing(COMPRESSION_TRIAL[]) &&
        (isnothing(service.learning) || (!isempty(service.learning.journal.active) &&
            membership_window_open(only(service.learning.journal.active))))
end

function membership_window_open(active)
    !haskey(active,:seal) && return true
    return get(active,:review_version,0)===MEMBER_REVIEW_VERSION && !haskey(active,:review) &&
        MEMBER_REVIEW[]==active.seal
end

function routed_member_plan(service,compiled,e,request,caller)
    direct(reason,family=nothing)=(;choice=reason,estimate_ns=nothing,values=(),permit=nothing,family)
    service.mode in (:baseline,:restored) && return direct(service.mode)
    e.scope.episode=="visible-frame" || return direct(:nonpublic)
    family=member_family(compiled)
    isnothing(family) && return direct(:unsupported)
    permit=get(service.permits,(family,string(caller)),nothing)
    isnothing(permit) && return direct(:unpublished,family)
    order=service.order
    invalid=nothing
    if !isnothing(service.learning)
        host=service.learning
        order=get(host.journal.frames,e.scope.frame_ref,0)
        invalid=host.invalid
        seed=only(host.journal.seed)
        (seed.witness in invalid || seed.program.definition in host.journal.withdrawn) &&
            return direct(:expired,family)
    end
    current_member_permit(permit,service.groups,e.scope.frame_ref,order,invalid) || return direct(:expired,family)
    advice=member_recommendation(permit,compiled,e,request,caller;family)
    return (;advice...,permit,family)
end

function serve_member_query(compiled,e,target,request,caller,start,authorized)
    service=MEMBER_ROUTER[]
    plan=routed_member_plan(service,compiled,e,request,caller)
    permit=plan.permit
    use=plan.choice===:demand && service.mode===:combined
    observation_ns=Int(time_ns()-authorized)
    comparison=prepare_member_comparison(service,compiled,e,target,caller,request,plan.family)
    execution_begin=time_ns()
    step=use ? relation_demand(compiled,e,permit.handler;pattern=(target,),version=service.order) : nothing
    if isnothing(step)
        table=evaluate_prepared_relation(compiled,e,:observation)
        answer=relation_guard_answer(table,target)
        route=:direct
        physical=nothing
    else
        call=member_proposition(step,e)
        answer=call.answer
        route=:demand
        physical=call.work
    end
    stopped=time_ns()
    work=(;consumer=string(caller),choice=string(plan.choice),plan.estimate_ns,plan.values,
        observer=isnothing(permit) ? nothing : permit.program.definition,
        approval=isnothing(permit) ? nothing : permit.approval.definition,
        definition=isnothing(permit) ? nothing : permit.handler.program.definition,observation_ns,
        execution_ns=Int(stopped-execution_begin),physical,
        reason=use && isnothing(step) ? "unsupported_cut" : string(service.mode))
    record_member_delivery!(service,comparison,answer,route,work,e,target,request)
    final=record_relation_request!(request,route,answer,start,authorized;work)
    return caller===:candidate_screen && route===:demand ? merge(final,(;proposition_only=true)) : final
end

# A full certificate keeps all of its original consumers. A trial may
# pre-screen only when a real, independent approval exists. Emit no
# extra reads into the real query context from a paired comparison.
function member_trial_arm(compiled,e,target,handler,arm)
    receipt=NamedTuple[]
    sample=@timed Base.ScopedValues.with(RELATION_REQUEST_TRACE=>receipt) do
        if arm===:direct
            return requested_relation_truth(compiled,e,target)
        end
        begin_ns=time_ns()
        req=checked_relation_request(compiled,e,:filter;target)
        valid=time_ns()
        with_relation_range_cost() do
            task=relation_demand(compiled,e,handler;pattern=(target,))
            isnothing(task) && return nothing
            out=member_proposition(task,e)
            record_relation_request!(req,:demand,out.answer,begin_ns,valid;work=out.work)
        end
    end
    isnothing(sample.value) && return nothing
    record=only(receipt)
    return (;record.result,record.work,record.checks_ns,record.total_ns,ns=compression_ns(sample),sample.bytes,
        compile_ns=member_compile_ns(sample))
end

function compare_member_methods(compiled,reference,candidate,target,handler::VerifiedRowHandler;
        group,order,caller=:effect_condition,demand_first=false)
    reference!==candidate && reference.witnesses!==candidate.witnesses && reference.expressions!==candidate.expressions &&
        reference.dependencies!==candidate.dependencies && reference.postings!==candidate.postings &&
        reference.count_workspace!==candidate.count_workspace || error("Paired readers require isolated state")
    # The second reader receives the same checked term and binding. Hot
    # repetitions preserve each arm's own physical history.
    request=checked_relation_request(compiled,reference,:filter;target)
    request==checked_relation_request(compiled,candidate,:filter;target) ||
        error("Evaluation crossed a request boundary")
    reference.withdrawn==candidate.withdrawn && reference.sequence_by_event==candidate.sequence_by_event ||
        error("Paired readers have different evidence")
    for name in request.context.rights
        a,b=get(reference.atoms,name,nothing),get(candidate.atoms,name,nothing)
        (isnothing(a) ? isnothing(b) : !isnothing(b) && same_relation(a,b)) ||
            error("Changed inputs to a paired evaluation")
    end
    family=member_family(compiled)
    isnothing(family) && return (;status=:unsupported)
    # No timing indicator from the paired evaluation is visible here.
    observed=@timed member_fields(request,reference,compiled)
    direct,pull=Base.ScopedValues.with(MEMBER_ROUTER=>nothing,ACTIVE_EXECUTION=>nothing,
            COMPRESSION_RUN=>nothing,OPERATION_RECEIPTS=>nothing,COMPRESSION_TRIAL=>nothing) do
        if demand_first
            b=member_trial_arm(compiled,candidate,target,handler,:demand)
            a=member_trial_arm(compiled,reference,target,handler,:direct)
        else
            a=member_trial_arm(compiled,reference,target,handler,:direct)
            b=member_trial_arm(compiled,candidate,target,handler,:demand)
        end
        a,b
    end
    isnothing(pull) && return (;status=:unsupported)
    equivalent=direct.result.verdict==pull.result.verdict
    row=member_sample(family,handler.program.definition,reference.scope.frame_ref,group,observed.value,
        direct.ns,pull.ns,compression_ns(observed);equivalent,caller,order)
    return (;status=equivalent ? :measured : :counterexample,row,direct,pull,demand_first,
        observed_bytes=observed.bytes)
end
