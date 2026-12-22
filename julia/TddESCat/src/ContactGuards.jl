# Different controls can displace the same connected body. Rebind all
# parts jointly, then ask which observed destination cells suffice to
# separate motion from retention. No colour or direction is designated.
function joined_translation(boxes)
    length(boxes)>=2 || return false
    x,y=minimum(first,boxes),minimum(b->b[2],boxes)
    w=maximum(b->b[1]+b[3],boxes)-x
    h=maximum(b->b[2]+b[4],boxes)-y
    return w*h==sum(b->b[3]*b[4],boxes)
end

function rebound_contacts(roles,boxes)
    firstbox=first(boxes)
    bound=get(roles,firstbox[3:5],nothing)
    isnothing(bound) && return nothing
    shift=bound[1:2].-firstbox[1:2]
    for box in boxes
        point=get(roles,box[3:5],nothing)
        !isnothing(point) && point[1:2].-box[1:2]==shift || return nothing
    end
    return shift
end

function contact_sites(boxes)
    sites=Pixel[]
    spans=UnitRange{Int}[]
    for (x,y,w,h,c) in boxes
        first=length(sites)+1
        for u in x:x+w-1,v in y:y+h-1
            push!(sites,(u,v))
        end
        push!(spans,first:length(sites))
    end
    return (;sites,spans)
end

function contact_sample(frame,sites,delta)
    values=Int[]
    for p in sites
        x,y=p.+delta
        0<=x<size(frame,2) && 0<=y<size(frame,1) || return nothing
        push!(values,Int(frame[y+1,x+1]))
    end
    return values
end

function contact_history(rows,boxes,sites)
    instructions=Dict{NTuple{3,Int},Pixel}()
    records=NamedTuple[]
    for row in rows
        1<=first(row.command)<=5 || continue
        prior=rebound_contacts(row.left.roles,boxes)
        after=rebound_contacts(row.right.roles,boxes)
        (isnothing(prior) || isnothing(after)) && return nothing
        shift=after.-prior
        moved=shift!=(0,0)
        moved && get!(instructions,row.command,shift)!=shift && return nothing
        push!(records,(;row,prior,moved))
    end
    length(unique(values(instructions)))>1 || return nothing
    evidence=NamedTuple[]
    for (;row,prior,moved) in records
        delta=get(instructions,row.command,nothing)
        isnothing(delta) && continue # A stationary command alone has no destination.
        sample=contact_sample(row.before,sites,prior.+delta)
        isnothing(sample) && return nothing
        push!(evidence,(;row.event_id,delta,moved,sample))
    end
    return (;instructions,evidence)
end

# Coalesce identical columns on *both* past observations and the pending
# contact. Keep the aliases so a later distinction can split them again.
function contact_decision(evidence,current,spans;limit=4096,require_all=true)
    classes=Dict{Vector{Int},Vector{Int}}()
    unbound=Int[]
    for (i,span) in pairs(spans)
        covered=false
        for j in span
            column=[r.sample[j] for r in evidence]
            covered |= current[j] in column
            push!(column,current[j])
            push!(get!(Vector{Int},classes,column),j)
        end
        covered || push!(unbound,i)
    end
    aliases=sort!(collect(values(classes));by=first)
    roles=first.(aliases)
    columns=[[r.sample[k] for r in evidence] for k in roles]
    choices=[Set([r.moved]) for r in evidence]
    search=joint_refinements(columns,choices;limit)
    answers=Set{Bool}()
    readings=NamedTuple[]
    for key in search.minimal
        positions=roles[key]
        matches=findall(r->all(k->r.sample[k]==current[k],positions),evidence)
        if !isempty(matches)
            push!(answers,evidence[first(matches)].moved)
        end
        push!(readings,(;positions,matches))
    end
    # Known body coverage alone does not bind all competing projections.
    # Keep partial support as a hypothesis, including which reads to acquire.
    suggestion=length(answers)==1 ? (only(answers) ? "move" : "hold") : nothing
    if !require_all
        mode=isempty(unbound) && !isnothing(suggestion) ? suggestion : "unknown"
        return (;aliases,unbound,search,readings,mode)
    end
    unmatched=findall(r->isempty(r.matches),readings)
    reason=search.status!="complete" ? search.status :
        !isempty(unbound) ? "unbound_body" :
        !isempty(unmatched) ? "unbound_projection" :
        length(answers)>1 ? "disagreement" : isnothing(suggestion) ? "no_evidence" : "unanimous"
    mode=reason=="unanimous" ? suggestion : "unknown"
    return (;aliases,unbound,search,readings,mode,suggestion,unmatched,reason)
end

function contact_guard!(parts,rows,frame,command;require_all=true)
    1<=command[1]<=5 || return nothing
    moving=findall(p->p.kind=="translation",parts)
    length(moving)>=2 || return nothing
    group=parts[moving]
    boxes=[p.box for p in group]
    joined_translation(boxes) || return nothing
    shift=first(group).shift
    all(p->p.shift==shift,group) || return nothing
    (;sites,spans)=contact_sites(boxes)
    history=contact_history(rows,boxes,sites)
    isnothing(history) && return nothing
    get(history.instructions,command,nothing)==shift || return nothing
    current=contact_sample(frame,sites,shift)
    isnothing(current) && return nothing
    evidence=history.evidence
    decision=contact_decision(evidence,current,spans;require_all)
    # A negative can cancel an extrapolation. A vote to move cannot
    # synthesize a missing underlay or overrule an exact contradiction.
    mode=decision.mode
    if mode=="move" && !all(p->p.mode=="move",group)
        mode="unknown"
    elseif mode=="hold" && any(r->r.moved && r.sample==current,evidence)
        mode="unknown"
    end
    if mode!="move"
        for i in moving
            parts[i]=merge(parts[i],(;mode,underlay=nothing,writes=ResponseWrite[]))
        end
    end
    sources=[(;r.event_id,r.delta,r.moved) for r in evidence]
    return (;moving,sources,baseline=[p.mode for p in group],decision,mode)
end
