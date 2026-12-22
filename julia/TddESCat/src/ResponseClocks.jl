# Discover a clock by holding one face and its transverse extent fixed.
# Its tick is the count of successive rows or columns actually repainted.
# Zero is an observation. A gap, change of face or unrelated colour ends
# the suffix. Clocks predict a visible effect, never a resource or a goal.
function response_face(b,k)
    x,y,w,h,c=b
    return k==1 ? (1,x+w,y,h,c) : k==2 ? (2,x,y,h,c) :
        k==3 ? (3,y+h,x,w,c) : (4,y,x,w,c)
end

function response_faces(boxes)
    faces=Dict{NTuple{5,Int},ResponseBox}()
    for box in boxes,k in 1:4
        faces[response_face(box,k)]=box
    end
    return faces
end

function response_ticks(s,prior,current)
    changes=Dict{NTuple{5,Int},Tuple{Int,Int}}()
    for (face,b) in prior.faces
        a=get(current.faces,face,nothing)
        isnothing(a) && continue
        k=first(face)
        axis=k<=2 ? 3 : 4
        n=b[axis]-a[axis]
        n>0 || continue
        value=response_rect_value(s.after,strip_box(b,k,n)...)
        isnothing(value) || value==b[5] || (changes[face]=(n,value))
    end
    return changes
end

function response_timeline(trials,ids,index)
    return map(ids) do i
        t=trials[i]
        s=t.sample
        left=response_index!(index,s.before)
        right=response_index!(index,s.after)
        edits=get!(left.transitions,s.after) do
            pixels=response_edits(s.before,s.after)
            (;ticks=response_ticks(s,left,right),changes=length(pixels),edits=pixels,inferred=Dict{Symbol,Any}())
        end
        pattern=isnothing(t.effects) ? nothing : t.effects.pattern
        (;s.event_id,s.before,s.after,command=action_key(t.action),pattern,left,right,edits...)
    end
end

# Find the shortest exact period using the longest proper prefix which
# also occurs at the end. A single traversal is insufficient evidence.
function tick_period(loss;complete=true)
    n=length(loss)
    pi=zeros(Int,n)
    for i in 2:n
        k=pi[i-1]
        while k>0 && loss[k+1]!=loss[i]
            k=pi[k]
        end
        pi[i]=k+(loss[k+1]==loss[i])
    end
    p=n-pi[end]
    return (complete ? 2p<=n : p<n) ? p : nothing
end

