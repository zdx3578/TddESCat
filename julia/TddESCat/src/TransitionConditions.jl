# Each member is an observable proposition about a colored component relative
# to the action origin. Keep sufficient statistics for all one-literal guards.
const RectangleFact = Tuple{EndpointBox,UInt8}
mutable struct OutcomeIncidence
    common::Set{RectangleFact}
    seen::Set{RectangleFact}
    examples::Dict{String,String}
    reads::Vector{String}
end
OutcomeIncidence() = OutcomeIncidence(Set(),Set(),Dict(),String[])

mutable struct TransitionCondition
    positive::OutcomeIncidence
    negative::OutcomeIncidence
    domain::Union{Nothing,EndpointBox}
end
TransitionCondition() = TransitionCondition(OutcomeIncidence(),OutcomeIncidence(),nothing)

function rectangle_observation(view,origin)
    bounds = (0,0,size(view.frame,2)-1,size(view.frame,1)-1)
    facts = Set((offset_box(box,.-origin),color) for (box,color) in view.rectangles)
    return (;facts,domain=offset_box(bounds,.-origin))
end

function observe_condition!(condition,observation,positive,context,refs)
    row = positive ? condition.positive : condition.negative
    facts = observation.facts
    old = condition.domain
    d = observation.domain
    condition.domain = isnothing(old) ? d :
        (max(old[1],d[1]),max(old[2],d[2]),min(old[3],d[3]),min(old[4],d[4]))
    fresh = isempty(row.examples)
    changed = fresh || !issubset(row.common,facts) || !issubset(facts,row.seen) || old != condition.domain
    if fresh
        union!(row.common,facts)
    else
        intersect!(row.common,facts)
    end
    union!(row.seen,facts)
    if length(row.examples)<2 && !haskey(row.examples,context)
        row.examples[context] = last(refs)
        changed = true
    end
    changed && union!(row.reads,refs)
    return nothing
end

function applicable_condition(condition,view,origin)
    yes,no = condition.positive,condition.negative
    (length(yes.examples)<2 || isempty(no.examples)) && return nothing
    votes = Set{Bool}()
    clauses = Tuple{Bool,RectangleFact}[]
    for (required,own,other) in ((true,yes,no),(false,no,yes)), fact in own.common
        fact in other.seen && continue
        box,color = fact
        d = condition.domain
        inside_box(d,box[1],box[2]) && inside_box(d,box[3],box[4]) || continue
        absolute = offset_box(box,origin)
        box_in_frame(absolute,view.frame) || return nothing
        push!(votes,(get(view.rectangles,absolute,nothing)==color)==required)
        push!(clauses,(required,fact))
    end
    # Absence of a feature unique to a single failed trial only excludes that
    # instance. Transfer requires a repeated positive discriminator or a
    # negative discriminator reproduced in different observed contexts.
    any(first,clauses) || length(no.examples) >= 2 || return nothing
    length(votes)==1 || return nothing
    sort!(clauses)
    return (;holds=only(votes),clauses,reads=unique([yes.reads;no.reads]))
end
