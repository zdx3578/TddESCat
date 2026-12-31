"""Explain failed identity predictions outside a bound colour support.

Only terminal writes are requested. The ordered adjacent witnesses remain
in GeneratedReads. Neither these fits nor an endpoint match imply control.
"""
module ResidualProcesses
import ..TddESCat as T
const D=T.GeneratedReads
const VERSION=1
const Edit=NTuple{4,Int}    # public x, y, old, new
const Write=NTuple{2,Int}   # row-major site, new
const MODES=("rate","period","consensus","removed","rebuilt")

include("ResidualClocks.jl")

raster_hash(frame)=T.content_hash(vec(permutedims(frame)))
inside(frame,x,y)=0<=x<size(frame,2) && 0<=y<size(frame,1)
blocked(plan,invalid)=plan.method in invalid || plan.binding in invalid ||
    any(in(invalid),plan.sources) || (hasproperty(plan,:ref) && plan.ref in invalid)

# A clock must not bridge a withdrawn event, including an empty event.
# Rebinding at a later *independently established* birth is the caller's
# responsibility. No suffix search here may cherry-pick a convenient phase.
function context(d,colors,start,mode)
    mode in MODES || throw(ArgumentError("Unknown residual program"))
    start>=1 && !isempty(d.frame) || throw(ArgumentError("Invalid residual boundary"))
    group=sort!(unique!(Int[c for c in colors]))
    !isempty(group) && all(c->0<=c<=255,group) || throw(ArgumentError("Empty or invalid support"))
    sources=String[]
    for i in start:length(d.samples)
        s=d.samples[i]
        s.before==(i==1 ? d.anchor : d.samples[i-1].event) &&
            s.event==(i==length(d.samples) ? d.before : d.samples[i+1].before) &&
            size(s.frame)==size(d.frame) && D.legal(s.command) &&
            !isempty(s.event) && s.event!=d.anchor ||
            error("Broken residual prefix")
        push!(sources,s.event)
    end
    allunique(sources) || error("Repeated residual event")
    method=T.semantic_hash(("external-endpoint",VERSION,mode))
    binding=T.semantic_hash((method,group,isempty(sources) ? nothing : first(sources)))
    (;version=VERSION,authority=false,mode,method,binding,group,start,sources,
        extent=size(d.frame),prior=raster_hash(d.frame))
end

function outcome(ctx,invalid,status;trigger=nothing,proof=nothing,
        alternatives=NamedTuple[],writes=Write[])
    body=(;ctx...,trigger,status,proof,alternatives,writes)
    ref=T.semantic_hash(body)
    if ref in invalid
        body=merge(body,(;status="withdrawn",writes=Write[]))
        ref=T.semantic_hash(body)
    end
    (;body...,ref)
end

function exterior(d,i,group)
    sample=d.samples[i]
    after=i==length(d.samples) ? d.frame : d.samples[i+1].frame
    block=Edit[]
    for (p,token) in sample.writes
        old,new=D.ends(token)
        (old in group || new in group) && continue
        D.ink(sample.frame,p)==old && D.ink(after,p)==new && old!=new ||
            error("Unbound exterior endpoint")
        push!(block,(D.point(size(after,2),p)...,old,new))
    end
    sort!(block;by=e->(e[2],e[1]))
end

function path(blocks)
    points=NTuple{3,Int}[(x,y,t) for (t,b) in pairs(blocks) for (x,y,_,_) in b]
    length(points)>=2 || return ("insufficient_path",nothing)
    sort!(points)
    x,y,_=first(points)
    dx,dy=points[2][1]-x,points[2][2]-y
    forward=backward=true
    for i in 2:length(points)
        u,v,t=points[i]
        a,b,s=points[i-1]
        (u,v)!=(a,b) || return ("repeated_site",nothing)
        (u-a,v-b)==(dx,dy) || return ("irregular_path",nothing)
        forward &= s<=t
        backward &= s>=t
    end
    forward || backward || return ("interleaved_path",nothing)
    directions=Edit[] # tail and directed difference
    forward && push!(directions,(last(points)[1],last(points)[2],dx,dy))
    backward && push!(directions,(x,y,-dx,-dy))
    ("defined",directions)
end

function extend_path(frame,directions,paint,k)
    answers=Vector{Write}[]
    failures=String[]
    old,new=paint
    for (x,y,dx,dy) in directions
        edits=Write[]
        for _ in 1:k
            x+=dx
            y+=dy
            if !inside(frame,x,y)
                push!(failures,"outside")
                break
            elseif frame[y+1,x+1]!=old
                push!(failures,"source_changed")
                break
            end
            push!(edits,(D.site(size(frame,2),x,y),new))
        end
        length(edits)==k && push!(answers,sort!(edits))
    end
    unique!(answers)
    isempty(answers) && return (first(failures),Write[])
    length(answers)==1 || return ("direction_disagreement",Write[])
    ("defined",only(answers))
