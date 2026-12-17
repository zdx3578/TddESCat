# A process-local physical cost model. The key describes the reader and
# shape, never a qualification. No learned answer or time enters ranking.
const CountShape=Tuple{Int,Int,Int,Int,Int,Bool}
const CountSamples=Vector{Tuple{Bool,Int}}
struct CountPlanMemory
    history::Dict{CountShape,CountSamples}
    order::Vector{CountShape}
end
CountPlanMemory()=CountPlanMemory(Dict(),CountShape[])

count_shape(id,row,width,direct)=(id,row.forms,row.guards,row.separated,width,direct)

# The ordinary mixed-zero contract has exactly two truth classes, each
# requiring the first expression in its two semantics for the body readers.
# Only an already selected supplement is guaranteed to need every identity.
function count_physical_plan(memory,p,row,action,required)
    start=time_ns()
    width=2length(isnothing(p.dormant) ? p.alternatives : p.dormant.active)
    shape=count_shape(action["id"],row,width,p.direct)
    past=get(memory.history,shape,())
    samples=length(past)
    complete=count(first,past)
    # Treat a direct trial as censored. We cannot measure how much a lazy
    # reader would have restored there. Re-open lazily after such a trial.
    direct=required || (samples>=2 && complete==samples)
    reason=required ? "selected" : direct ? "prior_full" : "on_demand"
    upper=width*row.guards
    lower=direct ? upper : 4
    expected=direct ? upper : samples==0 ? nothing : lower+div((upper-lower)*complete,samples)
    # First encounter may include specialization. No timing estimate when
    # only that observation exists or when the physical algorithm changed.
    expected_ns=if !direct && samples>=2
        sort!([past[i][2] for i in 2:samples])[samples÷2]
    end
    return (;reason,lower,upper,samples,complete,expected,expected_ns,direct_reads=p.direct,
            planning_ns=Int(time_ns()-start))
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
    for stage in stages, vote in stage.competition, group in vote.attempts
        row=group.demand
        isnothing(row) && continue
        plan=row.physical
        isnothing(plan) && continue
        plan.reason=="selected" && continue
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
