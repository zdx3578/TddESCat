# An unchanged support can have lost neighbours in the immediately preceding
# observation. Bind the outside edit before examining the new response. The
# proposal is for a whole cohort, including every unchanged comparison role.
const FRONTIER_CURSOR="role-frontier/cursor"
const FRONTIER_RULE="adjacent-replacement/v1"

function frontier_class(parts,i,height,width)
    cells=parts.groups[i]
    x,X=extrema(first,cells)
    y,Y=extrema(p->p[2],cells)
    form=x==X || y==Y ? 2 : length(cells)==(X-x+1)*(Y-y+1) ? 3 : 4
    support=form+4*(2length(cells)>height*width)
    edge=x==0 || y==0 || X==width-1 || Y==height-1
    nearby=Set{Int}()
    for (a,b,_) in cells
        for (dx,dy) in FOUR_NEIGHBORS
            u,v=a+dx+1,b+dy+1
            checkbounds(Bool,parts.owner,v,u) || continue
            other=parts.owner[v,u]
            other==i || push!(nearby,other)
        end
        length(nearby)>=3 && break
    end
    return (support,1+min(length(nearby),3)+4edge)
end

function frontier_cohorts(old,now,parts)
    size(old)==size(now)==size(parts.owner) || error("Different frontier domains")
    h,w=size(now)
    touched=BitSet()
    # Source index, target index and observed replacement colour. The target
    # is a member of the new support. The source is a former neighbour.
    edits=Dict{Int,Vector{NTuple{3,Int}}}()
    for k in CartesianIndices(old)
        color=old[k]
        color==now[k] && continue
        push!(touched,parts.owner[k])
        y,x=Tuple(k)
        for (dx,dy) in FOUR_NEIGHBORS
            a,b=x+dx,y+dy
            checkbounds(Bool,now,b,a) && now[b,a]==color && old[b,a]==color || continue
            i=parts.owner[b,a]
            i ∉ touched && length(parts.groups[i])>1 || continue
            push!(get!(Vector{NTuple{3,Int}},edits,i),((y-1)*w+x-1,(b-1)*w+a-1,Int(now[k])))
        end
    end
    foreach(i->delete!(edits,i),touched)
    isempty(edits) && return (;cohorts=NamedTuple[],ambiguous=0)
    wanted=Dict(i=>frontier_class(parts,i,h,w) for i in keys(edits))
    classes=Set(values(wanted))
    groups=Dict{Tuple{Int,Int},Vector{NamedTuple}}()
    blocked=Set{Tuple{Int,Int}}()
    for (i,cells) in enumerate(parts.groups)
        (i in touched || length(cells)<2) && continue
        key=get(()->frontier_class(parts,i,h,w),wanted,i)
        key in classes || continue
        links=get(edits,i,NTuple{3,Int}[])
        writes=Dict{Int,Int}()
        for (_,dest,ink) in links
            get!(writes,dest,ink)==ink || push!(blocked,key)
        end
        # A partial outcome and an unchanged sibling are both necessary.
        length(writes)==length(cells) && push!(blocked,key)
        row=(;parent=member_root(cells,w),size=length(cells),ink=Int(first(cells)[3]),
            links=sort!(links),selected=length(writes))
        push!(get!(Vector{NamedTuple},groups,key),row)
    end
    cohorts=NamedTuple[]
    ambiguous=0
    for profile in sort!(collect(keys(groups)))
        rows=groups[profile]
        any(r->isempty(r.links),rows) || continue
        if profile in blocked
            ambiguous+=1
        else
            push!(cohorts,(;profile,roles=sort!(rows;by=r->r.parent)))
        end
    end
    return (;cohorts,ambiguous)
end

frontier_screen(obs)=semantic_hash((;obs.guid,domain=observation_domain(obs),frame=frame_key(last(obs.frames))))
frontier_interest(definition)=(;kind=:interest,space="role-frontier/"*definition,pattern=(1,))

function frontier_proof(index,definition,previous,before)
    selected=nothing
    rank(r)=(any(isnothing,r.groups),length(unique(r.groups))<3,!isdisjoint(r.events,(previous,before)),r.sequence,r.id)
    for id in get(index.watches,watch_keys(frontier_interest(definition)),())
        id in index.invalid && continue
        owner=index.owners[id]
        isdisjoint(owner.reads,index.invalid) || continue
        r=owner.origin.fact
        r.definition==definition || error("Frontier proof for another reader")
        owner.origin.kind==:frontier_refutation && return ("retired",nothing)
        owner.origin.kind==:frontier_example || error("Unknown frontier record")
        (isnothing(selected) || rank(r)<rank(selected)) && (selected=r)
    end
    return isnothing(selected) ? ("probe",nothing) : ("prediction",selected)
end

function frontier_forecast(index,obs,before,action;isolated=false)
    (isolated || action["id"] ∉ 1:5 || obs.action["id"] ∉ 1:6 || obs.state!="NOT_FINISHED") && return nothing
    entry=get(index.owners,FRONTIER_CURSOR,nothing)
    isnothing(entry) && return nothing
    cursor=entry.origin
    cursor.event==before && !isempty(cursor.prepared.cohorts) || return nothing
    isdisjoint((cursor.before,before),index.invalid) || return nothing
    cursor.screen==frontier_screen(obs) || error("Rebound frontier screen")
    # The absolute command number is local. Use only its relation to the
    # preceding public command in the predicate.
    port=relative_command(obs.action["id"],action["id"])
    domain=semantic_hash((;cursor.epoch,obs.guid,visible=observation_domain(obs),port))
    readings=NamedTuple[]
    for cohort in cursor.prepared.cohorts
        definition=semantic_hash([FRONTIER_RULE,domain,cohort.profile])
        mode,proof=frontier_proof(index,definition,cursor.before,before)
        reader=semantic_hash([definition,cursor.before,before,action,cohort,proof])
        push!(readings,(;reader,definition,mode,proof,cohort...))
    end
    # A caller must be unable to mutate either the cursor or its selected
    # proof by editing the returned, still unsealed decision.
    return deepcopy((;previous=cursor.before,before,action,domain,readings))