# Alternative to periodic differences: an accumulated rational rate
# rounded at the observation boundary. The intersection is half-open.
# The smallest denominator supplies a *hypothesis*, not a uniqueness
# proof. A nonempty interval contains its left endpoint (denominator <=2n).
function tick_rate(loss)
    lo,hi=0//1,(first(loss)*2+1)//2
    total=0
    for (i,n) in enumerate(loss)
        total+=n
        lo=max(lo,(total*2-1)//(2i))
        hi=min(hi,(total*2+1)//(2i))
        lo>=hi && return nothing
    end
    for d in 1:denominator(lo)
        r=ceil(Int,lo*d)
        r//d<hi || continue
        next=fld(2r*(length(loss)+1)+d,2d)-total
        return (;next,rate=(r,d))
    end
    error("Feasible tick interval lost its left endpoint")
end

function predicted_tick(loss)
    count(>(0),loss)>=2 || return nothing
    p=tick_period(loss)
    !isnothing(p) && return (;next=loss[end+1-p],period=p,rate=nothing)
    result=tick_rate(loss)
    return isnothing(result) ? nothing : (;result.next,period=nothing,result.rate)
end

function forecast_clocks(rows,frame,screen;rank_duration=true)
    clocks=NamedTuple[]
    seen=Set{NTuple{5,Int}}()
    for row in Iterators.reverse(rows),face in sort!(collect(keys(row.ticks)))
        face in seen && continue
        push!(seen,face)
        b=get(screen.faces,face,nothing)
        isnothing(b) && continue
        k=first(face)
        color=last(row.ticks[face])
        loss=Int[]
        current=b
        axis=k<=2 ? 3 : 4
        for old in Iterators.reverse(rows)
            left=get(old.left.faces,face,nothing)
            (isnothing(left) || get(old.right.faces,face,nothing)!=current) && break
            n=left[axis]-current[axis]
            n>=0 && (n==0 || get(old.ticks,face,nothing)==(n,color)) || break
            push!(loss,n)
            current=left
        end
        full=length(loss)==length(rows) && current[axis]==size(frame,k<=2 ? 2 : 1)
        (;signal,stroke)=stroke_prediction(reverse!(loss),full ? current[axis] : nothing;rank_duration)
        isnothing(signal) && continue
        signal.next<=b[axis] || continue
        writes=ResponseWrite[]
        if signal.next>0
            response_box_writes!(writes,frame,strip_box(b,k,signal.next),color)
        end
        start=length(rows)-length(loss)+1
        push!(clocks,(;kind="clock",box=b,edge=k,size=signal.next,color,loss,
            signal.period,signal.rate,stroke,start=rows[start].event_id,
            mode=signal.next==0 ? "hold" : "advance",writes))
    end
    return clocks
end

function clock_only(row,clocks)
    covered=Set{ResponseWrite}()
    for p in clocks
        face=response_face(p.box,p.edge)
        prior=get(row.left.faces,face,nothing)
        current=get(row.right.faces,face,nothing)
        (isnothing(prior) || isnothing(current)) && return false
        n,c=get(row.ticks,face,(0,p.color))
        axis=p.edge<=2 ? 3 : 4
        c==p.color && prior[axis]-current[axis]==n || return false
        n==0 && continue
        x,y,w,h=strip_box(prior,p.edge,n)
        for u in x:x+w-1, v in y:y+h-1
            push!(covered,(u,v,prior[5],c))
        end
    end
    # Overlapping strips can describe one physical write. Counting their
    # areas would also hide an unrelated edit of exactly the overlap area.
    return row.changes==length(covered) && all(in(covered),row.edits)
end

# Bind a transient response to the *entire* unchanged input, including
# its position, never just to the net edit count. Store a reference and
# ordered digests; duplicate pulse frames do not need new copies.
function response_phases(pattern)
    return [(;changes=length(w.edits)÷4,sha256=content_hash(w.edits)) for w in pattern.windows]
end

function phase_prediction(rows,frame,command)
    rows=[r for r in rows if r.command[1]==command[1] && r.before==frame]
    isempty(rows) && return nothing
    exact=filter(r->r.command==command,rows)
    if !isempty(exact)
        rows=exact
    elseif command[1]!=6 || !any(r->r.command!=first(rows).command,rows)
        return nothing
    end
    any(r->isnothing(r.pattern) || r.after!=frame,rows) && return nothing
    windows=last(rows).pattern.windows
    length(windows)>1 && any(w->!isempty(w.edits),windows) || return nothing
    all(rows) do r
        other=r.pattern.windows
        length(other)==length(windows) && all(a.edits==b.edits for (a,b) in zip(windows,other))
    end || return nothing
    if isempty(exact)
        # A contact outside the indicated region cannot qualify a new
        # contact inside it, or vice versa. Pay for the distinction first.
        box=pulse_bounds(last(rows).pattern)
        inside=inside_pulse(box,command[2],command[3])
        all(r->inside_pulse(box,r.command[2],r.command[3])==inside,rows) || return nothing
    end
    return (;kind="return",sources=[r.event_id for r in rows],scope=isempty(exact) ? "distinct_contacts" : "exact",
        phases=response_phases(last(rows).pattern))
end

function transfer_response!(parts,rows,frame,command,index;rank_duration=true,legacy_scope=true)
    isempty(rows) && return (;scope=String[],phase=nothing)
    clocks=forecast_clocks(rows,frame,response_index!(index,frame);rank_duration)
    resolved=Set(response_face(p.box,p.edge) for p in clocks)
    filter!(p->p.kind!="strip" || response_face(p.box,p.edge) ∉ resolved,parts)
    phase=phase_prediction(rows,frame,command)
    scope=String[]
    if isempty(parts) && !isnothing(phase)
        push!(parts,(kind="same_image",mode="hold",writes=ResponseWrite[]))
        append!(scope,phase.sources)
    end
    if legacy_scope && isempty(parts) && !isempty(clocks) && command[1]==6
        clicks=filter(r->r.command[1]==6,rows)
        if length(unique(r.command for r in clicks))>=2 && all(r->clock_only(r,clocks),clicks)
            append!(scope,(r.event_id for r in clicks))
        end
    end
    append!(parts,clocks)
    return (;scope,phase)
end
