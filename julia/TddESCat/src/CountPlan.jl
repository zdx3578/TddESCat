# A process-local physical cost model. The key describes the reader and
# shape, never a qualification. No learned answer or time enters ranking.
const CountShape=Tuple{Int,Int,Int,Int,Int,Bool}
const CountSamples=Vector{Tuple{Bool,Int}}
struct CountPlanMemory
    history::Dict{CountShape,CountSamples}
    order::Vector{CountShape}
    schedule::NamedTuple
end
function CountPlanMemory()
    schedule=resolve_capability(calculation_methods(),:identity_schedule,(:shape,:prior,:required))
    schedule.ready || error("Missing mixed identity producer")
    return CountPlanMemory(Dict(),CountShape[],schedule)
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

# Consume only sealed decisions, at most one sample per shape per prefix.
# Aggregate their time and require every corresponding reader to have
# requested identities before treating that observation as positive.
function record_count_plan!(decision)
    memo=effect_definition_memo()
    (isnothing(memo) || isnothing(memo.planner) || !haskey(decision,"scalar_work")) && return
    memory=memo.planner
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
    return nothing
end
