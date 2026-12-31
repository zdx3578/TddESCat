# Single-owner use. Acknowledgements can never train the operation
# currently being proposed. The ledger stores evidence, not full frames.
mutable struct MethodHistory
    through::Int
    current::Union{Nothing,String}
    seen::Set{String}
    lessons::Vector{NamedTuple}
    methods::Vector{NamedTuple}
    withdrawn::Set{String}
    refine::Bool
    typed::Bool
    counts::Dict{String,Vector{Int}}
end
MethodHistory(;refine=true,typed=true)=MethodHistory(0,nothing,Set{String}(),NamedTuple[],NamedTuple[],
    Set{String}(),refine,typed,Dict{String,Vector{Int}}())

# A parent can supply more than one kind of correction. An earlier
# unrelated expression, or a call that did not yet contract anything,
# cannot consume the opportunity to teach another applicable method.
# Independence is still checked on parents and all original roots.
function covers_lesson(history,prior,lesson)
    prior.parent==lesson.parent || return false
    history.typed || return true
    isdisjoint((prior.seal,prior.issue),history.withdrawn) &&
        isdisjoint(prior.roots,history.withdrawn) || return false
    prior.shape==lesson.shape && prior.used==lesson.used || return false
    isnothing(lesson.used) || prior.usage.contracted>0 || lesson.usage.contracted==0
end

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
    any(r->covers_lesson(history,r,lesson),history.lessons) && return absent
    ancestor=latest(history)
    push!(history.lessons,lesson)
    active=history.refine && !isnothing(ancestor)
    active && (history.counts[lesson.issue]=copy(packet.counts))
    for prior in history.lessons[1:end-1]
        prior.used==lesson.used || continue
        method=induce(prior,lesson;ancestor,invalid=history.withdrawn)
        isnothing(method) && continue
        if active
            method.seal in history.withdrawn && continue
            candidate=upgrade(method,prior,lesson,history.counts[prior.issue],packet.counts)
            if !isnothing(candidate)
                method=candidate
            elseif hasproperty(ancestor.program,:eliminate)
                continue
            end
        end
        method.seal in history.withdrawn && continue
        push!(history.methods,method)
        return (;outcome,first,learned=method)
    end
    absent
end
