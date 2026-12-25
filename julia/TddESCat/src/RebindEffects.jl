# Relative public object motion. All cells and offsets inside a body use
# zero-based (column,row) coordinates. Before/after arrays are read only.
const RebindCell = Tuple{Int,Int,UInt8}
const RebindWrite = NTuple{5,Int}
const RebindStencil = Vector{Tuple{Int,Int,UInt8,UInt8}}
const RebindMotion = NTuple{3,Int}
const RebindClass = Tuple{Bool,UInt8,Int,Int}

struct RebindBody
    column::Int
    row::Int
    width::Int
    height::Int
    form::Vector{RebindCell}
    mixed::Bool
    primary::UInt8
    inside::Vector{UInt8}
end

struct RebindOccurrence
    event::String
    body::RebindBody
    action::Command
    outcome::Union{Nothing,RebindMotion}
    filled::Union{Nothing,UInt8}
    entered::Vector{UInt8}
    frame::Matrix{UInt8}
    local_response::RebindStencil
end

struct RebindSwitch
    event::String
    body::RebindBody
    trigger::Int
    signal::UInt8
    value::Union{Nothing,UInt8}
    partners::Vector{Tuple{RebindBody,UInt8}}
end

struct RebindShift
    event::String
    action::Command
    edits::RebindStencil
    colors::Vector{Tuple{UInt8,UInt8}}
    signal::Int
end

struct RebindPair
    event::String
    source::String
    condition::NTuple{4,Int}
    colors::Vector{Tuple{UInt8,UInt8}}
    restored::Bool
end

# Public endpoint bindings permit exact replay after withdrawal. A break
# severs continuity while retaining independently observed examples.
struct RebindEvent
    event::String
    command::Command
    before::Matrix{UInt8}
    after::Matrix{UInt8}
    continuous::Bool
end

# Opposed moving boundaries can change the area of two supports without
# preserving either shape. Infer the observed stride from pure strips, then
# test it on every changed member, including multicolour labels on the edge.
struct RebindBand
    line::Int
    first::Int
    last::Int
    shift::Int
end
struct RebindBoundary
    event::String
    transpose::Bool
    before::Matrix{UInt8}
    after::Matrix{UInt8}
    bands::Vector{RebindBand}
end

function rebind_band_fit(a,b,line,lo,hi,d)
    for i in lo:hi
        source=i-d
        1<=source<=size(a,2) || continue
        a[line,source]==b[line,i] || return false
    end
    true
end

function rebind_boundaries(before,after,event)
    result=RebindBoundary[]
    before==after && return result
    for swap in (false,true)
        a=swap ? transpose(before) : before
        b=swap ? transpose(after) : after
        h,w=size(a)
        runs=NTuple{3,Int}[]
        examples=Dict{Tuple{Int,UInt8,UInt8},Int}()
        for j in 1:h
            lo=0
            hi=0
            for x in 1:w
                a[j,x]==b[j,x] && continue
                lo==0 && (lo=x)
                hi=x
            end
            lo==0 && continue
            push!(runs,(j,lo,hi))
            color=a[j,lo]
            value=b[j,lo]
            all(i->a[j,i]==color && b[j,i]==value,lo:hi) || continue
            width=hi-lo+1
            for d in (width,-width)
                rebind_band_fit(a,b,j,lo,hi,d) || continue
                key=(d,color,value)
                examples[key]=get(examples,key,0)+1
            end
        end
        widths=unique!(Int[d for ((d,p,q),n) in examples if d>0 && n>1 && get(examples,(-d,q,p),0)>1])
        length(widths)==1 || continue
        stride=only(widths)
        bands=RebindBand[]
        for (line,lo,hi) in runs
            hi-lo+1>=stride || continue
            forward=rebind_band_fit(a,b,line,lo,hi,stride)
            reverse=rebind_band_fit(a,b,line,lo,hi,-stride)
            forward==reverse && continue
            push!(bands,RebindBand(line,lo,hi,forward ? stride : -stride))
        end
        # An isolated timer mark may share the direction of a band. Require
        # a neighbouring strip in the same moving region as a witness.
        bands=filter(bands) do s
            any(t->t.shift==s.shift && abs(t.line-s.line)==1 &&
                max(s.first,t.first)<=min(s.last,t.last)+1,bands)
        end
        all(sign->count(s->sign*s.shift>0,bands)>1,(1,-1)) || continue
        push!(result,RebindBoundary(event,swap,before,after,bands))
    end
    result
end

# A candidate origin is obtained from the input values at both the prior
# and displaced positions. A strip learned at a clipped edge may become
# fully visible when moved back into the frame.
function rebind_offset(a,b,frame,band,offset)
    j=band.line
    for i in band.first:band.last
        k=i+offset
        frame[j,k]==a[j,i] || return false
        source=k-band.shift
        if 1<=source<=size(a,2)
            frame[j,source]==b[j,i] || return false
        elseif 1<=i-band.shift<=size(a,2)
            return false
        end
    end
    true
end

