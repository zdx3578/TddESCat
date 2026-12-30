# A process-local physical cost model. The key describes the reader and
# shape, never a qualification. No learned answer or time enters ranking.
const CountShape=Tuple{Int,Int,Int,Int,Int,Bool}
# A single projected reader publishes every postponed identity atomically.
# Within one shape they have equal cardinality. Keep the exact fraction of
# distinct readers restored in a mixed prefix. Bool retains the unanimous
# case and is the only evidence allowed to authorize an eager trial.
const CountRecoveryMix=NamedTuple{(:restored,:readers),Tuple{Int,Int}}
const CountSamples=Vector{Tuple{Union{Bool,CountRecoveryMix},Int}}
const CountRecoveryRow=NamedTuple{(:sample,:restored,:readers),Tuple{Int,Int,Int}}
mutable struct CountPlanMemory
    history::Dict{CountShape,CountSamples}
    order::Vector{CountShape}
    schedule::NamedTuple
    settlement::NamedTuple
    first_seen::Dict{CountShape,String}
    committed::Dict{String,String}
    previous_maintenance::Union{Nothing,NamedTuple}
    definition_reads::Union{Nothing,IdDict{Dict{String,Int},NamedTuple}}
end
function CountPlanMemory(;compare_definitions=false,catalog=calculation_methods())
    schedule=resolve_capability(catalog,:identity_schedule,(:shape,:prior,:required);
        requirements=(:identity_schedule=>SCHEDULE_MEANING,))
    settlement=resolve_capability(catalog,:identity_settlement,(:physical,:observed);
        requirements=(:identity_settlement=>DELIVERY_MEANING,))
    schedule.ready && settlement.ready || error("Missing mixed identity producer or verifier")
    records=compare_definitions ? IdDict{Dict{String,Int},NamedTuple}() : nothing
    return CountPlanMemory(Dict(),CountShape[],schedule,settlement,Dict(),Dict(),nothing,records)
end

count_shape(id,row,width,direct)=(id,row.forms,row.guards,row.separated,width,direct)

