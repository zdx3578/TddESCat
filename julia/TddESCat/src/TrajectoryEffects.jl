# Identify independent copies of a previously moved support by their
# observed tracks. Rejected motions are examples of a stationary effect.
struct TrackSupport
    mask::Vector{RebindPoint}
    rim::Vector{RebindPoint}
    primary::UInt8
    secondary::UInt8
    ground::UInt8
end

struct TrackPose
    active::RebindPoint
    copies::Set{RebindPoint}
    members::BitSet
end

struct TrackObservation
    row::RebindEvent
    before::TrackPose
    after::TrackPose
    outside::Vector{Int}
    isolated::Vector{Int}
end

struct RebindTrack
    basis::TrackSupport
    history::Vector{TrackObservation}
end

function track_basis(mem)
    groups=Dict{NTuple{3,Int},Vector{RebindBody}}()
    for (body,_) in mem.roles
        (body.mixed || length(body.form)==1) && continue
        signature=(body.width,body.height,length(body.form))
        push!(get!(Vector{RebindBody},groups,signature),body)
    end
    for (body,key) in mem.roles
        body.mixed && continue
        length(body.form)>1 && key[3]==1 || continue
        for other in groups[(body.width,body.height,length(body.form))]
            other.primary==body.primary && continue
            all(i->body.form[i][1:2]==other.form[i][1:2],eachindex(body.form)) || continue
            copied=(other.column,other.row)
            for family in eachindex(mem.convergence.active)
                rows=get(mem.index,(family,key),nothing)
                isnothing(rows) && continue
                for r in rows
                    r.body.form==body.form && !isnothing(r.outcome) && r.outcome[1]==0 || continue
                    from=(r.body.column,r.body.row)
                    to=from.+div.(r.outcome[2:3],2)
                    copied==from || copied==to || continue
                    !isnothing(r.filled) && r.entered==UInt8[r.filled] || continue
                    r.filled!=other.primary || continue
                    mask=RebindPoint[p[1:2] for p in body.form]
                    rim=Set{RebindPoint}()
                    for p in mask, delta in ((0,1),(0,-1),(1,0),(-1,0))
                        push!(rim,p.+delta)
                    end
                    setdiff!(rim,mask)
                    return TrackSupport(mask,sort!(collect(rim)),body.primary,other.primary,r.filled)
                end
            end
        end
    end
    nothing
end

function track_positions(basis,frame)
    h=size(frame,1)
    active=nothing
    copies=Set{RebindPoint}()
    members=BitSet()
    for i in eachindex(frame)
        hue=frame[i]
        hue==basis.primary || hue==basis.secondary || continue
        x,y=(div(i-1,h),rem(i-1,h)).-first(basis.mask)
        all(basis.mask) do p
            a,b=x+p[1]+1,y+p[2]+1
            checkbounds(Bool,frame,b,a) && frame[b,a]==hue
        end || continue
        any(basis.rim) do p
            a,b=x+p[1]+1,y+p[2]+1
            checkbounds(Bool,frame,b,a) && frame[b,a]==hue
        end && continue
        if hue==basis.primary
            isnothing(active) || return nothing
            active=(x,y)
        else
            push!(copies,(x,y))
        end
        for (dx,dy) in basis.mask
            push!(members,(x+dx)*h+y+dy+1)
        end
    end
    isnothing(active) ? nothing : TrackPose(active,copies,members)
end

function track_observe!(track,row)
    fresh=isempty(track.history) || !row.continuous
    pre=fresh ? track_positions(track.basis,row.before) : last(track.history).after
    if fresh && !isempty(track.history)
        origin=first(track.history)
        !isnothing(pre) && pre.active==origin.before.active && isempty(pre.copies) &&
            origin.row.before==row.before || return false
    end
    post=track_positions(track.basis,row.after)
    (isnothing(pre) || isnothing(post)) && return false
    outside=Int[]
    isolated=Int[]
    h,w=size(row.before)
    changed(p)=row.before[p]!=row.after[p]
    for i in eachindex(row.before)
        changed(i) || continue
        (i in pre.members || i in post.members) && continue
        x,y=div(i-1,h),rem(i-1,h)
        if (x>0 && changed(i-h)) || (x+1<w && changed(i+h)) ||
                (y>0 && changed(i-1)) || (y+1<h && changed(i+1))
            push!(outside,i)
        else
            push!(isolated,i)
        end
    end
    push!(track.history,TrackObservation(row,pre,post,outside,isolated))
    true
end

function track_remember!(mem,record)
    if !isnothing(mem.track)
        track_observe!(mem.track,record) && return
        mem.track=nothing
    end
    basis=track_basis(mem)
    isnothing(basis) && return
    i=length(mem.records)
    while i>1 && mem.records[i].continuous
        i-=1
    end
    track=RebindTrack(basis,TrackObservation[])
    for row in @view mem.records[i:end]
        track_observe!(track,row) || return
    end
    mem.track=track
end

function track_copies(paths,phase,period,active)
    copies=Set{RebindPoint}()
    phase==0 && return copies
    n=length(paths)
    for i in n-rem(n,period)+1:n
        path=paths[i]
        point=path[min(phase,length(path))]
        point==active || push!(copies,point)
    end
    copies