function rebind_propagate(rule,current)
    size(rule.before)==size(current) || return nothing
    a,b=rule.transpose ? (transpose(rule.before),transpose(rule.after)) : (rule.before,rule.after)
    frame=rule.transpose ? transpose(current) : current
    w=size(frame,2)
    writes=Dict{Tuple{Int,Int},UInt8}()
    for sign in (-1,1)
        votes=zeros(Int,2w+1)
        for s in rule.bands
            sign*s.shift>0 || continue
            for offset in 1-s.first:w-s.last
                rebind_offset(a,b,frame,s,offset) || continue
                votes[w+1+offset]+=s.last-s.first+1
            end
        end
        high=maximum(votes)
        high>0 && count(==(high),votes)==1 || return nothing
        offset=argmax(votes)-w-1
        supported=0
        for s in rule.bands
            sign*s.shift>0 && 1<=s.first+offset && s.last+offset<=w || continue
            rebind_offset(a,b,frame,s,offset) || continue
            supported+=1
            for i in s.first:s.last
                x,y=i+offset-1,s.line-1
                target=rule.transpose ? (y,x) : (x,y)
                a[s.line,i]==b[s.line,i] || (writes[target]=b[s.line,i])
            end
        end
        supported>1 || return nothing
    end
    (;writes)
end

function rebind_boundary!(taken,memory,frame,command,trace)
    bank=get(memory.boundaries,command,nothing)
    isnothing(bank) && return
    best=Dict{Tuple{Int,Int},UInt8}()
    support=RebindBoundary[]
    for rule in bank
        proposal=rebind_propagate(rule,frame)
        isnothing(proposal) && continue
        candidate=proposal.writes
        if any(p->haskey(best,p) && best[p]!=candidate[p],keys(candidate))
            isnothing(trace) || rebind_note!(trace,:boundary,:ambiguous,bank;support,conflict=(rule,))
            return
        end
        push!(support,rule)
        merge!(best,candidate)
    end
    isempty(best) && return
    # If an earlier identical intervention met the same concrete preconditions,
    # it must not contradict any of the proposed outputs.
    rows=filter(r->r.command==command && size(r.before)==size(frame),memory.records)
    for row in rows
        all(p->row.before[p[2]+1,p[1]+1]==frame[p[2]+1,p[1]+1],keys(best)) || continue
        if any(p->row.after[p[2]+1,p[1]+1]!=best[p],keys(best))
            isnothing(trace) || rebind_note!(trace,:boundary,:counterexample,rows;support,conflict=(row,))
            return
        end
    end
    rebind_commit!(taken,best,trace,:boundary,frame,rows;support)
end

include("LinkedMembers.jl")
include("MemberFamilies.jl")
include("CarriedMembers.jl")
include("ConvergentEffects.jl")
include("RigidSupports.jl")
include("IndexedPatches.jl")
include("TrajectoryEffects.jl")
include("ContactSupports.jl")
include("TransferSupports.jl")
include("ExtensionSupports.jl")
include("FacingSupports.jl")
include("WidgetSupports.jl")
include("PanelExchange.jl")
include("TransitSupports.jl")
include("AlignmentSupports.jl")
include("RouteSupports.jl")
include("MarkerSupports.jl")

mutable struct RebindMemory
    markers::RebindMarkers
    route::Union{Nothing,RebindRoute}
    alignments::Vector{RebindAlignment}
    transit::Union{Nothing,RebindTransit}
    catalog::Vector{RebindBasis}
    widget::Union{Nothing,RebindWidget}
    facing::Union{Nothing,RebindFacing}
    extension::Union{Nothing,RebindExtension}
    transfer::Union{Nothing,RebindTransfer}
    contacts::Union{Nothing,RebindContacts}
    track::Union{Nothing,RebindTrack}
    patch::Union{Nothing,IndexedPatch}
    layer::Union{Nothing,RebindLayer}
    convergence::RebindConvergence
    transport::RebindTransport
    link::Union{Nothing,RebindLink}
    family::Union{Nothing,FamilyModel}
    boundaries::Dict{Command,Vector{RebindBoundary}}
    serial::Int
    records::Vector{RebindEvent}
    shift::Union{Nothing,RebindShift}
    pairs::Dict{Tuple{Int,Int,Bool},Vector{RebindPair}}
    switches::Dict{UInt8,Vector{RebindSwitch}}
    index::Dict{Tuple{Int,RebindClass},Vector{RebindOccurrence}}
    covered::Dict{Tuple{Int,Int},Tuple{UInt8,UInt8,String}}
    observed::Matrix{UInt8}
    roles::Vector{Tuple{RebindBody,RebindClass}}
