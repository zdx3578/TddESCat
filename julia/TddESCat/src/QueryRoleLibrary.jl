# Rejected numerical effects often refer to the same role, even across
# different grammars. Freeze it once per proposed dispatch. No object from
# these lookup tables is shared with the next command or a resumed session.
const QUERY_ROLE_VERSION=1

function query_role_library()
    return (;branches=Dict{Any,Vector{NamedTuple}}(),roles=Dict{String,Any}(),languages=Dict{String,Dict{String,String}}(),
        states=Dict{String,Any}(),role_ids=IdDict{Any,String}(),
        language_ids=IdDict{Any,String}(),state_ids=IdDict{Any,String}(),
        observations=Dict{NumericObservationState,String}())
end

# The frontier is read-only between binding and arbitration. Identity is
# only a fast path for the live object. Records and inputs are always keyed
# by the typed digest of the public material, never by object identity.
function query_material_id!(records,ids,raw)
    return get!(ids,raw) do
        wire=parse_json(JSON.json(raw))
        key=compute_digest(wire)
        get!(records,key,wire)
        key
    end
end

function query_state_id!(library,state)
    state isa NumericObservationState || return query_material_id!(library.states,library.state_ids,state)
    # Independent ports build separate dictionaries for the same readings.
    # Compare every slot and feature before serialization. Retain a private
    # key so revising an input dictionary cannot silently change a lookup.
    id=get(library.observations,state,nothing)
    isnothing(id) || return id
    frozen=(slots=copy(state.slots),features=copy(state.features))
    wire=parse_json(JSON.json(state))
    key=compute_digest(wire)
    get!(library.states,key,wire)
    library.observations[frozen]=key
    return key
end

function query_scope!(library,raw)
    isnothing(library) && return parse_json(JSON.json(raw))
    language=get!(library.language_ids,raw.language) do
        refs=Dict{String,String}(name=>query_material_id!(library.roles,library.role_ids,role)
            for (name,role) in raw.language)
        key=compute_digest(refs)
        get!(library.languages,key,refs)
        key
    end
    state=query_state_id!(library,raw.state)
    return parse_json(JSON.json(merge(raw,(;language,state))))
end

function frozen_query_roles(library)
    return (;version=QUERY_ROLE_VERSION,library.roles,library.languages,library.states)
end

# scalar_branch_material depends on all the images, including their ordered
# witnesses. Missing results additionally need the actual operands to tell
# a failed read from a value outside the codomain. The query library dies
# before the next dispatch. These vectors are immutable during arbitration.
function query_scalar_branches!(library,part)
    images=part.images
    build()=NamedTuple[scalar_branch_material(image,part) for image in images]
    (isnothing(library) || length(images)<4) && return build()
    operands=any(i->isnothing(i.value),images) ? (part.basis,part.numeric_state.slots) : nothing
    return get!(build,library.branches,(part.instance,images,operands))
end
