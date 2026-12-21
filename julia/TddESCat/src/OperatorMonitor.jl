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

# A pair of paid, correctly predicted, distinct point interventions which
# only exposed a strip (or left every frame fixed) supplies a contrast.
# It does not establish that every point or future click is ineffective.
function operator_probe(memory,before,id)
    memory.head==before && 1<=id<=5 && length(memory.recent)==2 || return nothing
    a,b=memory.recent
    a.command[1]==b.command[1]==6 && a.command!=b.command && a.quiet && b.quiet &&
        a.event==b.before && b.event==before || return nothing
    witness(r)=(;r.event,r.command,r.signal,r.edits)
    return (;version=1,source=[witness(a),witness(b)],history=monitor_rate(memory,before,id,""))
end

function bind_operator_probes!(offers,memory,before)
    for (i,p) in pairs(offers)
        p.reason=="sample_action_alternative" && isnothing(p.goal) || continue
        probe=operator_probe(memory,before,p.action["id"])
        isnothing(probe) || (offers[i]=merge(p,(operator_probe=probe,)))
    end
end

# Reopen only already scheduled, otherwise eligible primitives. No new
# action may interrupt a protected question, a paid continuation or a
# spatial trial. On the remaining tied alternatives prefer the ones with
# fewer real samples, without treating an unknown outcome as a success.
function operator_reopen(offers,ready)
    isempty(ready) && return String[]
    best=typemax(Int)
    extra=String[]
    for p in offers
        if p.question in ready
            p.source==:intervention && !p.control && p.reason=="probe_visible_object" && p.action["id"]==6 &&
                !hasproperty(p,:permutation_probe) && !hasproperty(p,:pulse_probe) &&
                !hasproperty(p,:slot_probes) || return String[]
        elseif hasproperty(p,:operator_probe)
            h=p.operator_probe.history
            n=isnothing(h) ? 0 : h.observations
            n>best && continue
            if n<best
                best=n
                empty!(extra)
            end
            push!(extra,p.question)
        end
    end
    return sort!(unique!(extra))
end

function paired_operator_judgment(memory,contract,comparison,trials,frame,index)
    result=freeze_operator_judgment(memory,contract)
    exp=get(something(comparison,(;)),:operator_experiment,nothing)
    isnothing(exp) && return result
    # This is a pure prediction on the original input, with no simulated
    # receipt and no write to the learning or service ledgers.
    original=measured_response_operator(trials,contract.before,frame,exp.without.action,index)
    original.command!=contract.command && exp.changed_command || error("Unchanged observation experiment")
    return merge(result,(without=freeze_operator_judgment(memory,original),without_operator=original,unissued_outcome=nothing))
end