end
RebindMemory()=RebindMemory(RebindMarkers(MarkerBasis[],MarkerRejection[]),nothing,RebindAlignment[],nothing,RebindBasis[],nothing,nothing,nothing,nothing,nothing,nothing,nothing,nothing,RebindConvergence(),RebindTransport(),nothing,nothing,Dict(),0,RebindEvent[],nothing,Dict(),Dict(),Dict(),Dict(),zeros(UInt8,0,0),Tuple{RebindBody,RebindClass}[])
function rebind_break!(memory::RebindMemory)
    isnothing(memory.family) || (memory.family.attached=false)
    memory.shift=nothing
    marker_archive!(memory)
    rebound_archive!(memory)
    memory.layer=nothing
    isnothing(memory.facing) || (memory.facing.overlay.active=nothing)
    isnothing(memory.link) || (memory.link.pose=nothing)
    empty!(memory.covered)
    fill!(memory.convergence.active,false)
    empty!(memory.transport.under)
    memory.observed=zeros(UInt8,0,0)
    empty!(memory.roles)
    nothing
end

# Propose both a connected single-colour support and a joined foreground
# support. A proposal still has to recur as one transformed coloured set.
function rebind_bodies(frame)
    counts=zeros(Int,256)
    for color in frame
        counts[Int(color)+1]+=1
    end
    background=argmax(counts)-1
    h,w=size(frame)
    visited=falses(h,w)
    queue=Tuple{Int,Int}[]
    result=RebindBody[]
    for mixed in (false,true)
        fill!(visited,false)
        for x in 1:w, y in 1:h
            visited[y,x] && continue
            seed=frame[y,x]
            if mixed && seed==background
                continue
            end
            empty!(queue)
            push!(queue,(x,y))
            visited[y,x]=true
            lo=hi=x
            top=bottom=y
            index=0
            many=false
            while index<length(queue)
                index+=1
                u,v=queue[index]
                lo=min(lo,u); hi=max(hi,u)
                top=min(top,v); bottom=max(bottom,v)
                many|=frame[v,u]!=seed
                for (dx,dy) in ((0,1),(0,-1),(1,0),(-1,0))
                    i,j=u+dx,v+dy
                    (1<=i<=w && 1<=j<=h && !visited[j,i]) || continue
                    (mixed ? frame[j,i]!=background : frame[j,i]==seed) || continue
                    visited[j,i]=true
                    push!(queue,(i,j))
                end
            end
            (mixed && !many || 2length(queue)>length(frame)) && continue
            form=RebindCell[(i-lo,j-top,frame[j,i]) for (i,j) in queue]
            sort!(form)
            primary=UInt8(seed)
            if mixed
                fill!(counts,0)
                for (_,_,value) in form
                    counts[Int(value)+1]+=1
                end
                primary=UInt8(argmax(counts)-1)
            end
            inside=UInt8[]
            if !mixed && 2length(form)>(hi-lo+1)*(bottom-top+1)
                for i in lo+1:hi-1, j in top+1:bottom-1
                    frame[j,i]==seed || push!(inside,frame[j,i])
                end
            end
            push!(result,RebindBody(lo-1,top-1,hi-lo+1,bottom-top+1,form,mixed,primary,inside))
        end
    end
    result
end

function rebind_roles(bodies)
    buckets=Dict{Tuple{Bool,UInt8,Vector{RebindCell}},Vector{RebindBody}}()
    for body in bodies
        push!(get!(Vector{RebindBody},buckets,(body.mixed,body.primary,body.form)),body)
    end
    roles=Tuple{RebindBody,RebindClass}[]
    for bucket in values(buckets)
        sort!(bucket;by=b->(b.column,b.row))
        for (rank,b) in pairs(bucket)
            push!(roles,(b,(b.mixed,b.primary,length(bucket),rank)))
        end
    end
    sort!(roles;by=p->(!p[1].mixed,-length(p[1].form),p[1].column,p[1].row))
end

function rebind_form(body,turn)
    turn==0 && return body.form
    w,h=body.width,body.height
    return sort!(RebindCell[turn==1 ? (h-y-1,x,v) :
        turn==2 ? (w-x-1,h-y-1,v) : (y,w-x-1,v) for (x,y,v) in body.form])
end

function rebind_place(body,motion)
    turn,dx,dy=motion
    w,h=isodd(turn) ? (body.height,body.width) : (body.width,body.height)
    x=2body.column+dx+body.width-w
    y=2body.row+dy+body.height-h
    iseven(x) && iseven(y) || return nothing
    x,y=div(x,2),div(y,2)
    (;x,y,w,h,form=rebind_form(body,turn))
end

function rebind_moved(source,targets)
    matches=filter(b->b.mixed==source.mixed && b.primary==source.primary &&
        length(b.form)==length(source.form) && b.width+b.height==source.width+source.height,targets)
    isempty(matches) && return nothing
    best=nothing
    cost=typemax(Int)
    for turn in 0:3
        next=rebind_form(source,turn)
        for b in matches
            b.form==next || continue
            dx=2*(b.column-source.column)+b.width-source.width
            dy=2*(b.row-source.row)+b.height-source.height
            score=dx*dx+dy*dy+(turn==0 ? 0 : 1)
            if score<cost
                cost=score
                best=(turn,dx,dy)
            elseif score==cost && best!=(turn,dx,dy)
                best=nothing
            end
        end
        cost==0 && return nothing
    end
    best
end

