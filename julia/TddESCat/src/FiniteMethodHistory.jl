# Single-owner use. Acknowledgements can never train the operation
# currently being proposed. The ledger stores evidence, not full frames.
mutable struct MethodHistory
    through::Int
    current::Union{Nothing,String}
    seen::Set{String}
    lessons::Vector{NamedTuple}
    methods::Vector{NamedTuple}
    withdrawn::Set{String}
end
MethodHistory()=MethodHistory(0,nothing,Set{String}(),NamedTuple[],NamedTuple[],Set{String}())

function latest(history)
    for method in Iterators.reverse(history.methods)
        isdisjoint([method.seal;method.lineage;method.roots],history.withdrawn) && return method
    end
    nothing
end

function freeze!(history,blocks;parent,roots,epoch,kwargs...)
    isnothing(history.current) && epoch>history.through || error("Overlapping or out-of-order issue")
    packet=propose(blocks;parent,roots,epoch,method=latest(history),invalid=history.withdrawn,kwargs...)
    history.current=packet.seal
    packet
end

function receive!(history,packet,actual,confirmation;independent)
    history.current==packet.seal && history.through<packet.epoch || error("Unissued method receipt")
    outcome=settle(packet,actual,confirmation;invalid=history.withdrawn)
    independent isa Bool || throw(ArgumentError("Missing independent support decision"))
    first=independent && outcome.fresh && confirmation ∉ history.seen
    confirmation isa String && !isempty(confirmation) && push!(history.seen,confirmation)
    history.current=nothing
    history.through=packet.epoch
    absent=(;outcome,first,learned=nothing)
    lesson=outcome.lesson
    first && !isnothing(lesson) || return absent
    any(r->r.parent==lesson.parent,history.lessons) && return absent
    ancestor=latest(history)
    push!(history.lessons,lesson)
    for prior in history.lessons[1:end-1]
        prior.used==lesson.used || continue
        method=induce(prior,lesson;ancestor,invalid=history.withdrawn)
        isnothing(method) && continue
        push!(history.methods,method)
        return (;outcome,first,learned=method)
    end
    absent
end
