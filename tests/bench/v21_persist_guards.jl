# The projected poses are separate from the immutable samples. No inferred
# pose is stored as an observation, a new law or an independent witness.
const Cell=Effects.RebindPoint
const Paint=Dict{Cell,UInt8}
include("v21_persist_cap.jl")

mutable struct PathCondition
    track::Effects.RebindTrack
    rule::NamedTuple
    pose::Effects.TrackPose
    grown::Bool
end

mutable struct ConditionCursor
    contact::Union{Nothing,Effects.RebindContacts}
    current::Union{Nothing,Effects.ContactPose}
    path::Union{Nothing,PathCondition}
    notes::Vector{String}
    diagrams::Vector{String}
    cap::ConditionCAP
end

# Keep the original proposal order and native equalizer. The wrapper is
# confined to rebind_predict and does not change the original memory object.
struct ConditionalView
    bank::Effects.RebindMemory
    conditions::ConditionCursor
end
Base.getproperty(v::ConditionalView,key::Symbol)=key in (:bank,:conditions) ?
    getfield(v,key) : getproperty(getfield(v,:bank),key)

struct ConditionTrace <: AbstractVector{NamedTuple}
    events::Vector{NamedTuple}
    cursor::ConditionCursor
end
Base.size(t::ConditionTrace)=size(t.events)
Base.getindex(t::ConditionTrace,i::Int)=t.events[i]
Base.IndexStyle(::Type{ConditionTrace})=IndexLinear()
Base.push!(t::ConditionTrace,item)=(push!(t.events,item);t)

function Effects.rebind_predict(v::ConditionalView,frame,cmd;trace,kwargs...)
    Effects.rebind_predict(v.bank,frame,cmd;trace=ConditionTrace(trace,v.conditions),kwargs...)
end

function note!(c,kind,status;data="-",rows=())
    ids=isempty(rows) ? "-" : join((r.event for r in rows),':')
    push!(c.notes,join((kind,status,ids,data),','))
end

function members(dst)
    join((join((x,y,Int(dst[(x,y)])),':') for (x,y) in sort!(collect(keys(dst)))),';')
end

function condition_commit!(taken,dst,trace,kind,frame,rows,held)
    if isempty(dst)
        note!(trace.cursor,kind,:empty;rows)
        return
    end
    Effects.rebind_commit!(taken,dst,trace,kind,frame,rows;held)
    note!(trace.cursor,kind,last(trace).status;rows,data=members(dst))
end

function condition_cursor(base,cap)
    c=ConditionCursor(nothing,nothing,nothing,String[],String[],cap)
    base.attached || return c
    m=base.anchor
    if !isnothing(m.contacts) && !isempty(m.contacts.samples)
        c.contact=m.contacts
        c.current=last(c.contact.samples).after
    end
    if !isnothing(m.track) && !isempty(m.track.history)
        rule=Effects.track_protocol(m.track)
        # track_protocol constructs the paths and the unfinished suffix
        # from the prefix. Only these private arrays may advance.
        isnothing(rule) || (c.path=PathCondition(m.track,rule,last(m.track.history).after,false))
    end
    c
end

same_pose(a,b)=!isnothing(a) && !isnothing(b) && a.active==b.active &&
    a.others==b.others && a.edge==b.edge

function projected_contact!(c,memory,prior,command,image)
    model=c.contact
    isnothing(model) && return
    function stop(reason)
        c.contact=c.current=nothing
        note!(c,:contact,reason)
    end
    before=c.current
    same_pose(before,Effects.contact_read(prior,model.shape)) || return stop(:unbound)
    actual=Effects.contact_read(image,model.shape)
    isnothing(actual) && return stop(:unreadable)
    c.current=actual
    # An already represented example is handled by the original reader.
    isnothing(memory.contacts) || return
    haskey(model.law.disputed,command) && return stop(:disputed)
    candidate=command[1]==6 ? Effects.contact_switch(model,before,command) :
        Effects.contact_motion(model,prior,before,command)
    isnothing(candidate) && return stop(:unconfirmed)
    drawn=Effects.contact_paint(model,candidate)
    isnothing(drawn) && return stop(:overlap)
    seen=Paint(p=>Effects.contact_get(image,p) for p in Effects.contact_members(model.shape,actual))
    bound_by_cap!(c,:contact_site,drawn,seen) || return stop(:misaligned)
    same_pose(candidate,actual) || return stop(:nonunique)
    rows=@view memory.records[end-length(model.samples)+1:end]
    note!(c,:contact,:bound;data=members(drawn),rows)
end