function rebind_parts(body,placed)
    src=Dict((body.column+x,body.row+y)=>v for (x,y,v) in body.form)
    dst=Dict((placed.x+x,placed.y+y)=>v for (x,y,v) in placed.form)
    src,dst
end

# Include every adjacent change that accompanied a departing or arriving
# member. This retains shadows and the background revealed at the old pose.
function rebind_stencil(body,src,dst,before,after)
    pending=collect(keys(src))
    append!(pending,keys(dst))
    seen=Set{Tuple{Int,Int}}()
    stencil=RebindStencil()
    while !isempty(pending)
        x,y=pop!(pending)
        checkbounds(Bool,before,y+1,x+1) || continue
        prior=before[y+1,x+1]
        value=after[y+1,x+1]
        (prior==value || (x,y) in seen) && continue
        push!(seen,(x,y))
        push!(stencil,(x-body.column,y-body.row,prior,value))
        for i in x-1:x+1, j in y-1:y+1
            (i,j) in seen || push!(pending,(i,j))
        end
    end
    sort!(stencil)
end

function rebind_fits(stencil,body,frame)
    for (dx,dy,old,_) in stencil
        x=body.column+dx+1
        y=body.row+dy+1
        checkbounds(Bool,frame,y,x) && frame[y,x]==old || return false
    end
    true
end

# A selected member can keep its geometry while changing colour. Record a
# simultaneous release on another member only when that entire support
# persists as well. The release can be rebound after a move or a turn.
function rebind_marker(roles,command)
    _,x,y=command
    for (body,_) in roles
        body.mixed && continue
        dx,dy=x-body.column,y-body.row
        0<=dx<body.width && 0<=dy<body.height || continue
        (dx,dy,body.primary) in body.form && return body
    end
    nothing
end

function rebind_selection(body,command,frame,marker)
    body.mixed && return 0
    _,x,y=command
    dx=x-body.column
    dy=y-body.row
    if 0<=dx<body.width && 0<=dy<body.height
        frame[y+1,x+1]==body.primary && (dx,dy,body.primary) in body.form && return 3
        return !isnothing(marker) && length(marker.form)<length(body.form) ? 2 : 0
    end
    !isnothing(marker) && length(marker.form)<length(body.form) || return 0
    for (x,y,_) in marker.form
        a=marker.column+x-body.column
        b=marker.row+y-body.row
        -1<=a<=body.width && -1<=b<=body.height || continue
        any(p->abs(p[1]-a)+abs(p[2]-b)==1,body.form) && return 1
    end
    return 0
end

function rebind_same_body(a,b)
    a.primary==b.primary && length(a.form)==length(b.form) &&
        a.width+a.height==b.width+b.height || return false
    any(t->rebind_form(a,t)==b.form,0:3)
end

function rebind_switches!(memory,roles,targets,before,command,after,event)
    stable=Tuple{RebindBody,UInt8}[]
    for (b,_) in roles
        (b.mixed || length(b.form)==1) && continue
        x,y,_=first(b.form)
        value=after[y+b.row+1,x+b.column+1]
        value!=b.primary || continue
        all(p->after[b.row+p[2]+1,b.column+p[1]+1]==value,b.form) || continue
        any(t->!t.mixed && t.primary==value && t.row==b.row && t.column==b.column &&
            length(t.form)==length(b.form),targets) || continue
        push!(stable,(b,value))
    end
    marker=rebind_marker(roles,command)
    signal=before[command[3]+1,command[2]+1]
    for (b,_) in roles
        length(b.form)>1 || continue
        trigger=rebind_selection(b,command,before,marker)
        trigger>0 || continue
        index=findfirst(t->first(t)===b,stable)
        value=isnothing(index) ? nothing : last(stable[index])
        partners=filter(t->first(t)!==b && (first(t).primary==value ||
            first(t).primary==b.primary && last(t)==value),stable)
        push!(get!(Vector{RebindSwitch},memory.switches,b.primary),RebindSwitch(event,b,trigger,signal,value,partners))
    end
end

# Tracing is optional. Emit a whole proposal only after checking overlapping
# writes. Supporting events and the counterexamples inspected stay separate.
function rebind_note!(trace,kind,status,rows;body=nothing,motion=nothing,source=(),
        support=rows,conflict=(),proposal=nothing,frame=nothing)
    isnothing(trace) && return nothing
    reads=unique!(String[r.event for r in rows])
    append!(reads,source)
    if eltype(rows)===RebindPair
        append!(reads,(r.source for r in rows))
    end
    members=isnothing(body) ? nothing : (body.column,body.row,body.width,body.height,length(body.form))
    edits=isnothing(proposal) ? RebindWrite[] :
        sort!(RebindWrite[(0,x,y,frame[y+1,x+1],v) for ((x,y),v) in proposal if frame[y+1,x+1]!=v])
    held=kind ∉ (:family,:linked,:convergence,:rigid,:indexed,:track,:contact,:transfer,:extension,:facing,:widget,:occlusion,:transit,:transit_panel,:alignment,:route,:marker,:foreground) || isnothing(proposal) ? RebindWrite[] :
        sort!(RebindWrite[(0,x,y,v,v) for ((x,y),v) in proposal if frame[y+1,x+1]==v])
    push!(trace,(;kind,status,members,motion,edits,held,reads=unique!(reads),
        support=unique!(String[r.event for r in support]),counterexamples=unique!(String[r.event for r in conflict])))
    nothing
