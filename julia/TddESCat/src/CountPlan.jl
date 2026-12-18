# A process-local physical cost model. The key describes the reader and
# shape, never a qualification. No learned answer or time enters ranking.
const CountShape=Tuple{Int,Int,Int,Int,Int,Bool}
const CountSamples=Vector{Tuple{Bool,Int}}
mutable struct CountPlanMemory
    history::Dict{CountShape,CountSamples}
    order::Vector{CountShape}
    schedule::NamedTuple
    settlement::NamedTuple
    first_seen::Dict{CountShape,String}
    committed::Dict{String,String}
    previous_maintenance::Union{Nothing,NamedTuple}
end
function CountPlanMemory()
    catalog=calculation_methods()
    schedule=resolve_capability(catalog,:identity_schedule,(:shape,:prior,:required))
    settlement=resolve_capability(catalog,:identity_settlement,(:physical,:observed))
    schedule.ready && settlement.ready || error("Missing mixed identity producer or verifier")
    return CountPlanMemory(Dict(),CountShape[],schedule,settlement,Dict(),Dict(),nothing)
end

count_shape(id,row,width,direct)=(id,row.forms,row.guards,row.separated,width,direct)

# The ordinary mixed-zero contract has exactly two truth classes, each
# requiring the first expression in its two semantics for the body readers.
# Only an already selected supplement is guaranteed to need every identity.
function mixed_identity_schedule(shape::CountShape,past,required::Bool)
    width,guards=shape[5],shape[3]
    samples=length(past)
    complete=count(first,past)
    # Treat a direct trial as censored. We cannot measure how much a lazy
    # reader would have restored there. Re-open lazily after such a trial.
    direct=required || (samples>=2 && complete==samples)
    reason=required ? "selected" : direct ? "prior_full" : "on_demand"
    upper=Base.checked_mul(width,guards)
    lower=direct ? upper : 4
    expected=direct ? upper : samples==0 ? nothing : lower+div((upper-lower)*complete,samples)
    # First encounter may include specialization. No timing estimate when
    # only that observation exists or when the physical algorithm changed.
    expected_ns=if !direct && samples>=2
        sort!([past[i][2] for i in 2:samples])[samples÷2]
    end
    return (;reason,lower,upper,samples,complete,expected,expected_ns)
end

# Check the producer against the reader contract and actual past observations.
# Verify the lower median by counting its ranks, without re-sorting the sample.
function verify_identity_schedule(plan,shape,past,required)
    _,forms,guards,separated,width,_=shape
    forms>=2 && guards>=3 && 0<separated<guards && iseven(width) &&
        1<=width÷2<=forms && all(r->last(r)>=0,past) || return false
    n=length(past)
    plan.samples==n<=8 && plan.complete==sum(first,past;init=0) || return false
    plan.upper==Base.checked_mul(guards,width) || return false
    if required || (n>=2 && all(first,past))
        return plan.reason==(required ? "selected" : "prior_full") &&
            plan.lower==plan.expected==plan.upper && isnothing(plan.expected_ns)
    end
    plan.reason=="on_demand" && plan.lower==4 || return false
    iszero(n) && return isnothing(plan.expected) && isnothing(plan.expected_ns)
    plan.expected isa Int && plan.lower<=plan.expected<=plan.upper &&
        0<=sum(r->first(r) ? plan.upper : plan.lower,past)-plan.expected*n<n || return false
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
function settle_computation_plan!(decision)
    start=time_ns()
    memory=effect_definition_memo().planner
    before=decision["before_ref"]
    command=decision["command_id"]
    selected=action_key(decision["action"])
    supplement=get(decision,"scalar_supplement",nothing)
    stages=isnothing(supplement) ? (decision["scalar_work"],) : (decision["scalar_work"],supplement.work)
    rows=NamedTuple[]
    first_deviation=nothing
    for (stage,work) in enumerate(stages), (vote_id,vote) in pairs(work.competition),
        (attempt,group) in pairs(get(vote,:attempts,()))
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
    end
    # A live run has no paired alternative. No timing delta is an equivalence proof.
    comparison=compare_count_deliveries(nothing,nothing)
    ledger=(;version=1,before,command,selected,rows,first_deviation,comparison)
    if haskey(decision,"count_settlement")
        prior=decision["count_settlement"]
        prior.ledger==ledger || error("Count settlement changed its sealed readers")
        return prior
    end
    return decision["count_settlement"]=(;ledger,memory.previous_maintenance,monitoring_ns=Int(time_ns()-start))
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
    samples=Dict{CountShape,Tuple{Bool,Int,Int}}()
    supplement=get(decision,"scalar_supplement",nothing)
    stages=isnothing(supplement) ? (decision["scalar_work"],) : (decision["scalar_work"],supplement.work)
    for stage in stages, vote in stage.competition, group in get(vote,:attempts,())
        row=group.demand
        isnothing(row) && continue
        plan=row.physical
        isnothing(plan) && continue
        plan.reason in ("selected","withdrawn") && continue
        shape=count_shape(first(vote.action),row,div(group.active,row.guards),plan.direct_reads)
        if plan.reason=="prior_full"
            delete!(memory.history,shape)
            filter!(!=(shape),memory.order)
            continue
        end
        part=row.partition
        settled=part["restored"]==part["postponed"]
        cost=Int(row.generation_ns)+part["restore_ns"]+part["definition_ns"]
        all_read,total,n=get(samples,shape,(true,0,0))
        samples[shape]=(all_read && settled,total+cost,n+1)
    end
    for (shape,(settled,total,n)) in sort!(collect(samples);by=first)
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
    if !isnothing(settlement)
        memory.committed[ledger.command]=stamp
        for row in ledger.rows
            get!(memory.first_seen,row.shape,ledger.command)
        end
        memory.previous_maintenance=(;ledger.command,history_ns=Int(time_ns()-start))
    end
    return nothing
end
