"""Advance one consumer on one frozen prefix. No action is dispatched here."""
function advance_search!(knowledge,snapshot,event)
    required=(:prefix,:anchor,:phase,:menu,:generation,:protection,:permissions,:build,:catalog)
    for field in required
        hasproperty(snapshot,field) && !isnothing(getproperty(snapshot,field)) ||
            throw(ArgumentError("Missing search snapshot field $field"))
    end
    all(s->s isa String && !isempty(s),(snapshot.prefix,snapshot.anchor,event.origin)) ||
        throw(ArgumentError("Empty search origin"))
    event.kind in (:observed_use,:available_change,:before_use,:receipt,:withdrawal) &&
        snapshot.phase in (:before,:after) || throw(ArgumentError("Unknown search event or phase"))
    event.kind==:before_use && snapshot.phase!=:before && throw(ArgumentError("Late prospective search"))
    if event.kind==:receipt
        snapshot.phase==:after && event.origin==snapshot.prefix || throw(ArgumentError("Crossed receipt"))
    end
    search_step!(knowledge,snapshot,event)
end
const UNIFIED_SEARCH_VERSION=2
const SEARCH_MODES=(:full,:shadow,:no_failure,:no_opportunity,:no_discovery,:no_retention)
const SEARCH_MODE=Base.ScopedValues.ScopedValue{Symbol}(:full)
search_mode()=SEARCH_MODE[]
configured_search_mode(config)=checked_search_mode(get(config.execution,"unified_search_mode","full"))
function checked_search_mode(value)
    value isa AbstractString || throw(ArgumentError("Expected a search mode string"))
    index=findfirst(m->String(m)==value,SEARCH_MODES)
    isnothing(index) && throw(ArgumentError("Unknown search comparison group"))
    SEARCH_MODES[index]
end

include("SearchCatalog.jl")

# Nondeterministic obligations use the existing joint kernel, including its
# all-member conflict witness. An absent reading never supplies a negative.
struct JointUse
    kind::Symbol
    origin::String
    bindings::Vector{String}
    columns::Vector{Vector{Union{Int,Nothing}}}
    choices::Vector{Union{Nothing,Set{Int}}}
    limit::Int
    resume::Union{Nothing,String}
end
JointUse(origin,bindings,columns,choices;limit=4096,resume=nothing)=
    JointUse(:observed_use,origin,bindings,columns,choices,limit,resume)

function resume_search(e::JointUse,answer;limit=4096)
    answer.status==:pending || throw(ArgumentError("No live continuation"))
    JointUse(e.origin,e.bindings,e.columns,e.choices;limit,resume=answer.proof.cursor.seal)
end

function search_step!(k,s,e::JointUse)
    e.kind==:observed_use && s.phase==:after && s.prefix==e.origin || throw(ArgumentError("Unobserved joint use"))
    bank=k.constructions
    slot=semantic_hash(("joint",s.anchor,e.origin))
    rows=[isnothing(row) ? nothing : sort!(collect(row)) for row in e.choices]
    material=(;e.bindings,e.columns,rows,s.prefix,s.anchor,s.generation,s.build,s.catalog)
    old=get(bank.search_events,slot,nothing)
    if !isnothing(old)
        old.material==material || throw(ArgumentError("Changed joint occurrence"))
        if !isdisjoint(k.dependencies.invalid,(e.origin,s.anchor,e.bindings...))
            delete!(bank.search_frontiers,slot)
            return (;status=:withdrawn,reason=:evidence)
        end
        isnothing(e.resume) && return deepcopy(old.result)
    end
    prior=get(bank.search_frontiers,slot,nothing)
    isnothing(prior) ? isnothing(e.resume) || throw(ArgumentError("Spent joint cursor")) :
        prior.seal==e.resume || throw(ArgumentError("Foreign joint cursor"))
    isdisjoint(k.dependencies.invalid,(e.origin,s.anchor,e.bindings...)) ||
        return (;status=:withdrawn,reason=:evidence)
    proof=witnessed_joint_refinements(e.columns,e.choices;bindings=e.bindings,limit=e.limit,resume=prior)
    status=proof.status=="limited" ? :pending : proof.status=="complete" ? :ready :
        proof.status in ("inseparable","inconsistent_row") ? :exhausted : :waiting
    result=(;status,proof)
    bank.search_events[slot]=(;material=deepcopy(material),result=deepcopy(result))
    if status==:pending
        bank.search_frontiers[slot]=deepcopy(proof.cursor)
    else
        delete!(bank.search_frontiers,slot)
    end
    result
end
include("SearchPartitions.jl")
include("SearchEvidence.jl")
include("SearchMethods.jl")
include("SearchDomain.jl")
include("SearchSettlement.jl")