end

# The domain of comparison is the pullback over the concrete site.
# Native replays supply the equalizer. Reject an entire conflicting group,
# including its other writes, rather than silently breaking a member relation.
local_equalizer(pairs) = BitVector(a==b for (a,b) in pairs)
function rebind_commit!(binding,dst,trace,kind,frame,rows;held=nothing,kwargs...)
    taken=binding.writes
    common=sort!([p for p in keys(dst) if haskey(taken,p)])
    contested=false
    if !isempty(common)
        pairs=Tuple{Int,Int}[(taken[p],dst[p]) for p in common]
        answer=binding.equalize(pairs)
        length(answer)==length(pairs) || error("incomplete member equalizer")
        contested=!all(answer)
    end
    if !contested
        merge!(taken,dst)
        if !isnothing(held)
            append!(held,sort!(RebindWrite[(0,x,y,v,v) for ((x,y),v) in dst if frame[y+1,x+1]==v]))
            isempty(common) || unique!(held)
        end
    end
    if !isnothing(trace)
        rebind_note!(trace,kind,contested ? :conflict : :issued,rows;frame,proposal=dst,kwargs...)
    end
    nothing
end

function rebind_select!(taken,memory,roles,frame,command,trace)
    marker=rebind_marker(roles,command)
    signal=frame[command[3]+1,command[2]+1]
    for (b,_) in roles
        (b.mixed || !haskey(memory.switches,b.primary)) && continue
        trigger=rebind_selection(b,command,frame,marker)
        trigger>0 || continue
        rows=filter(r->rebind_same_body(r.body,b),memory.switches[b.primary])
        trigger!=3 && filter!(r->r.trigger==trigger && r.signal==signal,rows)
        any(r->r.trigger==trigger,rows) && filter!(r->r.trigger==trigger,rows)
        any(r->r.signal==signal,rows) && filter!(r->r.signal==signal,rows)
        isempty(rows) && continue
        value=first(rows).value
        if isnothing(value) || !all(r->r.value==value,rows)
            isnothing(trace) || rebind_note!(trace,:selection,:disputed,rows;body=b,
                support=filter(r->!isnothing(r.value),rows),conflict=filter(r->isnothing(r.value)||r.value!=value,rows))
            continue
        end
        group=Dict((b.column+x,b.row+y)=>value for (x,y,_) in b.form)
        for (other,_) in roles
            !other.mixed && other!==b && (other.primary==value || other.primary==b.primary) || continue
            release=unique(last(pair) for r in rows for pair in r.partners if
                rebind_same_body(first(pair),other))
            length(release)==1 || continue
            for (x,y,_) in other.form
                group[(other.column+x,other.row+y)]=only(release)
            end
        end
        rebind_commit!(taken,group,trace,:selection,frame,rows;body=b)
    end
end

# Learn when a legal command reverses a previously displaced support. The
# prior endpoint and the issued command alone define the proposed inverse.
function rebind_shift(before,after,command,event)
    edits=RebindStencil()
    colors=Set{Tuple{UInt8,UInt8}}()
    for x in axes(before,2), y in axes(before,1)
        a,b=before[y,x],after[y,x]
        a==b && continue
        # A lone edit can be an independent clock. Keep the adjacent witnesses
        # for learning an inverse separately from its external residual.
        any(d->checkbounds(Bool,before,y+d[2],x+d[1]) &&
            before[y+d[2],x+d[1]]!=after[y+d[2],x+d[1]],((1,0),(0,1),(-1,0),(0,-1))) || continue
        push!(edits,(x-1,y-1,a,b))
        push!(colors,(a,b))
    end
    isempty(edits) && return nothing
    signal=command[1]==6 ? Int(before[command[3]+1,command[2]+1]) : -1
    RebindShift(event,command,edits,sort!(collect(colors)),signal)
end

function rebind_pair(shift,command,frame)
    previous=shift.action
    scale=shift.signal
    kind=(previous[1],command[1],previous==command)
    under=old=distance=-1
    if command[1]==6
        _,x,y=command
        under=old=Int(frame[y+1,x+1])
        distance=typemax(Int)
        for (i,j,a,_) in shift.edits
            i==x && j==y && (old=Int(a))
            distance=min(distance,max(abs(i-x),abs(j-y)))
        end
    end
    (;kind,condition=(old,under,min(distance,2),scale))
end