function contact_decision!(c,model,frame,current,command,result)
    click=first(command)==6
    function guard(pose,image,cmd)
        if click
            target=Effects.contact_click(model,pose,cmd)
            return target isa Symbol ? target : :other
        end
        step=model.law.motions[cmd]
        surface=Effects.contact_profile(model.shape,image,pose,step)
        isnothing(surface) ? haskey(pose.others,pose.active.+step) : surface
    end
    answer(a,b)=1+Int(a.active!=b.active)+2*Int(a.others!=b.others)
    question=guard(current,frame,command)
    rows=NTuple{3,Int}[]
    for s in model.samples
        cmd=s.row.command
        (click ? first(cmd)==6 : cmd==command) || continue
        prior=guard(s.before,s.row.before,cmd)
        push!(rows,(parse(Int,s.row.event),1+Int(prior!=question),answer(s.before,s.after)))
    end
    if !click && !any(r->r[2]==1,rows)
        # Try the same observed surface in the coordinates of each
        # previously measured motion. Never mix click and motion probes.
        shared=NTuple{3,Int}[]
        for s in model.samples
            cmd=s.row.command
            haskey(model.law.motions,cmd) || continue
            prior=guard(s.before,s.row.before,cmd)
            push!(shared,(parse(Int,s.row.event),1+Int(prior!=question),answer(s.before,s.after)))
        end
        if any(r->r[2]==1,shared)
            return determined_by_cap!(c,:contact_transfer,shared,answer(current,result))
        end
        # With no directly comparable site, a motion must already agree
        # over the whole command fiber as well as pass the surface law.
        return determined_by_cap!(c,:contact_all,[(i,1,v) for (i,_,v) in rows],answer(current,result))
    end
    determined_by_cap!(c,click ? :contact_select : :contact_move,rows,answer(current,result))
end

function Effects.contact_predict!(taken,memory,frame,command,trace::ConditionTrace,held,requested,clock)
    c=trace.cursor
    model=c.contact
    if !isnothing(memory.contacts) || isnothing(model)
        return Effects.contact_predict!(taken,memory,frame,command,trace.events,held,requested,clock)
    end
    current=c.current
    rows=@view memory.records[end-length(model.samples)+1:end]
    reject(status)=note!(c,:contact,status;rows)
    haskey(model.law.disputed,command) && return reject(:opposed)
    result=command[1]==6 ? Effects.contact_switch(model,current,command) :
        Effects.contact_motion(model,frame,current,command)
    isnothing(result) && return reject(:unmeasured)
    contact_decision!(c,model,frame,current,command,result) || return reject(:ambiguous)
    dst=Effects.contact_paint(model,result)
    isnothing(dst) && return reject(:overlap)
    sites=Effects.contact_members(model.shape,current)
    for p in sites
        haskey(dst,p) && continue
        p in model.law.unstable && return reject(:unstable)
        if p in model.unknown
            origin=only(o for o in Effects.contact_origins(current) if p.-o in model.shape.mask)
            restored=Effects.contact_reveal(model,origin,p.-origin)
            isnothing(restored) && return reject(:occluded)
            dst[p]=restored
        else
            dst[p]=Effects.contact_get(model.terrain,p)
        end
    end
    # A held cell must be supported in place or by a previous measured
    # hold at the same offset of a stationary active support.
    witnessed(p,v)=any(r->Effects.contact_get(r.before,p)==Effects.contact_get(r.after,p)==v,rows)
    filter!(dst) do kv
        p,v=kv
        (Effects.contact_get(frame,p)!=v || witnessed(p,v)) && return true
        offset=p.-current.active
        current.active==result.active && offset in model.shape.mask || return false
        any(model.samples) do sample
            a=sample.before.active
            a==sample.after.active && Effects.contact_get(sample.row.before,a.+offset)==
                Effects.contact_get(sample.row.after,a.+offset)==v
        end
    end
    residual=model.law.residual
    xs=Set(p[1] for p in residual)
    ys=Set(p[2] for p in residual)
    horizontal=length(xs)>1 && length(ys)==1
    vertical=length(xs)==1 && length(ys)>1
    for (x,y,a,_) in requested
        p=(x,y)
        Effects.contact_in(frame,p) && Effects.contact_get(frame,p)==a || continue
        (haskey(dst,p) || haskey(clock,x*size(frame,1)+y+1) || p in sites) && continue
        ((!horizontal && x in xs) || (!vertical && y in ys)) && continue
        if p ∉ model.law.touched
            any(step->p.-step in sites,values(model.law.motions)) || continue
        end
        witnessed(p,a) && (dst[p]=a)
    end
    condition_commit!(taken,dst,trace,:contact,frame,rows,held)
end

include("v21_persist_tracks.jl")

function refresh_conditions!(c,branch,frame,command,image)
    empty!(c.notes)
    empty!(c.diagrams)
    m=branch.rebindings
    projected_contact!(c,m,frame,command,image)
    projected_track!(c,m,frame,command,image)
    if (isnothing(c.contact) || !isnothing(m.contacts)) && (isnothing(c.path) || !c.path.grown)
        return branch
    end
    merge(branch,(;rebindings=ConditionalView(m,c)))
end