end

# The removal experiment supplies its own generator. It sees the raw
# omissions, including empty moments, *before* any path or clock pruning.
function regenerate(ctx,invalid,trigger,blocks,frame,rebuild)
    isnothing(rebuild) && return outcome(ctx,invalid,"missing_generator";trigger)
    result=rebuild(blocks;extent=size(frame),frame)
    result.authority===false && result.state in ("solved","pending","unknown","conflict") ||
        error("Invalid primitive reconstruction")
    proof=(;result.state,result.certificate)
    result.state=="solved" || return outcome(ctx,invalid,result.state;trigger,proof)
    writes=Write[]
    for (x,y,old,new) in result.edits
        inside(frame,x,y) && frame[y+1,x+1]==old && old!=new && 0<=new<=255 &&
            old ∉ ctx.group && new ∉ ctx.group ||
            return outcome(ctx,invalid,"invalid_reconstruction";trigger,proof)
        push!(writes,(D.site(size(frame,2),x,y),new))
    end
    allunique(first,writes) || return outcome(ctx,invalid,"invalid_reconstruction";trigger,proof)
    outcome(ctx,invalid,"defined";trigger,proof,writes=sort!(writes))
end

"""Freeze one external forecast for all commands sharing the same support and prefix."""
function propose(d,colors,start,invalid;mode="rate",rebuild=nothing)
    ctx=context(d,colors,start,mode)
    blocked(ctx,invalid) && return outcome(ctx,invalid,"withdrawn")
    isempty(ctx.sources) && return outcome(ctx,invalid,"empty")
    blocks=Vector{Edit}[]
    trigger=paint=nothing
    for i in start:length(d.samples)
        block=exterior(d,i,ctx.group)
        push!(blocks,block)
        isempty(block) && continue
        if isnothing(trigger)
            x,y,old,new=first(block)
            trigger=(;slot=i,x,y,old,new)
            mode=="removed" && return outcome(ctx,invalid,"removed";trigger)
            paint=(old,new)
        end
        mode=="rebuilt" && continue
        for (x,y,old,new) in block
            if (old,new)!=paint
                return outcome(ctx,invalid,"mixed_transform";trigger,proof=(;slot=i,x,y,old,new))
            end
        end
    end
    isnothing(trigger) && return outcome(ctx,invalid,"no_failure")
    mode=="rebuilt" && return regenerate(ctx,invalid,trigger,blocks,d.frame,rebuild)
    state,directions=path(blocks)
    lengths=length.(blocks)
    spatial=(;lengths,paint,directions)
    state=="defined" || return outcome(ctx,invalid,state;trigger,proof=spatial)
    clock=clocks(lengths,mode)
    proof=(;spatial...,clock=clock.proof,count=clock.count)
    alternatives=clock.alternatives
    clock.status=="defined" || return outcome(ctx,invalid,clock.status;trigger,proof,alternatives)
    status,writes=extend_path(d.frame,directions,paint,clock.count)
    outcome(ctx,invalid,status;trigger,proof,alternatives,writes)
end

function verify(plan,d,colors,start,invalid;kwargs...)
    expected=propose(d,colors,start,invalid;kwargs...)
    T.semantic_hash(expected)==T.semantic_hash(plan) || error("Residual certificate or prefix changed")
    expected
end

sealed(plan)=plan.ref==T.semantic_hash(Base.structdiff(plan,(;plan.ref)))

"""Include both old and predicted supports, even unchanged cells, in claimed."""
function protect(plan,claimed;invalid=(),frame=nothing)
    plan.status=="defined" && !blocked(plan,invalid) && sealed(plan) &&
        (isnothing(frame) || (size(frame)==plan.extent && raster_hash(frame)==plan.prior)) &&
        all(w->first(w) ∉ claimed,plan.writes)
end

function measure(plan,colors,before,after;claimed=(),invalid=())
    sealed(plan) && size(before)==size(after)==plan.extent && raster_hash(before)==plan.prior &&
        sort!(unique!(Int[c for c in colors]))==plan.group ||
        error("External payment outside the frozen support")
    status=blocked(plan,invalid) ? "withdrawn" : plan.status
    status=="defined" && !protect(plan,claimed) && (status="protected")
    if status!="defined"
        return (;status,correct=nothing,missed=Int[],wrong=Int[],extra=Int[])
    end
    predicted=Dict(plan.writes)
    missed=Int[]
    wrong=Int[]
    for p in 1:length(before)
        old,new=D.ink(before,p),D.ink(after,p)
        (old==new || old in plan.group || new in plan.group) && continue
        value=pop!(predicted,p,nothing)
        if isnothing(value)
            push!(missed,p)
        elseif value!=new
            push!(wrong,p)
        end
    end
    extra=sort!(collect(keys(predicted)))
    (;status,correct=isempty(missed)&&isempty(wrong)&&isempty(extra),missed,wrong,extra)
end

end
