# Compare public appearances, never physical identity. Include also quarter
# turns whose occupied cells differ. They veto ambiguous reads but do not
# create a new motion binding or grant control.
function crossing_templates(query)
    forms=MotionShape[]
    for role in (query.role,query.orientations...)
        form=sort(role)
        for _ in 1:4
            form in forms && break
            push!(forms,form)
            h=maximum(p->p[2],form)
            form=sort!(ColorCell[(h-y,x,c) for (x,y,c) in form])
        end
    end
    return forms
end

function crossing_appearance(frame,forms,binding)
    isnothing(binding) && return false
    actual=spatial_binding(frame,first(forms),@view(forms[2:end]))
    return actual isa NamedTuple && actual.point==binding.point &&
        full_spatial_support(frame,actual.point,forms[actual.orientation])
end

# The destination is a hypothesis. Select only references between the
# pre-action support and every compatible projected pose. A reference is
# an exact coloured component, not a window or a pigment alone.
function crossing_prediction(query,forecast,frame)
    origin=binding_extent((query.role,query.orientations...),query.binding)
    x,y=forecast.destination
    # For a normalized template its anchor lies at the top-left extreme.
    # Short displacements need no component search.
    any(i->origin[i+2]+1<forecast.destination[i] || forecast.destination[i]+1<origin[i],1:2) || return nothing
    forms=crossing_templates(query)
    targets=if isnothing(forecast.orientation)
        forms
    else
        declared=(query.role,query.orientations...)
        1<=forecast.orientation<=length(declared) || return nothing
        (declared[forecast.orientation],)
    end
    endpoints=unique([component_extent([(x+u,y+v) for (u,v,_) in form]) for form in targets])
    all(b->0<=b[1]<=b[3]<size(frame,2) && 0<=b[2]<=b[4]<size(frame,1),endpoints) || return nothing
    axes=[i for i in (1,2) if all(b->origin[i+2]+1<b[i] || b[i+2]+1<origin[i],endpoints)]
    isempty(axes) && return nothing
    candidates=NamedTuple[]
    for group in public_components(frame)
        box=component_extent(group)
        for axis in axes
            entry=relative_side(origin,box,axis)
            entry!=0 || continue
            t=3-axis
            all(endpoints) do b
                relative_side(b,box,axis)==-entry && box[t]<=max(origin[t+2],b[t+2]) &&
                    box[t+2]>=min(origin[t],b[t])
            end || continue
            push!(candidates,(;axis,box,entry,expected=-entry,reference=semantic_hash(sort(group))))
        end
    end
    isempty(candidates) && return nothing
    crossing_appearance(frame,forms,query.binding) || return nothing
    sort!(candidates;by=r->(r.axis,r.box,r.reference))
    return (;version=1,references=candidates)
end

# A bounding-box overlap does not establish contact. On each sampled
# alignment, measure only occupied transverse coordinates on common lines.
# Search the nearest two neighbours, not every pair of support cells.
function crossing_lines(group,axis)
    lines=Dict{Int,Vector{Int}}()
    for cell in group
        push!(get!(Vector{Int},lines,cell[axis]),cell[3-axis])
    end
    foreach(sort!,values(lines))
    return lines
end

function crossing_clearance(lines,axis,form,point)
    worker=NativeActionCategory.CHANNEL[]
    if !isnothing(worker)
        onlines=Dict{Int,Vector{Int}}()
        for p in form
            k=p[axis]+point[axis]
            haskey(lines,k) && !isempty(lines[k]) || continue
            push!(get!(Vector{Int},onlines,k),p[3-axis]+point[3-axis])
        end
        isempty(onlines) && return nothing
        buf=IOBuffer()
        println(buf,"69 ",length(onlines))
        for k in sort!(collect(keys(onlines)))
            a,b=onlines[k],lines[k]
            println(buf,length(a),' ',length(b))
            println(buf,join(a,' '))
            println(buf,join(b,' '))
        end
        gap=only(NativeActionCategory.exchange(worker,buf,"occupied_gap"))
        gap>=-1 || error("Invalid occupied separation")
        return gap
    end
    isnothing(LIVE_AUTHORITY[]) || error("Missing occupied gap solver")
    gap=typemax(Int)
    for p in form
        column=get(lines,p[axis]+point[axis],nothing)
        isnothing(column) && continue
        x=p[3-axis]+point[3-axis]
        i=searchsortedfirst(column,x)
        i>1 && (gap=min(gap,x-column[i-1]-1))
        i<=length(column) && (gap=min(gap,column[i]-x-1))
    end
    return gap==typemax(Int) ? nothing : gap
end

function crossing_feedback(query,frame,responses,observed,continuous)
    frozen=query.side_forecast
    frozen==crossing_prediction(query,query.forecast,frame) || error("Changed pre-action crossing forecast")
    refs=frozen.references
    occupation=observed.occupation
    forms=crossing_templates(query)
    bound=continuous ? [crossing_appearance(image,forms,p.binding) for (image,p) in zip(responses,observed.phases)] : Bool[]
    known=Dict((r.axis,r.reference)=>r for r in occupation.references)
    # A missed destination can leave no observed interval. Recheck only
    # missing, predeclared references before scoring a same-side outcome.
    omitted=Set(r.box for r in refs if !haskey(known,(r.axis,r.reference)))
    retained=Set{String}()
    if !isempty(omitted) && continuous && last(bound)
        union!(retained,[r.reference for r in refs if r.box in omitted])
        for image in responses
            intersect!(retained,[semantic_hash(sort(group)) for group in public_components(image)
                if component_extent(group) in omitted])
            isempty(retained) && break
        end
    end
    material=Dict{String,MotionShape}()
    if continuous && all(bound) && any(r->!isempty(r.across),occupation.references)
        boxes=Set(r.box for r in refs)
        for group in public_components(frame)
            component_extent(group) in boxes && (material[semantic_hash(sort(group))]=group)
        end
    end
    return map(refs) do ref
        row=get(known,(ref.axis,ref.reference),nothing)
        fixed=isnothing(row) ? ref.reference in retained : all(row.stationary)
        readable=continuous && last(bound) && fixed
        side=readable ? relative_side(last(occupation.sequence),ref.box,ref.axis) : nothing
        status=isnothing(side) ? :unknown : side==ref.expected ? :supported : :refuted
        window=!continuous ? :outside_extent : !last(bound) ? :unbound :
            !fixed ? :changing_reference : !all(bound) ? :missing_binding :
            isnothing(row) ? :not_compared : row.window
        samples=NamedTuple[]
        if window==:sampled
            lines=crossing_lines(material[ref.reference],ref.axis)
            for phase in row.across
                binding=observed.phases[phase+1].binding
                form=(query.role,query.orientations...)[binding.orientation]
                gap=crossing_clearance(lines,ref.axis,form,binding.point)
                push!(samples,(;phase,gap))
            end
        end
        return (;ref.axis,ref.reference,side,status,window,samples)
    end
end
