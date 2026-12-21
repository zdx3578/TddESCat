# Calibration is for a final image change, never an estimate of level
# progress. Counters are local to a continuous confirmed prefix. A rate
# with no denominator is absent, even if the program has a point forecast.
const OPERATOR_MONITOR_VERSION=1

mutable struct OperatorMonitor
    head::Union{Nothing,String}
    counts::Dict{Tuple{Int,String},Tuple{Int,Int}}
    recent::Vector{NamedTuple}
end
OperatorMonitor()=OperatorMonitor(nothing,Dict(),NamedTuple[])

function operator_signal(contract)
    contract.status=="forecast" || return contract.status
    clock=all(p->p.kind in ("clock","strip"),contract.parts)
    held=all(p->isempty(p.writes),contract.parts)
    return clock ? (held ? "clock_held" : "clock_advanced") : held ? "held" : "writes"
end

function monitor_rate(memory,before,id,signal)
    memory.head==before || return nothing
    n,k=get(memory.counts,(id,signal),(0,0))
    return iszero(n) ? nothing : (;observations=n,changes=k)
end

function freeze_operator_judgment(memory,contract)
    id=contract.command[1]
    signal=operator_signal(contract)
    history=monitor_rate(memory,contract.before,id,"")
    conditioned=monitor_rate(memory,contract.before,id,signal)
    return (;version=OPERATOR_MONITOR_VERSION,contract.before,contract.command,signal,history,conditioned)
end

function operator_loss(rate,changed)
    (isnothing(rate) || isnothing(changed)) && return nothing
    return (numerator=(rate.changes-rate.observations*Int(changed))^2,denominator=rate.observations^2)
end

function settle_operator_judgment(frozen,verdict,pattern,action)
    frozen.version==OPERATOR_MONITOR_VERSION && frozen.before==pattern.before &&
        frozen.command==action_key(action) && verdict.event==pattern.event ||
        error("Detached operator judgment")
    comparable=!isnothing(verdict.changed) && frozen.command[1] in 1:6
    changed=comparable ? !iszero(verdict.changed) : nothing
    # A complete witness for the final frame is not a witness for the
    # intervening phases. If there were additional writes, retain them.
    edits=comparable ? sum(w->length(w.edits)÷4,pattern.windows;init=0) : nothing
    quiet=comparable && verdict.status=="supported" && edits==verdict.changed &&
        frozen.signal in ("clock_advanced","clock_held","held")
    return (;frozen...,verdict.event,status=verdict.status,changed,edits,quiet,
        history_loss=operator_loss(frozen.history,changed),
        conditioned_loss=operator_loss(frozen.conditioned,changed))
end

function observe_operator!(memory,feedback)
    mark_cognitive_write!(:operator_monitor)
    if memory.head!=feedback.before || isnothing(feedback.changed)
        empty!(memory.counts)
        empty!(memory.recent)
    end
    memory.head=feedback.event
    isnothing(feedback.changed) && return
    for key in ((feedback.command[1],""),(feedback.command[1],feedback.signal))
        n,k=get(memory.counts,key,(0,0))
        memory.counts[key]=(n+1,k+Int(feedback.changed))
    end
    length(memory.recent)>=2 && popfirst!(memory.recent)
    push!(memory.recent,feedback)
end