end

function track_protocol(track,return_command)
    history=track.history
    home=first(history).before.active
    paths=Vector{RebindPoint}[]
    current=RebindPoint[]
    motions=Dict{Command,RebindPoint}()
    periods=BitSet(1:1)
    most=0
    occluded=BitSet()
    # A residual signal can distinguish two otherwise indistinguishable
    # numbers of occupied paths. Use only locations changed exclusively
    # on return, never the moving supports or isolated tick events.
    controls=BitSet()
    for r in history
        r.row.command==return_command && union!(controls,r.outside)
    end
    for r in history
        r.row.command!=return_command && setdiff!(controls,r.outside)
        setdiff!(controls,r.before.members)
        setdiff!(controls,r.after.members)
        setdiff!(controls,r.isolated)
    end
    indicators=Vector{UInt8}[UInt8[first(history).row.before[i] for i in controls]]
    for (ordinal,r) in pairs(history)
        if ordinal>1 && !r.row.continuous
            # The same publicly observed starting screen permits reuse of
            # constraints. Never carry an unfinished trajectory across it.
            empty!(current)
            empty!(paths)
            resize!(indicators,1)
        end
        action=r.row.command
        if action==return_command
            r.after.active==home && isempty(r.after.copies) || return nothing
            if !isempty(current)
                # All as-yet-unreached periods have identical histories.
                # Split off the next one only when a new path is complete.
                if length(paths)==most
                    most+=1
                    most in periods && push!(periods,most+1)
                    most in occluded && push!(occluded,most+1)
                end
                push!(paths,current)
                push!(indicators,UInt8[r.row.after[i] for i in controls])
                filter!(p->last(indicators)==indicators[rem(length(paths),p)+1],periods)
                current=RebindPoint[]
            end
        elseif r.before.active!=r.after.active
            step=r.after.active.-r.before.active
            get(motions,action,step)==step || return nothing
            motions[action]=step
            push!(current,r.after.active)
        end
        filter!(p->track_copies(paths,length(current),p,r.after.active)==r.after.copies,periods)
        isempty(periods) && return nothing
        if !isempty(current)
            for p in periods, i in length(paths)-rem(length(paths),p)+1:length(paths)
                path=paths[i]
                path[min(length(current),length(path))]==r.after.active && push!(occluded,p)
            end
        end
    end
    iszero(most) && return nothing
    (;home,paths,current,periods,motions,return_command,overlap=issubset(periods,occluded))
end

function track_protocol(track)
    home=first(track.history).before.active
    controls=Set(r.row.command for r in track.history if r.after.active==home &&
        isempty(r.after.copies) && !isempty(r.outside))
    best=nothing
    for control in controls
        candidate=track_protocol(track,control)
        isnothing(candidate) && continue
        isnothing(best) || return nothing
        best=candidate
    end
    best
end

function track_read(basis,frame,origin)
    values=Int[]
    for p in basis.mask
        x,y=p.+origin
        push!(values,checkbounds(Bool,frame,y+1,x+1) ? Int(frame[y+1,x+1]) : -1)
    end
    values
end

function track_next(track,control,frame,command)
    current=last(track.history).after
    step=get(control.motions,command,nothing)
    if isnothing(step)
        for r in track.history
            r.row.command==command && r.before.active==current.active && isempty(r.outside) || continue
            r.before.copies==r.after.copies || continue
            all(t->t.row.command==control.return_command ||
                all(i->r.row.before[i]==frame[i],t.outside),track.history) || continue
            return (current.active,current.copies)
        end
        return nothing
    end
    target=current.active.+step
    signature=track_read(track.basis,frame,target)
    possible=Set{Bool}()
    exact=Set{Bool}()
    for r in track.history
        action=r.row.command
        haskey(control.motions,action) || continue
        destination=r.before.active.+control.motions[action]
        track_read(track.basis,r.row.before,destination)==signature || continue
        moved=r.after.active!=r.before.active
        push!(possible,moved)
        action==command && r.before.active==current.active && push!(exact,moved)
    end
    matched=isempty(exact) ? possible : exact
    if isempty(matched) && target in current.copies && control.overlap
        # The point has to be a demonstrated destination. Seeing two
        # co-located tracks is evidence for visibility under coincidence.
        any(r->r.before.active==current.active && r.after.active==target &&
            r.row.command==command,track.history) && push!(matched,true)
    end
    length(matched)==1 || return nothing
    only(matched) || return (current.active,current.copies)
    phase=length(control.current)+1
    next=[track_copies(control.paths,phase,p,target) for p in control.periods]
    all(==(first(next)),next) || return nothing
    (target,first(next))
end

function track_paint(track,active,copies)
    basis=track.basis
    dst=Dict{RebindPoint,UInt8}()
    for point in copies
        for p in basis.mask
            dst[point.+p]=basis.secondary
        end
    end
    for p in basis.mask
        dst[active.+p]=basis.primary
    end
    dst
end

track_present(pose,point)=pose.active==point || point in pose.copies