function rebind_inverse!(memory,before,command,after,event)
    prior=memory.shift
    if !isnothing(prior)
        task=rebind_pair(prior,command,before)
        restored=all(p->after[p[2]+1,p[1]+1]==p[3],prior.edits)
        observations=get!(Vector{RebindPair},memory.pairs,task.kind)
        push!(observations,RebindPair(event,prior.event,task.condition,prior.colors,restored))
    end
    next=rebind_shift(before,after,command,event)
    if !isnothing(next)
        memory.shift=next
    elseif !isnothing(prior) && any(p->after[p[2]+1,p[1]+1]!=p[4],prior.edits)
        memory.shift=nothing
    end
end

function rebind_restore!(taken,memory,frame,command,trace)
    prior=memory.shift
    isnothing(prior) && return
    task=rebind_pair(prior,command,frame)
    rows=get(memory.pairs,task.kind,nothing)
    isnothing(rows) && return
    rows=filter(r->r.colors==prior.colors && r.condition==task.condition,rows)
    minimum_support=command[1]==6 || prior.action[1]==6 ? 2 : 1
    if length(rows)<minimum_support || !all(r->r.restored,rows)
        if !isnothing(trace) && !isempty(rows)
            rebind_note!(trace,:inverse,:unconfirmed,rows;source=(prior.event,),
                support=filter(r->r.restored,rows),conflict=filter(r->!r.restored,rows))
        end
        return
    end
    dst=Dict((x,y)=>a for (x,y,a,_) in prior.edits)
    rebind_commit!(taken,dst,trace,:inverse,frame,rows;source=(prior.event,))
end

function rebind_learn!(mem::RebindMemory,before,command::Command,frames;event=nothing)
    isempty(frames) && return nothing
    after=last(frames)
    if !(1<=command[1]<=6) || size(before)!=size(after) ||
            (command[1]==6 && !(0<=command[2]<size(before,2) && 0<=command[3]<size(before,1)))
        return rebind_break!(mem)
    end
    label=isnothing(event) ? string(mem.serial+1) : string(event)
    any(r->r.event==label,mem.records) && throw(ArgumentError("Repeated rebind event"))
    adjacent=mem.observed==before
    adjacent || rebind_break!(mem)
    rebind_inverse!(mem,before,command,after,label)
    prior=adjacent ? mem.observed : Matrix{UInt8}(before)
    roles=adjacent ? mem.roles : rebind_roles(rebind_bodies(before))
    filter!(mem.covered) do entry
        (x,y),(top,_)=entry
        after[y+1,x+1]==top
    end
    filter!(entry->after[first(entry)[2]+1,first(entry)[1]+1]==last(entry)[1],mem.transport.under)
    moved=before!=after
    targets=moved ? rebind_bodies(after) : RebindBody[]
    marker_check!(mem,before,command,roles,after,label)
    rebind_learn_layer!(mem,roles,targets,before,after,command,label)
    if command[1]==6
        family_observe!(mem,roles,before,command,after,label,adjacent)
        rebind_track_link!(mem,roles,targets,before,after,command,label,adjacent)
        rebind_switches!(mem,roles,targets,before,command,after,label)
    elseif !isnothing(mem.link)
        mem.link.pose=nothing
    end
    command[1]==6 || isnothing(mem.family) || (mem.family.attached=false)
    carried=Set{Tuple{RebindPoint,RebindPoint}}()
    joined=Set{Tuple{Int,Int}}()
    for (body,key) in roles
        outcome=moved && any(p->after[body.row+p[2]+1,body.column+p[1]+1]!=p[3],body.form) ?
            rebind_moved(body,targets) : nothing
        if !isnothing(outcome) && !body.mixed && length(body.form)>1 && command[1]!=6
            rebind_collect!(mem.transport,body,key,outcome,before,after,command,label,carried)
        end
        if !body.mixed && any(p->(body.column+p[1],body.row+p[2]) in joined,body.form)
            outcome=nothing
        end
        filled=nothing
        entered=UInt8[]
        stencil=RebindStencil()
        if !isnothing(outcome)
            src,dst=rebind_parts(body,rebind_place(body,outcome))
            body.mixed && union!(joined,keys(src))
            stencil=rebind_stencil(body,src,dst,before,after)
            vacated=Set{UInt8}()
            for ((x,y),_) in src
                haskey(dst,(x,y)) || push!(vacated,after[y+1,x+1])
            end
            length(vacated)==1 && (filled=only(vacated))
            for ((x,y),value) in dst
                haskey(src,(x,y)) && continue
                old=before[y+1,x+1]
                push!(entered,old)
                old==value || (mem.covered[(x,y)]=(value,old,label))
            end
            unique!(entered)
        end
        bucket=get!(Vector{RebindOccurrence},mem.index,(command[1],key))
        push!(bucket,RebindOccurrence(label,body,command,outcome,filled,entered,prior,stencil))
    end
    mem.observed=Matrix{UInt8}(after)
    if moved
        rules=rebind_boundaries(prior,mem.observed,label)
        isempty(rules) || append!(get!(Vector{RebindBoundary},mem.boundaries,command),rules)
    end
    mem.roles=moved ? rebind_roles(targets) : roles
    mem.serial+=1
    push!(mem.records,RebindEvent(label,command,prior,mem.observed,adjacent))
    rebind_record_return!(mem,last(mem.records))
    patch_remember!(mem,last(mem.records))
    track_remember!(mem,last(mem.records))
    contact_remember!(mem,last(mem.records),roles)
    transfer_remember!(mem,last(mem.records),roles)
    extension_remember!(mem,last(mem.records))
    facing_remember!(mem,last(mem.records))
    widget_remember!(mem,last(mem.records))
    transit_remember!(mem,last(mem.records))
    alignment_remember!(mem,last(mem.records))
    route_remember!(mem,last(mem.records))
    nothing
