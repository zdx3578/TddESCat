# Rejected numerical effects often refer to the same role, even across
# different grammars. Freeze it once per proposed dispatch. No object from
# these lookup tables is shared with the next command or a resumed session.
const QUERY_ROLE_VERSION=1

function query_role_library()
    return (;roles=Dict{String,Any}(),languages=Dict{String,Dict{String,String}}(),
        states=Dict{String,Any}(),role_ids=IdDict{Any,String}(),
        language_ids=IdDict{Any,String}(),state_ids=IdDict{Any,String}())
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

function query_scope!(library,raw)
    isnothing(library) && return parse_json(JSON.json(raw))
    language=get!(library.language_ids,raw.language) do
        refs=Dict{String,String}(name=>query_material_id!(library.roles,library.role_ids,role)
            for (name,role) in raw.language)
        key=compute_digest(refs)
        get!(library.languages,key,refs)
        key
    end
    state=query_material_id!(library.states,library.state_ids,raw.state)
    return parse_json(JSON.json(merge(raw,(;language,state))))
end

function frozen_query_roles(library)
    return (;version=QUERY_ROLE_VERSION,library.roles,library.languages,library.states)
end
