# Inspect the whole support at each response frame. A matching shape proves
# an appearance at that instant only. It never certifies identity or an unseen
# intermediate path.
function binding_extent(templates,binding)
    isnothing(binding) && return nothing
    template=templates[binding.orientation]
    x,y=binding.point
    return (x+minimum(first,template),y+minimum(p->p[2],template),
        x+maximum(first,template),y+maximum(p->p[2],template))
end

function relative_side(box,reference,axis)
    isnothing(box) && return nothing
    box[axis+2]<reference[axis] && return -1
    box[axis]>reference[axis+2] && return 1
    return 0
end

function component_extent(group)
    xs=extrema(first,group)
    ys=extrema(p->p[2],group)
    return (xs[1],ys[1],xs[2],ys[2])
end

# The relative side of a finite visible reference is a separate query from
# occupancy between frames. Screen reference stability requires the exact same
# coloured component at all sampled phases, not just the same bounding box.
function occupation_program(query,frame,responses,phases,boundary)
    version=get(query,:occupation_version,1)
    strict_integer(version) && version in (1,2) || throw(ArgumentError("Unknown occupation version"))
    length(responses)==length(phases)>0 || throw(ArgumentError("Invalid public phase count"))
    if version==2
        all(i->strict_integer(phases[i].phase) && phases[i].phase==i-1,eachindex(phases)) ||
            throw(ArgumentError("Missing or reordered public phase"))
        scope=semantic_hash([query.before_ref,query.scope,query.action])
        samples=Union{Bool,Nothing}[boundary==:continuous && !isnothing(p.binding) ? true : nothing for p in phases]
        timing=sampled_coverage(scope,"response","phase",samples,0,length(samples)-1)
        extra=(;timing)
    else
        extra=(;)
    end
    templates=(query.role,query.orientations...)
    origin=binding_extent(templates,query.binding)
    sequence=[binding_extent(templates,p.binding) for p in phases]
    finish=last(sequence)
    missing=findall(isnothing,sequence).-1
    empty_result(status)=(;status,origin,sequence,missing,references=NamedTuple[],extra...)
    boundary==:continuous || return empty_result(:outside_extent)
    isnothing(finish) && return empty_result(:unbound)
    # Restrict the search to nonempty intervals strictly between the two
    # complete supports. No grid of hypothetical trajectories is built.
    axes=[i for i in (1,2) if origin[i+2]+1<finish[i] || finish[i+2]+1<origin[i]]
    isempty(axes) && return empty_result(:no_interval)
    candidates=NamedTuple[]
    for group in public_components(frame)
        box=component_extent(group)
        for axis in axes
            entry=relative_side(origin,box,axis)
            entry!=0 && entry == -relative_side(finish,box,axis) || continue
            transverse=3-axis
            box[transverse]<=max(origin[transverse+2],finish[transverse+2]) &&
                box[transverse+2]>=min(origin[transverse],finish[transverse]) || continue
            push!(candidates,(;box,axis,entry,identity=canonical_bytes(sort(group))))
        end
    end
    isempty(candidates) && return empty_result(:no_reference)
    chosen=Set(c.box for c in candidates)
    # Test the original material independently in every visible phase.
    visible=[Set(canonical_bytes(sort(g)) for g in public_components(image)
        if component_extent(g) in chosen) for image in responses]
    references=NamedTuple[]
    for c in candidates
        stationary=[c.identity in v for v in visible]
        sides=[fixed ? relative_side(b,c.box,c.axis) : nothing for (b,fixed) in zip(sequence,stationary)]
        transverse=3-c.axis
        clearance=map(sequence,stationary,sides) do b,fixed,side
            !fixed || isnothing(b) || side!=0 ? nothing :
                max(c.box[transverse]-b[transverse+2],b[transverse]-c.box[transverse+2])-1
        end
        # An unseen or ambiguous role breaks the chain. Endpoints still
        # establish a change of side relative to an unchanged reference.
        side_change=all(stationary) ? :observed : :unknown
        across=findall(==(0),sides).-1
        window=!all(stationary) ? :changing_reference : !isempty(missing) ? :missing_binding :
            isempty(across) ? :unsampled : :sampled
        reference=content_hash(c.identity)
        row=(;c.axis,c.box,c.entry,reference,stationary,sides,side_change,across,clearance,window)
        if version==2
            bound=semantic_hash([scope,c.axis,c.box,reference])
            row=merge(row,(;time_coverage=reference_coverage(bound,row)))
        end
        push!(references,row)
    end
    sort!(references;by=r->(r.axis,r.box,r.reference))
    return (;status=:compared,origin,sequence,missing,references,extra...)
end

# Certify only one uninterrupted *sampled* crossing: the first through
# last aligned sample followed by an observation on the opposite side.
# Distinct passes around the same reference are not a longer passage.
function reference_coverage(scope,row)
    unresolved(reason)=(;status=:unknown,reason)
    row.window==:sampled || return unresolved(row.window)
    first_tick,last_tick=first(row.across),last(row.across)
    exit=last_tick+1
    exit<length(row.sides) && row.sides[exit+1]==-row.entry || return unresolved(:missing_exit)
    seen=map(eachindex(row.sides)) do i
        i-1<=last_tick ? row.sides[i]==0 : row.sides[i]==-row.entry
    end
    result=sampled_coverage(scope,"response","phase",seen,first_tick,exit)
    return (;result...,reason=result.status==:covered ? :sampled_passage : :interrupted_passage)
end