end

function rebind_withdraw!(mem::RebindMemory,event)
    label=string(event)
    any(r->r.event==label,mem.records) || return false
    next=RebindMemory()
    for r in mem.records
        if r.event==label
            rebind_break!(next)
            continue
        end
        r.continuous || rebind_break!(next)
        rebind_learn!(next,r.before,r.command,(r.after,);event=r.event)
    end
    isempty(mem.observed) && rebind_break!(next)
    next.serial=mem.serial
    for name in fieldnames(RebindMemory)
        setfield!(mem,name,getfield(next,name))
    end
    true
end

function rebind_related(a,b)
    a.mixed && b.mixed || return false
    a.primary==b.primary || return false
    ta=UInt8[v for (_,_,v) in a.form if v!=a.primary]
    tb=UInt8[v for (_,_,v) in b.form if v!=b.primary]
    sort!(ta)==sort!(tb)
end

function rebind_feasible(frame,body,motion,entering)
    placed=rebind_place(body,motion)
    isnothing(placed) && return false
    0<=placed.x && placed.x+placed.w<=size(frame,2) &&
        0<=placed.y && placed.y+placed.h<=size(frame,1) || return false
    src,dst=rebind_parts(body,placed)
    all(p->haskey(src,p) || frame[p[2]+1,p[1]+1] in entering,keys(dst))
end

# A non-square body may turn around its centre or retain its bounding
# origin. Compare the two readings in the current binding before voting.
function rebind_origin_motion(row,body)
    m=row.outcome
    (isnothing(m) || iseven(m[1])) && return m
    d=row.body.width-row.body.height+body.height-body.width
    (m[1],m[2]+d,m[3]-d)
end

function rebind_alternative(rows,body,command,frame,trace)
    any(r->!isnothing(r.outcome),rows) || return nothing
    options=Dict{RebindMotion,Int}()
    cases=RebindOccurrence[]
    for exact in (true,false)
        for r in rows
            if command[1]==6
                a,b=r.action[2]-r.body.column,r.action[3]-r.body.row
                (a,b)==(command[2]-body.column,command[3]-body.row) || continue
            end
            if exact
                r.body.form==body.form && r.body.inside==body.inside || continue
            else
                rebind_related(r.body,body) || continue
            end
            push!(cases,r)
            if !isnothing(r.outcome)
                options[r.outcome]=get(options,r.outcome,0)+1
            end
        end
        isempty(cases) || break
    end
    isempty(options) && return nothing
    origin=Dict{RebindMotion,Int}()
    for r in cases
        isnothing(r.outcome) && continue
        m=rebind_origin_motion(r,body)
        origin[m]=get(origin,m,0)+1
    end
    fixed=maximum(values(origin))>maximum(values(options)) ||
        maximum(values(origin))==maximum(values(options)) && any(m->isodd(m[1]),keys(options))
    fixed && (options=origin)
    motion=argmax(options)
    count=options[motion]
    outcome(r)=fixed ? rebind_origin_motion(r,body) : r.outcome
    support=filter(r->outcome(r)==motion,cases)
    function reject(reason)
        isnothing(trace) || rebind_note!(trace,:motion,reason,cases;body,motion,support,
            conflict=filter(r->outcome(r)!=motion,cases))
        nothing
    end
    any(p->first(p)!=motion && last(p)==count,options) && return reject(:ambiguous)
    (command[1]==6 || length(body.form)==1) && count<2 && return reject(:unconfirmed)
    abs(motion[2])+abs(motion[3])<=2*(body.width+body.height) || return reject(:displacement)
    exact=first(support).body.form==body.form
    if exact
        viable=unique(r.local_response for r in support if rebind_fits(r.local_response,body,frame))
        if length(viable)==1
            candidate=only(viable)
            if !isempty(candidate) && all(r->r.local_response==candidate ||
                    !rebind_fits(candidate,r.body,r.frame),cases)
                return (;motion,entering=Set{UInt8}(),restored=Set{UInt8}(),stencil=candidate,cases,
                    support=isnothing(trace) ? support : filter(r->r.local_response==candidate,support))
            end
        end
    end
    count*2>length(cases) || return reject(:disputed)
    any(r->length(r.entered)>1 || isnothing(r.filled) && !isempty(r.entered),support) && return reject(:background)
    entering=Set{UInt8}(v for r in support for v in r.entered)
    restored=Set{UInt8}(r.filled for r in support if !isnothing(r.filled))
    if count<length(cases)
        for r in cases
            outcome(r)==motion && continue
            d=fixed && isodd(motion[1]) ? body.width-body.height+r.body.height-r.body.width : 0
            expected=(motion[1],motion[2]+d,motion[3]-d)
            rebind_feasible(r.frame,r.body,expected,entering) && return reject(:counterexample)
        end
    end
    (;motion,entering,restored,stencil=nothing,cases,support)
