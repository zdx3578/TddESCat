# The object key is relative to this command's origin. Do not pair a point
# from one component with a pigment or direction witnessed on another.
function endpoint_contact_count(o,key,shift,ink)
    hasproperty(o,:contacts) && haskey(o.objects,key) || return nothing
    box=last(key)
    dx,dy=shift
    inside_box(o.domain,box[1]+dx,box[2]+dy) &&
        inside_box(o.domain,box[3]+dx,box[4]+dy) || return nothing
    return get(o.contacts[key],(shift,ink),0)
end

function endpoint_contact_cuts!(atoms,rows)
    all(r->hasproperty(r,:outcome) && hasproperty(r.observation,:contacts),rows) || return
    # First index roles on their existing shape and unordered neighbours.
    # Only inspect oriented edges on the unresolved, two-label slices.
    bins=Dict{Tuple,Vector{Int}}()
    for (i,row) in enumerate(rows)
        row.outcome.truth in (:supported,:refuted) || continue
        for (role,colors) in row.observation.objects
            length(colors)>1 || continue
            key=(role,Tuple(sort!(collect(colors))))
            push!(get!(Vector{Int},bins,key),i)
        end
    end
    for ((role,colors),indices) in bins
        labels=[rows[i].outcome.truth==:supported for i in indices]
        allequal(labels) && continue
        for shift in FOUR_NEIGHBORS, ink in colors
            counts=[endpoint_contact_count(rows[i].observation,role,shift,ink) for i in indices]
            known=findall(!isnothing,counts)
            isempty(known) && continue
            lo,hi=extrema(counts[i] for i in known)
            lo==hi && continue
            for cut in unique(Int[counts[i] for i in known if counts[i]>lo])
                # Both signs are projected later by the existing guard frontier.
                any(i->labels[i],known) && any(i->!labels[i],known) || continue
                push!(atoms,("contact_count_at_least",role...,shift,ink,cut))
            end
        end
    end
end