end

function frontier_reads(forecast)
    reads=String[forecast.previous,forecast.before]
    for r in forecast.readings
        isnothing(r.proof) || append!(reads,r.proof.events)
    end
    return sort!(unique!(reads))
end

function frontier_result(row,parts,screen)
    w=size(screen,2)
    misses=hold_errors=actual=0
    results=NamedTuple[]
    for role in row.roles
        y,x=divrem(role.parent,w)
        cells=parts.groups[parts.owner[y+1,x+1]]
        length(cells)==role.size && member_root(cells,w)==role.parent &&
            Int(first(cells)[3])==role.ink || error("Changed frontier binding")
        writes=Dict(dest=>ink for (_,dest,ink) in role.links)
        wrong=edits=0
        for (u,v,c) in cells
            observed=screen[v+1,u+1]
            wrong+=observed!=get(writes,v*w+u,Int(c))
            edits+=observed!=c
        end
        misses+=wrong
        hold_errors+=edits
        actual+=0<edits<length(cells)
        push!(results,(;role.parent,changed=edits,wrong))
    end
    split=actual>0 && any(r->r.changed==0,results)
    return (;misses,hold_errors,split,results)
end

function settle_frontiers!(index,before,after,event,groups,forecast;isolated=false,parts=nothing,next_parts=nothing)
    prior,ref=event["before_ref"],event["event_id"]
    event["completion"]=="confirmed" && event["action"]==after.action && prior!=ref ||
        error("Unpaid frontier observation")
    cursor=get(index.owners,FRONTIER_CURSOR,nothing)
    root=scoped_event_root(event)
    frozen=semantic_hash(forecast)
    group=get(groups,ref,nothing)
    input=frontier_screen(before)
    if !isnothing(cursor)
        lastrow=cursor.origin
        if lastrow.event==ref
            lastrow.root==root && lastrow.isolated==isolated && lastrow.frozen==frozen &&
                lastrow.group==group && lastrow.input==input && lastrow.screen==frontier_screen(after) &&
                all(a->isnothing(a.learned) ||
                    a.learned.groups==[get(groups,e,nothing) for e in a.learned.events],lastrow.result.answers) ||
                error("Changed repeated frontier payment")
            return deepcopy(lastrow.result)
        end
        lastrow.sequence<event["sequence"] || error("Out-of-order frontier payment")
    end
    forecast==frontier_forecast(index,before,prior,event["action"];isolated) ||
        error("Frontier prediction changed between dispatch and receipt")
    # Separate the lifetime of a learned dimension from its most recent
    # input. An unconfirmed action cannot supply that input or a new proof.
    adjacent=!isnothing(cursor) && cursor.origin.event==prior && before.action["id"]!=0
    epoch=adjacent ? cursor.origin.epoch : prior
    continuous=!isolated && after.action["id"] in 1:6 && before.action["id"]!=7 &&
        continuous_scene(before,after) && after.state=="NOT_FINISHED" &&
        all(f->size(f)==size(last(before.frames)),after.frames)
    readable=continuous && group==ref && isdisjoint((prior,ref),index.invalid)
    answers=NamedTuple[]
    if !isnothing(forecast)
        events=[forecast.previous,prior,ref]
        roots=[get(groups,e,nothing) for e in events]
        readable && isnothing(parts) && (parts=color_components(last(before.frames)))
        for r in forecast.readings
            check=readable ? frontier_result(r,parts,last(after.frames)) : nothing
            result=!readable ? "unread" : check.misses==0 ? "supported" : "refuted"
            refs=isnothing(r.proof) ? roots : [r.proof.groups;roots]
            independence=any(isnothing,refs) ? "missing_group" : !allunique(refs) ? "shared_group" :
                isnothing(r.proof) ? "observation" : "separate"
            learned=nothing
            if readable && r.mode!="retired"
                supported=result=="supported"
                supported && !check.split && error("Missing negative frontier control")
                kind=supported ? :frontier_example : :frontier_refutation
                id="role-frontier/"*semantic_hash([root,r.definition,result])
                # Bind the test itself, independently of the selected proof.
                # Withdrawing one example must not erase an actual refutation.
                learned=(;id,r.definition,events,groups=roots,sequence=event["sequence"])
                register_consumer!(index,id,(;kind,fact=learned);reads=events,watches=[frontier_interest(r.definition)])
            end
            push!(answers,(;r.reader,r.mode,result,independence,check,learned))
        end
    end
    prepared=if readable
        isnothing(next_parts) && (next_parts=color_components(last(after.frames)))
        frontier_cohorts(last(before.frames),last(after.frames),next_parts)
    else
        (;cohorts=NamedTuple[],ambiguous=0)
    end
    result=(;readable,answers,opportunities=length(prepared.cohorts),prepared.ambiguous)
    origin=(;kind=:frontier_cursor,before=prior,event=ref,sequence=event["sequence"],root,frozen,group,
        input,screen=frontier_screen(after),epoch=continuous ? epoch : ref,prepared,result,isolated)
    register_consumer!(index,FRONTIER_CURSOR,origin)
    return deepcopy(result)
end