end

function rebind_predict(mem::RebindMemory,frame,command::Command;trace=nothing,equalize=local_equalizer,
        held=nothing,requested=(),clock=Dict{Int,Int}())
    writes=RebindWrite[]
    1<=command[1]<=6 || return writes
    command[1]==6 && !(0<=command[2]<size(frame,2) && 0<=command[3]<size(frame,1)) && return writes
    adjacent=frame==mem.observed
    isempty(mem.index) && return writes
    taken=(;writes=Dict{Tuple{Int,Int},UInt8}(),equalize)
    roles=adjacent ? mem.roles : rebind_roles(rebind_bodies(frame))
    adjacent && marker_predict!(taken,mem,frame,command,roles,trace,held,requested,clock)
    adjacent && route_predict!(taken,mem,frame,command,trace,held,requested,clock)
    command[1]==6 && alignment_predict!(taken,mem,frame,command,trace,held,requested,clock)
    adjacent && command[1]==6 && exchange_predict!(taken,mem,frame,command,trace,held,clock)
    command[1]==6 && widget_predict!(taken,mem,frame,command,trace,held,clock)
    adjacent && command[1]==6 && transfer_predict!(taken,mem,frame,command,trace,held,requested,clock)
    adjacent && command[1]!=6 && transit_predict!(taken,mem,frame,command,trace,held,requested,clock)
    command[1]!=6 && facing_predict!(taken,mem,frame,command,trace,held,requested,clock)
    command[1]!=6 && extension_predict!(taken,mem,frame,command,trace,held,requested,clock)
    adjacent && contact_predict!(taken,mem,frame,command,trace,held,requested,clock)
    adjacent && track_predict!(taken,mem,frame,command,trace,held,requested,clock)
    adjacent && patch_predict!(taken,mem,frame,command,trace,held,requested,clock)
    foreground=adjacent ? rebind_layer!(taken,mem,frame,command,trace,held,requested,clock) : nothing
    command[1]==6 && rebind_link!(taken,mem,frame,command,trace,adjacent,roles,held)
    adjacent && command[1]!=6 && rebind_return!(taken,mem,frame,command,trace,held)
    rebind_boundary!(taken,mem,frame,command,trace)
    command[1]==6 && rebind_select!(taken,mem,roles,frame,command,trace)
    # Preserve prior whole-form evidence before trying a carried subset.
    pending=command[1]!=6
    for (body,key) in roles
        if pending && !body.mixed
            rebind_transport!(taken,mem,roles,frame,command,trace,adjacent)
            pending=false
        end
        rows=get(mem.index,(command[1],key),nothing)
        isnothing(rows) && continue
        hypothesis=rebind_alternative(rows,body,command,frame,trace)
        isnothing(hypothesis) && continue
        (;motion,cases,support)=hypothesis
        placed=rebind_place(body,motion)
        if isnothing(placed) || !(0<=placed.x && placed.x+placed.w<=size(frame,2) &&
                0<=placed.y && placed.y+placed.h<=size(frame,1))
            isnothing(trace) || rebind_note!(trace,:motion,:outside,cases;body,motion,support)
            continue
        end
        if !isnothing(hypothesis.stencil)
            dst=Dict((body.column+x,body.row+y)=>b for (x,y,_,b) in hypothesis.stencil)
            rebind_commit!(taken,dst,trace,:stencil,frame,cases;body,motion,support)
            continue
        end
        src,dst=rebind_parts(body,placed)
        if any(p->!haskey(src,p) && frame[p[2]+1,p[1]+1] ∉ hypothesis.entering,keys(dst))
            isnothing(trace) || rebind_note!(trace,:motion,:blocked,cases;body,motion,support)
            continue
        end
        source=isnothing(trace) ? nothing : String[]
        for ((x,y),color) in src
            haskey(dst,(x,y)) && continue
            prior=adjacent ? get(mem.covered,(x,y),nothing) : nothing
            if length(hypothesis.restored)==1
                dst[(x,y)]=only(hypothesis.restored)
            elseif !isnothing(prior) && first(prior)==color
                dst[(x,y)]=prior[2]
                isnothing(trace) || push!(source,prior[3])
            end
        end
        isnothing(foreground) ||
            foreground_exterior!(taken,foreground,frame,body,hypothesis,dst,trace,held,clock)
        rebind_commit!(taken,dst,trace,:motion,frame,cases;body,motion,support,source)
    end
    adjacent && rebind_restore!(taken,mem,frame,command,trace)
    for ((x,y),v) in taken.writes
        old=frame[y+1,x+1]
        old==v || push!(writes,(0,x,y,old,v))
    end
    sort!(writes)
end
