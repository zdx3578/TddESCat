# A projection belongs to one immutable proposal frame. We only share physical
# counts. Ownership, guards, hypotheses and their evidence stay on every reader.
const NUMERIC_TRIAL_PROJECTIONS=Base.ScopedValues.ScopedValue{Union{Nothing,IdDict{Any,Any}}}(nothing)

mutable struct MeterRoleProjection
    observed::Dict{MotionShape,Vector{MotionShape}}
    displays::Vector{NamedTuple}
    counts::Vector{Int}
    readings::Vector{Tuple{String,Int}}
    bindings::Int
    inputs::Int
    templates::Dict{MotionShape,Tuple{Int,Bool}}
    names::Dict{String,Tuple{MotionShape,Int,Bool}}
    requests::Int
    covered::Int
    rejected::Int
    sealed::Bool
end

function numeric_component_counts(groups)
    counts=zeros(Int,16)
    for shape in groups
        counts[Int(first(shape)[3])+1]+=1
    end
    return counts
end

function meter_role_projection(frame,groups,meters)
    displays=NamedTuple[]
    readings=Tuple{String,Int}[]
    for m in meters
        n=read_meter(frame,m)
        isnothing(n) && continue
        push!(readings,("display/$(meter_identity(m))",n))
        b=m.face.box
        m.face.fill!=m.blank && m.face.rim ∉ (m.face.fill,m.blank) || continue
        push!(displays,(;binding=m,n,capacity=meter_length(b),thickness=meter_thickness(b)))
    end
    return MeterRoleProjection(group_by_shape(groups),displays,numeric_component_counts(groups),readings,
        length(meters),0,Dict(),Dict(),0,0,0,false)
end

# The current learning round can revisit the same archived frame from
# many historical targets. Reuse component extraction and calibrated reads
# only when both the original pixels and the complete bindings still match.
# A new proposal releases these temporary observations. No row or verdict
# is retained here and neither side of a frame pair can supply the other.
function numeric_training_view(frame,meters)
    cache=NUMERIC_TRIAL_PROJECTIONS[]
    if !NUMERIC_ROLE_DEMAND[] || isnothing(cache)
        return (;groups=public_components(frame),projection=nothing)
    end
    prior=get(cache,frame,nothing)
    if !isnothing(prior) && prior.snapshot==frame && prior.bindings==Tuple(meters)
        count_work!("numeric_training_frames_reused")
        return prior.view
    end
    groups=public_components(frame)
    projection=meter_role_projection(frame,groups,meters)
    view=(;groups,projection)
    cache[frame]=(;snapshot=copy(frame),bindings=Tuple(meters),view)
    count_work!("numeric_training_frames_read")
    return view
end

# An all-visible count and a role with the same template read the same
# components. Use the verified meter projection only for the physical
# cardinality. Preserve real members for geometry, external lookalikes,
# click binding and independent output replay. Non-display domains still
# use their own exclusions and can therefore be unknown.
function projected_count_members!(plan,template)
    members=get(plan.observed,template,nothing)
    if plan.sealed && !haskey(plan.templates,template)
        # A late template must not retroactively reject an absence already
        # consumed by another reader. Use the raw frame's exact index.
        return isnothing(members) ? MotionShape[] : unique(members)
    end
    plan.requests+=1
    n,verified=get!(() -> project_meter_template(plan,template),plan.templates,template)
    plan.covered+=verified
    if verified
        count_work!("numeric_target_projection_verified")
    end
    isnothing(members) && return MotionShape[]
    length(members)==n || error("Count projection lost its component witnesses")
    return unique(members)
end

# A historical template is a candidate only if it is exactly a homogeneous
# rectangular component in the same orientation. Colours are learned bindings.
function project_meter_template(plan,template;record_rejection=true)
    actual=get(plan.observed,template,())
    direct=length(actual)
    (isempty(template) || isempty(plan.displays)) && return (direct,false)
    ink=first(template)[3]
    width=maximum(first,template)+1
    height=maximum(c->c[2],template)+1
    width*height==length(template) && all(enumerate(template)) do (i,c)
        x,y=divrem(i-1,height)
        c==(x,y,ink)
    end || return (direct,false)
    expected=Set{Pixel}()
    matching=NamedTuple[]
    for d in plan.displays
        m=d.binding
        ink in (m.face.fill,m.blank) || continue
        b=m.face.box
        length_axis,thickness=meter_axis(b)==1 ? (width,height) : (height,width)
        thickness==d.thickness && length_axis<=d.capacity || continue
        push!(matching,d)
        filled=ink==m.face.fill
        extent=filled ? d.n : d.capacity-d.n
        extent==length_axis || continue
        origin=filled==m.from_end ? d.capacity-extent : 0
        push!(expected,meter_point(b,origin,0))
    end
    isempty(matching) && return (direct,false)
    # Count unrelated equal shapes separately. Even two displays with identical
    # dimensions must produce the same set of anchors as the component reader.
    inside=Set{Pixel}()
    for shape in actual
        any(d->in_display(shape,d.binding),matching) && push!(inside,anchor(shape))
    end
    if expected!=inside
        record_rejection && (plan.rejected+=1)
        return (direct,false)
    end
    return (length(expected)+(direct-length(inside)),true)
end

# Freeze the union of readable role templates before any absence can be
# cached. A role name has one meaning throughout a proposal frame.
function freeze_role_projection!(plan,roles)
    plan.sealed && error("Role projection already frozen")
    templates=Dict{String,MotionShape}()
    for (name,template) in roles
        get!(templates,name,template)==template || error("Conflicting role identity in a frozen frame")
    end
    if !isempty(templates)
        plan.inputs+=1
        for name in sort!(collect(keys(templates)))
            projected_role_count!(plan,name,templates[name])
        end
    end
    plan.sealed=true
    return plan
end

function projected_role_count!(plan,name,template)
    plan.requests+=1
    old=get(plan.names,name,nothing)
    if !isnothing(old) && (old[1]===template || old[1]==template)
        count,verified=old[2],old[3]
    else
        plan.sealed && error("Late role projection after preflight")
        count,verified=get!(() -> project_meter_template(plan,template),plan.templates,template)
        plan.names[name]=(template,count,verified)
    end
    plan.covered+=verified
    return count
end

function projection_snapshot(projections)
    requests=covered=templates=verified=rejected=0
    scans=inputs=meter_reads=meter_reuses=0
    for p in values(projections)
        scans+=1
        inputs+=p.inputs
        meter_reads+=p.bindings
        meter_reuses+=max(0,p.inputs-1)*p.bindings
        requests+=p.requests
        covered+=p.covered
        templates+=length(p.templates)
        verified+=count(last,values(p.templates))
        rejected+=p.rejected
    end
    return (;requests,covered,templates,verified,rejected,reused=covered-verified,inputs,scans,meter_reads,meter_reuses)
end