# A cell can be hidden by a moving support. Compare visible readings
# grouped by another occupied position, so an independently actuated
# part can be redrawn even when that support is currently on top of it.
function track_surface(track,sites,active,copies,control)
    before=last(track.history).after
    pivots=union(before.copies,copies)
    push!(pivots,before.active,active)
    for r in track.history
        (r.row.command==control.return_command || isempty(r.outside)) && continue
        union!(pivots,r.before.copies,r.after.copies)
        push!(pivots,r.before.active,r.after.active)
    end
    values=Dict{Int,UInt8}()
    initial=first(track.history)
    for i in sites
        candidates=Set{UInt8}()
        uniform=i in initial.before.members ? nothing : initial.row.before[i]
        for r in track.history
            i in r.after.members && continue
            sample=r.row.after[i]
            if isnothing(uniform)
                uniform=sample
            elseif uniform!=sample
                uniform=nothing
                break
            end
        end
        if !isnothing(uniform)
            values[i]=uniform
            continue
        end
        for p in pivots
            present=active==p || p in copies
            high=low=-1
            if !(i in initial.before.members)
                if track_present(initial.before,p)
                    high=Int(initial.row.before[i])
                else
                    low=Int(initial.row.before[i])
                end
            end
            consistent=true
            for r in track.history
                i in r.after.members && continue
                sample=Int(r.row.after[i])
                if track_present(r.after,p)
                    if high>=0 && high!=sample
                        consistent=false
                        break
                    end
                    high=sample
                else
                    if low>=0 && low!=sample
                        consistent=false
                        break
                    end
                    low=sample
                end
            end
            consistent && high>=0 && low>=0 && push!(candidates,UInt8(present ? high : low))
        end
        length(candidates)==1 && (values[i]=only(candidates))
    end
    values
end


function track_predict!(taken,mem,frame,command,trace,held,requested,clock)
    track=mem.track
    isnothing(track) && return
    control=track_protocol(track)
    isnothing(control) && return
    current=last(track.history).after
    if command==control.return_command
        if !isempty(control.current)
            # Restore only the demonstrated spatial part of this return.
            # Keep command-exclusive changes for the convergence reader.
            returns=filter(r->r.row.command==command,track.history)
            any(r->r.before.active!=control.home,returns) || return
            reference=first(track.history)
            sites=union(reference.before.members,current.members)
            for r in track.history
                r.row.command!=command && union!(sites,r.outside)
            end
            h=size(frame,1)
            restored=Dict{RebindPoint,UInt8}()
            for i in sites
                value=reference.row.before[i]
                all(r->r.row.after[i]==value,returns) || continue
                value!=frame[i] && (restored[(div(i-1,h),rem(i-1,h))]=value)
            end
            rows=@view mem.records[end-length(track.history)+1:end]
            isempty(restored) || rebind_commit!(taken,restored,trace,:track,frame,rows;held)
            return
        end
        !mem.convergence.active[command[1]] || return
        any(r->r.row.command==command && r.before.active==r.after.active &&
            isempty(r.outside) && r.before.copies==r.after.copies,track.history) || return
        result=(current.active,current.copies)
    else
        result=track_next(track,control,frame,command)
        isnothing(result) && return
    end
    dst=track_paint(track,result...)
    h=size(frame,1)
    rows=@view mem.records[end-length(track.history)+1:end]
    sites=copy(current.members)
    for r in track.history
        r.row.command==control.return_command || union!(sites,r.outside)
    end
    for p in keys(dst)
        delete!(sites,p[1]*h+p[2]+1)
    end
    for (i,v) in track_surface(track,sites,result...,control)
        p=(div(i-1,h),rem(i-1,h))
        dst[p]=v
    end
    filter!(dst) do pair
        p,v=pair
        i=p[1]*h+p[2]+1
        frame[i]!=v && return true
        any(r->r.before[i]==r.after[i]==v,rows) && return true
        if i in current.members
            if v==track.basis.primary
                return any(r->r.before.active==r.after.active,track.history)
            elseif v==track.basis.secondary
                return any(r->!isdisjoint(r.before.copies,r.after.copies),track.history)
            end
        end
        false
    end
    isolated=Int[i for r in track.history for i in r.isolated]
    xs=Set(div(i-1,h) for i in isolated)
    ys=Set(rem(i-1,h) for i in isolated)
    horizontal=length(xs)>1 && length(ys)==1
    vertical=length(xs)==1 && length(ys)>1
    for (x,y,a,b) in requested
        checkbounds(Bool,frame,y+1,x+1) && frame[y+1,x+1]==a || continue
        i=x*h+y+1
        (haskey(dst,(x,y)) || haskey(clock,i) || i in current.members) && continue
        ((!horizontal && x in xs) || (!vertical && y in ys)) && continue
        if result!=(current.active,current.copies)
            any(r->r.row.command!=control.return_command && i in r.outside,track.history) && continue
        end
        any(r->r.before[i]==r.after[i]==a,rows) && (dst[(x,y)]=a)
    end
    isempty(dst) || rebind_commit!(taken,dst,trace,:track,frame,rows;held)
end
