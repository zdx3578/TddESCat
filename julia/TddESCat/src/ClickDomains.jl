# A strip can be predictable even when the rest of the image is not.
# Infer the domain of *only* the strip from earlier paid contacts. A
# temporary change and its reversal also count against a quiet contact.
function contact_readings(frame,command)
    x,y=command[2]+1,command[3]+1
    checkbounds(Bool,frame,y,x) || return nothing
    ink=Int(frame[y,x])
    function extent(dx,dy)
        n=0
        u,v=x+dx,y+dy
        while checkbounds(Bool,frame,v,u) && frame[v,u]==ink
            n+=1
            u+=dx
            v+=dy
        end
        return n
    end
    return (ink,extent(1,0),extent(-1,0),extent(0,1),extent(0,-1))
end

function strip_contact(row,clocks,offset)
    operator_residual(row,clocks,offset)==0 || return false
    return isnothing(row.pattern) ||
        sum(w->length(w.edits)÷4,row.pattern.windows;init=0)==row.changes
end

# A withdrawal concerns only membership in the training set. Absolute
# clock offsets, the last paid command and all other consumers stay put.
function click_domain(rows,frame,command,clocks;excluded=())
    ids=findall(r->r.command[1]==6 && r.event_id ∉ excluded,rows)
    length(ids)>=2 || return nothing
    quiet=[strip_contact(rows[i],clocks,length(rows)-i+1) for i in ids]
    sources=findall(quiet)
    length(unique(rows[ids[k]].command for k in sources))>=2 || return nothing
    events=[rows[i].event_id for i in ids]
    if all(quiet)
        # Direct matched comparison. The previous unchanged image gives
        # no evidence for a *different* form in the same ink on that image.
        r=last(rows)
        if r.event_id ∉ excluded && r.command[1]==6 && r.before==frame && r.after==frame
            a=contact_readings(frame,r.command)
            b=contact_readings(frame,command)
            if !isnothing(a) && !isnothing(b) && first(a)==first(b) && a!=b &&
                !any(i->contact_readings(rows[i].before,rows[i].command)==b,ids)
                return (;events,quiet,reason="new_form",minimal=Vector{Int}[],matches=Vector{Int}[])
            end
        end
        return (;events,quiet,reason="uniform",minimal=[Int[]],matches=[sources])
    end
    # Only pay for the joint search when the undifferentiated rule
    # actually failed. Every minimal explanation must bind a quiet sample.
    past=[contact_readings(rows[i].before,rows[i].command) for i in ids]
    current=contact_readings(frame,command)
    (isnothing(current) || any(isnothing,past)) && return nothing
    columns=[Int[q[k] for q in past] for k in eachindex(current)]
    choices=[Set([Int(q)]) for q in quiet]
    search=witnessed_joint_refinements(columns,choices;bindings=events)
    minimal=search.minimal
    matches=[findall(a->all(k->a[k]==current[k],key),past) for key in minimal]
    reason=search.status!="complete" ? search.status : any(isempty,matches) ? "unbound" :
        all(m->quiet[first(m)],matches) ? "consistent" : "contradicted"
    # All five before readings were visible. Even if the domain remains
    # unidentifiable, retain the actual conflicting pair and its sources.
    conflict=search.status=="inseparable" ? compatible_obstruction(columns,choices,collect(eachindex(columns))) :
        search.first.core
    separation=(;conflict=obstruction_proof(choices,conflict),search.deletions)
    return (;events,quiet,reason,minimal,matches,separation)
end

function domain_sources(domain)
    isnothing(domain) && return String[]
    domain.reason=="uniform" && return domain.events
    domain.reason=="consistent" || return String[]
    return domain.events[sort!(unique(reduce(vcat,domain.matches)))]
end
