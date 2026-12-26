# Carry a trajectory only when its complete active support and all visible
# copies can be recovered from the projected frame. Never add an unobserved
# displacement, period, collision outcome or background sample.
function track_matches(track,pose,frame)
    actual=Effects.track_positions(track.basis,frame)
    !isnothing(actual) && actual.active==pose.active && actual.copies==pose.copies
end

function projected_track!(c,memory,prior,command,image)
    path=c.path
    isnothing(path) && return
    track,rule,current=path.track,path.rule,path.pose
    function stop(reason)
        c.path=nothing
        note!(c,:track,reason)
    end
    track_matches(track,current,prior) || return stop(:unbound)
    pose=Effects.track_positions(track.basis,image)
    isnothing(pose) && return stop(:unreadable)
    if command==rule.return_command
        pose.active==rule.home && isempty(pose.copies) || return stop(:failed_return)
        if !isempty(rule.current)
            # A longest candidate one beyond the visible population can
            # stand for any longer period. Do not guess a wrap there.
            maximum(rule.periods)<=length(rule.paths) || return stop(:unbounded)
            push!(rule.paths,copy(rule.current))
            empty!(rule.current)
            path.grown=true
        end
    elseif current.active!=pose.active
        delta=pose.active.-current.active
        get(rule.motions,command,nothing)==delta || return stop(:motion)
        push!(rule.current,pose.active)
        path.grown=true
    end
    alternatives=[Effects.track_copies(rule.paths,length(rule.current),p,pose.active) for p in rule.periods]
    period_by_cap!(c,:period_bound,rule.periods,alternatives) || return stop(:ambiguous)
    drawn=Effects.track_paint(track,pose.active,first(alternatives))
    h=size(image,1)
    seen=Paint((div(i-1,h),rem(i-1,h))=>image[i] for i in pose.members)
    bound_by_cap!(c,:track_site,drawn,seen) || return stop(:copies)
    pose.copies==first(alternatives) || return stop(:nonunique)
    path.pose=pose
    path.grown || return
    rows=@view memory.records[end-length(track.history)+1:end]
    note!(c,:track,:bound;data=members(drawn),rows)
end

function track_projection(c,path,frame,command)
    track,rule,current=path.track,path.rule,path.pose
    step=get(rule.motions,command,nothing)
    if isnothing(step)
        for r in track.history
            r.row.command==command && r.before.active==current.active && isempty(r.outside) || continue
            r.before.copies==r.after.copies || continue
            all(t->t.row.command==rule.return_command ||
                all(i->r.row.before[i]==frame[i],t.outside),track.history) || continue
            eligible=NTuple{3,Int}[]
            for s in track.history
                s.row.command==command || continue
                input=s.before.active==current.active
                response=s.before.active==s.after.active && s.before.copies==s.after.copies
                push!(eligible,(parse(Int,s.row.event),1+Int(!input),1+Int(!response)))
            end
            determined_by_cap!(c,:track_hold,eligible,1) || return nothing
            return (current.active,current.copies)
        end
        return nothing
    end
    target=current.active.+step
    basis=track.basis
    pattern=Effects.track_read(basis,frame,target)
    evidence=NTuple{4,Int}[]
    exact=any_match=false
    for r in track.history
        action=r.row.command
        haskey(rule.motions,action) || continue
        destination=r.before.active.+rule.motions[action]
        same_surface=Effects.track_read(basis,r.row.before,destination)==pattern
        same_origin=action==command && r.before.active==current.active
        any_match |= same_surface
        exact |= same_surface && same_origin
        response=1+Int(r.after.active!=r.before.active)
        push!(evidence,(parse(Int,r.row.event),Int(same_surface),Int(same_origin),response))
    end
    occluded=!any_match && target in current.copies && rule.overlap
    eligible(surface,origin)=occluded ? origin==1 : surface==1 && (!exact || origin==1)
    rows=NTuple{3,Int}[(id,1+Int(!eligible(s,o)),v) for (id,s,o,v) in evidence]
    first_case=findfirst(r->r[2]==1,rows)
    isnothing(first_case) && return nothing
    value=occluded ? 2 : rows[first_case][3]
    question=occluded ? :track_occluded : exact ? :track_exact : :track_surface
    determined_by_cap!(c,question,rows,value) || return nothing
    value==1 && return (current.active,current.copies)
    phase=length(rule.current)+1
    next=[Effects.track_copies(rule.paths,phase,p,target) for p in rule.periods]
    period_by_cap!(c,:period_next,rule.periods,next) || return nothing
    target,first(next)
end

function Effects.track_predict!(taken,memory,frame,command,trace::ConditionTrace,held,requested,clock)
    c=trace.cursor
    path=c.path
    if isnothing(path) || !path.grown
        return Effects.track_predict!(taken,memory,frame,command,trace.events,held,requested,clock)
    end
    track,rule,current=path.track,path.rule,path.pose
    rows=@view memory.records[end-length(track.history)+1:end]
    reject(status)=note!(c,:track,status;rows)
    h=size(frame,1)
    if command==rule.return_command
        returns=filter(r->r.row.command==command,track.history)
        moved=!isempty(rule.current)
        receipts=[(parse(Int,r.row.event),1+Int((r.before.active!=rule.home)!=moved),
            1+Int(r.after.active!=rule.home || !isempty(r.after.copies))) for r in returns]
        determined_by_cap!(c,:track_return,receipts,1) || return reject(:no_return)
        if moved
            any(r->r.before.active!=rule.home,returns) || return reject(:no_return)
            reference=first(track.history)
            sites=union(reference.before.members,current.members)
            for r in track.history
                r.row.command!=command && union!(sites,r.outside)
            end
            restored=Paint()
            for i in sites
                value=reference.row.before[i]
                all(r->r.row.after[i]==value,returns) || continue
                value!=frame[i] && (restored[(div(i-1,h),rem(i-1,h))]=value)
            end
            return condition_commit!(taken,restored,trace,:track,frame,rows,held)
        end
        memory.convergence.active[command[1]] && return reject(:busy)
        any(r->r.row.command==command && r.before.active==r.after.active &&
            isempty(r.outside) && r.before.copies==r.after.copies,track.history) ||
            return reject(:unmeasured)
        result=(current.active,current.copies)
    else
        result=track_projection(c,path,frame,command)
        isnothing(result) && return reject(:unmeasured)
    end
    dst=Effects.track_paint(track,result...)
    all(p->Effects.contact_in(frame,p),keys(dst)) || return reject(:boundary)
    sites=copy(current.members)
    for r in track.history
        r.row.command==rule.return_command || union!(sites,r.outside)
    end
    for p in keys(dst)
        delete!(sites,p[1]*h+p[2]+1)
    end
    revealed=Effects.track_surface(track,sites,result...,rule)
    for (i,v) in revealed
        dst[(div(i-1,h),rem(i-1,h))]=v
    end
    any(i->i in current.members && !haskey(revealed,i),sites) && return reject(:occluded)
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
    for (x,y,a,_) in requested
        checkbounds(Bool,frame,y+1,x+1) && frame[y+1,x+1]==a || continue
        i=x*h+y+1
        (haskey(dst,(x,y)) || haskey(clock,i) || i in current.members) && continue
        ((!horizontal && x in xs) || (!vertical && y in ys)) && continue
        if result!=(current.active,current.copies)
            any(r->r.row.command!=rule.return_command && i in r.outside,track.history) && continue
        end
        any(r->r.before[i]==r.after[i]==a,rows) && (dst[(x,y)]=a)
    end
    condition_commit!(taken,dst,trace,:track,frame,rows,held)
end
