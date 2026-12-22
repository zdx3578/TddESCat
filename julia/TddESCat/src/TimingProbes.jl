# A delayed response and an immediate response are distinguishable when
# the same public situation occurred under both a different command and a
# different trigger. Present only the missing corner. A validated eroding
# strip may account for a changed input; no other pixel may change.
const TIMING_PROBE_VERSION=1

function clock_equivalent(before,frame,old,current,k,ink)
    axis=k<=2 ? 3 : 4
    n=old[axis]-current[axis]
    n>=0 && response_face(old,k)==response_face(current,k) && size(before)==size(frame) || return false
    iszero(n) && return before==frame
    x,y,w,h=strip_box(old,k,n)
    response_rect_value(frame,x,y,w,h)==ink || return false
    for i in axes(frame,2),j in axes(frame,1)
        before[j,i]==frame[j,i] && continue
        x<i<=x+w && y<j<=y+h && before[j,i]==old[5] || return false
    end
    return true
end

function temporal_pairs(rows,frame,clock)
    previous=last(rows).command
    result=NamedTuple[]
    last_pattern=last(rows).pattern
    isnothing(last_pattern) && return result
    context=last_pattern.public_after
    isnothing(context) && return result
    face=response_face(clock.box,clock.edge)
    first=length(rows)-length(clock.loss)+1
    for i in max(2,first):length(rows)
        r=rows[i]
        id=r.command[1]
        1<=id<=5 && 1<=rows[i-1].command[1]<=5 || continue
        !isnothing(r.pattern) && r.pattern.public_before==context || continue
        prior=get(r.left.faces,face,nothing)
        isnothing(prior) && continue
        clock_equivalent(r.before,frame,prior,clock.box,clock.edge,clock.color) || continue
        # A different phase count or tick is an unresolved observation.
        # Do not discard it and then treat the remaining cases as unanimous.
        t=get(r.ticks,face,nothing)
        residual=if length(r.pattern.windows)==1 && t==(clock.size,clock.color)
            x,y,w,h=strip_box(prior,clock.edge,clock.size)
            extra=sort!([e for e in r.edits if !(x<=e[1]<x+w && y<=e[2]<y+h)])
            # Residual writes must still apply to the current pixels.
            # A collision with the newly predicted strip stays unresolved.
            a,b,c,d=strip_box(clock.box,clock.edge,clock.size)
            all(e->frame[e[2]+1,e[1]+1]==e[3] && !(a<=e[1]<a+c && b<=e[2]<b+d),extra) ? extra : nothing
        end
        push!(result,(;id,trigger=rows[i-1].command,antecedent=rows[i-1].event_id,
            event=r.event_id,residual,delayed=rows[i-1].command==previous))
    end
    return result
end

function stable_timing_readings(examples)
    isempty(examples) && return nothing
    writes=first(examples).residual
    !isnothing(writes) && all(r->r.residual==writes,examples) || return nothing
    sources=[(;r.antecedent,r.event,r.trigger,r.id) for r in examples]
    return (;sources,writes=timing_words(writes))
end

function timing_probes(rows,frame,screen,ids)
    probes=Dict{Int,NamedTuple}()
    length(rows)>=3 && !isempty(ids) && 1<=last(rows).command[1]<=5 || return probes
    clocks=forecast_clocks(rows,frame,screen)
    length(clocks)==1 || return probes
    clock=only(clocks)
    clock.size>0 || return probes
    pairs=temporal_pairs(rows,frame,clock)
    lag=stable_timing_readings(filter(r->r.delayed,pairs))
    isnothing(lag) && return probes
    first=length(rows)-length(clock.loss)+1
    parent=rows[max(1,first-1)].pattern
    (isnothing(parent) || isnothing(parent.before)) && return probes
    # Include the public predecessor of the earliest trigger as well as
    # the clock derivation, the exclusions and the current situation.
    reads=[parent.before;[rows[k].event_id for k in max(1,first-1):length(rows)]]
    for id in ids
        1<=id<=5 && !any(r->r.id==id && r.delayed,pairs) || continue
        direct=stable_timing_readings(filter(r->r.id==id,pairs))
        (isnothing(direct) || direct.writes==lag.writes) && continue
        probes[id]=(;before=last(rows).event_id,previous=last(rows).command,id,reads,
            clock=(;clock.start,clock.box,clock.edge,clock.color,clock.size,writes=timing_words(clock.writes)),
            direct,lag)
    end
    return probes
end

function timing_experiment(offers,choice,served)
    matched=NamedTuple[]
    for p in offers
        test=get(get(p,:operator_probe,(;)),:timing,nothing)
        isnothing(test) && continue
        p.reason=="sample_action_alternative" && p.source==:intervention && !p.control &&
            p.action==Dict("id"=>test.id) || error("Timing probe acquired a different command or control")
        p.question in served || continue
        p.action==choice.action || error("Unissued timing command received a service")
        push!(matched,(;question=p.question,primary=choice.question==p.question,test))
    end
    return isempty(matched) ? nothing : only(matched)
end

function settle_timing_experiment(ticket,event,pattern,before,after,groups;initial=missing)
    test=ticket.test
    event["before_ref"]==test.before==pattern.before && event["event_id"]==pattern.event &&
        event["action"]==Dict("id"=>test.id) && action_key(before.action)==test.previous ||
        error("Timing contrast moved to a new trigger")
    independence=assess_source_independence(groups,pattern.event,test.reads)
    base=(;event=pattern.event,ticket.question,ticket.primary,control=false,origin=string(independence.status))
    if !ismissing(initial)
        intervention=timing_interventions(groups,pattern.event,test.reads,initial)
        base=merge(base,(;intervention,conditional_excluded=String[]))
    end
    pattern.boundary==:continuous && length(pattern.windows)==1 && only(pattern.windows).alignment==:aligned ||
        return (;base...,status="unread",matches=String[],excluded=String[],comparison=nothing)
    clock=timing_set(test.clock.writes)
    actual=Set(response_edits(last(before.frames),last(after.frames)))
    direct=union(clock,timing_set(test.direct.writes))
    delayed=union(clock,timing_set(test.lag.writes))
    comparison=compare_timing((clock,direct,delayed),actual)
    models=("cadence","direct","lag")
    sets=(clock,direct,delayed)
    matches=[models[i] for i in eachindex(sets) if sets[i]==actual]
    # A failed or missing clock invalidates the normalization. Report
    # the observed difference without eliminating a temporal candidate.
    tested=issubset(clock,actual) && independence.status==:separate
    excluded=tested ? setdiff(collect(models),matches) : String[]
    if !ismissing(initial) && base.intervention=="separate" && issubset(clock,actual)
        append!(base.conditional_excluded,setdiff(collect(models),matches))
    end
    return (;base...,status="measured",matches,excluded,comparison)
end
