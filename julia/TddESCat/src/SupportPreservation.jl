# A question about visible continuity. The same template at another
# position does not witness retention of the original component. When
# several occurrences share a template, every original must still exist.
function support_anchors(frame)
    result=Dict{String,Vector{Pixel}}()
    for component in color_components(frame,4).groups
        key=response_digest(shape_template(component))
        push!(get!(Vector{Pixel},result,key),anchor(component))
    end
    foreach(sort!,values(result))
    return result
end

function support_preservation(rows)
    isempty(rows) && return nothing
    allunique(r.event for r in rows) || throw(ArgumentError("Repeated support source"))
    # Fix the carrier using only pre-intervention frames. It cannot depend
    # on which questions turn out to succeed on any of the observations.
    original=[support_anchors(r.before) for r in rows]
    roles=sort!(collect(reduce(intersect,(Set(keys(v)) for v in original))))
    isempty(roles) && return nothing
    needs=SupportNeed[(;support=i) for i in eachindex(roles)]
    strategies=SupportRow[]
    bindings=NamedTuple[]
    for (r,source) in zip(rows,original)
        size(r.before)==size(r.after) || throw(ArgumentError("Unbound reference frame"))
        final=support_anchors(r.after)
        anchors=[source[k] for k in roles]
        missing=[setdiff(source[k],get(final,k,Pixel[])) for k in roles]
        push!(bindings,(;r.event,anchors,missing))
        push!(strategies,(;r.event,retained=findall(isempty,missing)))
    end
    return (;roles,needs,strategies,bindings)
end