# The ordinary mixed-zero contract has exactly two truth classes, each
# requiring the first expression in its two semantics for the body readers.
# Only an already selected supplement is guaranteed to need every identity.
function mixed_identity_schedule(shape::CountShape,past,required::Bool)
    width,guards=shape[5],shape[3]
    samples=length(past)
    complete=count(x->first(x)===true,past)
    recovery_mix=nothing
    for (sample,(seen,_)) in enumerate(past)
        seen isa Bool && continue
        isnothing(recovery_mix) && (recovery_mix=CountRecoveryRow[])
        push!(recovery_mix,(;sample,seen.restored,seen.readers))
    end
    # Treat a direct trial as censored. We cannot measure how much a lazy
    # reader would have restored there. Re-open lazily after such a trial.
    direct=required || (samples>=2 && complete==samples)
    reason=required ? "selected" : direct ? "prior_full" : "on_demand"
    upper=Base.checked_mul(width,guards)
    lower=direct ? upper : 4
    expected=if direct
        upper
    elseif samples>0
        # Every prefix has equal weight. Round only after summing the exact
        # ratios. The common unanimous case needs no rational arithmetic.
        extra=if isnothing(recovery_mix)
            div(widemul(upper-lower,complete),samples)
        else
            rate=sum(x->big(x.restored)//x.readers,recovery_mix;init=big(complete)//1)
            floor(Int,(upper-lower)*rate/samples)
        end
        lower+Int(extra)
    end
    # First encounter may include specialization. No timing estimate when
    # only that observation exists or when the physical algorithm changed.
    expected_ns=if !direct && samples>=2
        sort!([past[i][2] for i in 2:samples])[samples÷2]
    end
    plan=(;reason,lower,upper,samples,complete,expected,expected_ns)
    return isnothing(recovery_mix) ? plan : merge(plan,(;recovery_mix))
end

# Check the producer against the reader contract and actual past observations.
# Verify the lower median by counting its ranks, without re-sorting the sample.
function verify_identity_schedule(plan,shape,past,required)
    _,forms,guards,separated,width,_=shape
    forms>=2 && guards>=3 && 0<separated<guards && iseven(width) &&
        1<=width÷2<=forms && all(r->last(r)>=0,past) || return false
    n=length(past)
    plan.samples==n<=8 && plan.complete==count(x->first(x)===true,past) || return false
    mix=get(plan,:recovery_mix,())
    if hasproperty(plan,:recovery_mix)
        mix isa Vector{CountRecoveryRow} && 0<length(mix)<=n-plan.complete || return false
    end
    cursor=0
    for (i,(seen,_)) in enumerate(past)
        seen isa Bool && continue
        seen isa CountRecoveryMix && 0<seen.restored<=seen.readers || return false
        cursor+=1
        cursor<=length(mix) && mix[cursor]==(;sample=i,seen.restored,seen.readers) || return false
    end
    cursor==length(mix) || return false
    plan.upper==Base.checked_mul(guards,width) || return false
    if required || (n>=2 && plan.complete==n)
        return plan.reason==(required ? "selected" : "prior_full") &&
            plan.lower==plan.expected==plan.upper && isnothing(plan.expected_ns)
    end
    plan.reason=="on_demand" && plan.lower==4 || return false
    iszero(n) && return isnothing(plan.expected) && isnothing(plan.expected_ns)
    plan.expected isa Int && plan.lower<=plan.expected<=plan.upper || return false
    # Cross-multiply independently of the producer's rational average.
    residual=widemul(plan.upper-plan.lower,plan.complete)-widemul(plan.expected-plan.lower,n)
    if isempty(mix)
        0<=residual<n || return false
    else
        numerator,scale=big(residual),big(1)
        for r in mix
            numerator=numerator*r.readers+scale*(plan.upper-plan.lower)*r.restored
            scale*=r.readers
        end
        0<=numerator<n*scale || return false
    end
    n==1 && return isnothing(plan.expected_ns)
    t=plan.expected_ns
    warm=Iterators.drop(past,1)
    return t isa Int && count(r->last(r)<t,warm)<n÷2<=count(r->last(r)<=t,warm)
end

function count_physical_plan(memory,p,row,action,required)
    start=time_ns()
    width=2length(isnothing(p.dormant) ? p.alternatives : p.dormant.active)
    shape=count_shape(action["id"],row,width,p.direct)
    schedule=memory.schedule
    if all(c->capability_available(schedule.catalog,c),schedule.steps)
        prior=get(memory.history,shape,())
        plan=execute_capability(schedule,(;shape,prior,required))
    else
        # Withdrawal cannot delete a declaration or grant a new optimization.
        # Discard the suspended method's prediction and use the ordinary path.
        upper=Base.checked_mul(width,row.guards)
        plan=(;reason="withdrawn",lower=upper,upper,samples=0,complete=0,
              expected=upper,expected_ns=nothing)
    end
    return merge(plan,(;direct_reads=p.direct,planning_ns=Int(time_ns()-start)))
end

function count_delivery(physical,observed)
    part=observed.partition
    postponed=isnothing(part) ? 0 : part["postponed"]
    restored=isnothing(part) ? 0 : part["restored"]
    actual=observed.active-postponed+restored
    # Planning took place inside generation. Never add it again to elapsed time.
    preparation_ns=Int(observed.forecast.preparation_ns)
    generation_ns=Int(observed.generation_ns)
    restore_ns=isnothing(part) ? 0 : part["restore_ns"]
    definition_ns=isnothing(part) ? 0 : part["definition_ns"]
    delivery_ns=generation_ns+definition_ns+restore_ns
    costs=(;preparation_ns,generation_ns,physical.planning_ns,definition_ns,restore_ns,
        total_ns=preparation_ns+delivery_ns)
    recovery=isnothing(part) ? nothing : (;restored,postponed)
    # Forced trials hide the natural recovery count. An empty history after
    # a forced trial or eviction does not mean this is a new shape.
    identity_error=isnothing(part) || isnothing(physical.expected) ? nothing : actual-physical.expected
    time_error_ns=isnothing(physical.expected_ns) ? nothing : delivery_ns-physical.expected_ns
    first_deviation=if !isnothing(identity_error) && !iszero(identity_error)
        identity_error>0 ? "restore" : "unused_at_delivery"
    elseif !isnothing(time_error_ns) && !iszero(time_error_ns)
        "elapsed_at_delivery"
    end
    return (;required=physical.lower,possible=physical.upper,actual,recovery,identity_error,
        time_error_ns,first_deviation,costs)
end

function verify_count_delivery(answer,physical,observed)
    part=observed.partition
    direct=isnothing(part)
    direct==(physical.reason!="on_demand") || return false
    observed.forecast.attempted==observed.attempted && observed.attempted>=observed.active || return false
    answer.possible==physical.upper==observed.active &&
        answer.required==physical.lower==(direct ? observed.active : 4) || return false
    answer.required<=answer.actual<=answer.possible && (!observed.picked || answer.actual==observed.active) || return false
    if direct
        isnothing(answer.recovery) && isnothing(answer.identity_error) || return false
    else
        0<=part["restored"]<=part["postponed"]==observed.active-4 || return false
        part["restored"] in (0,part["postponed"]) || return false
        answer.recovery==(restored=part["restored"],postponed=part["postponed"]) || return false
        answer.actual==4+part["restored"] || return false
        answer.identity_error==(isnothing(physical.expected) ? nothing : answer.actual-physical.expected) || return false
    end
    c=answer.costs
    c.preparation_ns==observed.forecast.preparation_ns && c.generation_ns==observed.generation_ns &&
        c.generation_ns>=c.planning_ns==physical.planning_ns && all(v->v>=0,c) || return false
    c.restore_ns==(direct ? 0 : part["restore_ns"]) &&
        c.definition_ns==(direct ? 0 : part["definition_ns"]) || return false
    delivery=c.total_ns-c.preparation_ns
    delivery==sum((c.generation_ns,c.definition_ns,c.restore_ns)) || return false
    answer.time_error_ns==(isnothing(physical.expected_ns) ? nothing : delivery-physical.expected_ns) || return false
    reason=if !direct && !isnothing(physical.expected) && physical.expected!=answer.actual
        physical.expected>answer.actual ? "unused_at_delivery" : "restore"
    elseif !isnothing(physical.expected_ns) && physical.expected_ns!=delivery
        "elapsed_at_delivery"
    end
    return answer.first_deviation==reason
end

"""Compare two pure, timed deliveries of the same frozen request. All claims
include their unknown states, versions and qualifications. A different input
or reader is unpaired. Unmetered maintenance prevents a net-saving claim.
"""
function compare_count_deliveries(reference,candidate)
    unknown=(equivalent=nothing,first_difference="unpaired",gross_ns=nothing,net_ns=nothing)
    (isnothing(reference) || isnothing(candidate)) && return unknown
    for field in (:input,:reader,:answers,:claims,:sources,:withdrawals)
        isequal(getproperty(reference,field),getproperty(candidate,field)) && continue
        field in (:input,:reader) && return unknown
        return merge(unknown,(equivalent=false,first_difference=String(field)))
    end
    for x in (reference,candidate), cost in (x.elapsed_ns,x.maintenance_ns)
        isnothing(cost) || strict_integer(cost) && cost>=0 || throw(ArgumentError("Invalid measured cost"))
    end
    gross_ns=if !isnothing(reference.elapsed_ns) && !isnothing(candidate.elapsed_ns)
        Int(reference.elapsed_ns)-Int(candidate.elapsed_ns)
    end
    net_ns=if !isnothing(gross_ns) && !isnothing(reference.maintenance_ns) && !isnothing(candidate.maintenance_ns)
        gross_ns+Int(reference.maintenance_ns)-Int(candidate.maintenance_ns)
    end
    return (;equivalent=true,first_difference=nothing,gross_ns,net_ns)
end

"""Freeze the physical reader ledger before dispatch, without training the
scheduler. History advances only after a successful decision write.
"""
function count_reader_receipt(plan,calls)
    calls==0 && return nothing
    c=only(plan.steps)
    # This exact value is both written to the public decision and hashed
    # in memory after the write. Keep symbols and implementation types out
    # of the signed material without widening the canonical value domain.
    contract=c.meaning::CapabilityMeaning
    fields=fieldnames(CapabilityMeaning)
    meaning=NamedTuple{fields}(map(k->String(getfield(contract,k)),fields))
    return (;name=String(c.name),c.version,inputs=map(String,c.inputs),output=String(c.output),
        kind=String(c.kind),effect=String(c.effect),meaning,calls)
end

function settle_computation_plan!(decision)
    start=time_ns()
    memory=effect_definition_memo().planner
    before=decision["before_ref"]
    command=decision["command_id"]
    selected=action_key(decision["action"])
    supplement=get(decision,"scalar_supplement",nothing)
    stages=isnothing(supplement) ? (decision["scalar_work"],) : (decision["scalar_work"],supplement.work)
    rows=NamedTuple[]
    prior=get(decision,"count_settlement",nothing)
    paired=get(decision,"count_pair_version",0)===COUNT_PAIR_VERSION
    paired == !isnothing(memory.definition_reads) || error("Count comparison protocol differs from its reader")
    probes=paired && isnothing(prior) ? (inputs=Dict{String,NamedTuple}(),readers=NamedTuple[]) : nothing
    first_deviation=nothing
    for (stage,work) in enumerate(stages), (vote_id,vote) in pairs(work.competition),
        (attempt,group) in recorded_attempt_pairs(get(vote,:attempts,()))
        demand=group.demand
        isnothing(demand) && continue
        physical=demand.physical
        isnothing(physical) && continue
        shape=count_shape(first(vote.action),demand,div(group.active,demand.guards),physical.direct_reads)
        reader=(;stage,vote=vote_id,attempt,vote.action,group.version,demand.channel)
        observed=(;picked=vote.action==selected,group.attempted,group.active,
            demand.partition,demand.generation_ns,demand.forecast)
        delivery=execute_capability(memory.settlement,(;physical,observed))
        if isnothing(first_deviation) && !isnothing(delivery.first_deviation)
            first_deviation=(;reader,reason=delivery.first_deviation)
        end
        first_shape=get(memory.first_seen,shape,command)==command
        push!(rows,(;reader,shape,first_shape,physical.reason,physical.expected,physical.expected_ns,delivery))
        if !isnothing(probes) && !isnothing(demand.partition) && demand.partition["definition_reads"]>0
            live=get(memory.definition_reads,demand.partition,nothing)
            isnothing(live) && error("Count definition read lacks its original arguments")
            push!(probes.readers,compare_count_ids(live,reader,group,length(rows),probes.inputs))
        end
    end
    # A whole command is unpaired even when its individual definition readers
    # have same-input controls. The other consumers still have no timing pair.
    comparison=compare_count_deliveries(nothing,nothing)
    ledger=(;version=2,before,command,selected,rows,first_deviation,comparison)
    if get(decision,"count_capability_version",0)===1
        paired || error("Typed count receipts require the definition comparison protocol")
        issued=count(r->r.reason!="withdrawn",rows)
        capabilities=(;schedule=count_reader_receipt(memory.schedule,issued),
            settlement=count_reader_receipt(memory.settlement,length(rows)))
        ledger=merge(ledger,(;capabilities))
    end
    if paired
        definition_pairs=isnothing(prior) ? probes : prior.ledger.definition_pairs
        ledger=merge(ledger,(;definition_pairs))
    end
    if !isnothing(prior)
        prior.ledger==ledger || error("Count settlement changed its sealed readers")
        return prior
    end
    return decision["count_settlement"]=(;ledger,memory.previous_maintenance,monitoring_ns=Int(time_ns()-start))
end

# Aggregate immutable settlement rows, not mutable generation state. Only a
# mixed shape needs a union of the identities behind repeated invocations.
function mixed_count_recoveries(rows,samples)
    readers=Dict{CountShape,Dict{Tuple{NTuple{3,Int},String,String},Bool}}()
    for row in rows
        row.reason=="on_demand" || continue
        restored,_,n=samples[row.shape]
        0<restored<n || continue
        distinct=get!(valtype(readers),readers,row.shape)
        r=row.reader
        key=(r.action,r.version,r.channel)
        distinct[key]=get(distinct,key,false) || row.delivery.recovery.restored>0
    end
    return readers
end

# Offline callers can still supply raw requests without a settlement.
function count_observations(decision)
    supplement=get(decision,"scalar_supplement",nothing)
    stages=isnothing(supplement) ? (decision["scalar_work"],) : (decision["scalar_work"],supplement.work)
    rows=NamedTuple[]
    for stage in stages, vote in stage.competition, group in recorded_attempts(get(vote,:attempts,()))
        d=group.demand
        (isnothing(d) || isnothing(d.physical)) && continue
        plan=d.physical
        plan.reason in ("selected","withdrawn") && continue
        shape=count_shape(first(vote.action),d,div(group.active,d.guards),plan.direct_reads)
        reader=(;vote.action,version=get(group,:version,""),d.channel)
        delivery=if plan.reason=="on_demand"
            p=d.partition
            p["restored"] in (0,p["postponed"]) && p["postponed"]==group.active-4 ||
                error("Incomplete atomic count recovery")
            (;recovery=(;restored=p["restored"],postponed=p["postponed"]),
                costs=(;d.generation_ns,restore_ns=p["restore_ns"],definition_ns=p["definition_ns"]))
        end
        push!(rows,(;shape,reader,plan.reason,delivery))
    end
    return rows
end

function advance_count_samples!(memory,rows)
    isempty(rows) && return
    samples=Dict{CountShape,NTuple{3,Int}}()
    for row in rows
        row.reason in ("selected","withdrawn") && continue
        shape=row.shape
        if row.reason=="prior_full"
            delete!(memory.history,shape)
            filter!(!=(shape),memory.order)
            continue
        end
        recovery=row.delivery.recovery
        settled=recovery.restored==recovery.postponed
        costs=row.delivery.costs
        cost=costs.generation_ns+costs.restore_ns+costs.definition_ns
        restored,total,n=get(samples,shape,(0,0,0))
        samples[shape]=(restored+settled,total+cost,n+1)
    end
    mixed=any(s->0<s[1]<s[3],values(samples)) ? mixed_count_recoveries(rows,samples) : nothing
    for (shape,(restored,total,n)) in sort!(collect(samples);by=first)
        settled=if 0<restored<n
            distinct=mixed[shape]
            (;restored=count(identity,values(distinct)),readers=length(distinct))
        else
            restored==n
        end
        past=get!(memory.history,shape) do
            if length(memory.order)>=256
                delete!(memory.history,popfirst!(memory.order))
            end
            push!(memory.order,shape)
            CountSamples()
        end
        length(past)>=8 && popfirst!(past)
        push!(past,(settled,div(total,n)))
    end
    return nothing
end

# Consume only sealed decisions, at most one sample per shape per prefix.
# Aggregate their time and require every corresponding reader to have
# requested identities before treating that observation as positive.
function record_count_plan!(decision)
    start=time_ns()
    memo=effect_definition_memo()
    (isnothing(memo) || isnothing(memo.planner) || !haskey(decision,"scalar_work")) && return
    memory=memo.planner
    settlement=get(decision,"count_settlement",nothing)
    if !isnothing(settlement)
        ledger=settlement.ledger
        stamp=semantic_hash(ledger)
        previous=get(memory.committed,ledger.command,nothing)
        if !isnothing(previous)
            previous==stamp || error("Reused count command with different readers")
            return nothing
        end
    end
    rows=isnothing(settlement) ? count_observations(decision) : ledger.rows
    advance_count_samples!(memory,rows)
    if !isnothing(settlement)
        memory.committed[ledger.command]=stamp
        for row in ledger.rows
            get!(memory.first_seen,row.shape,ledger.command)
        end
        memory.previous_maintenance=(;ledger.command,history_ns=Int(time_ns()-start))
    end
    return nothing
end
