# A mixed response inside one connected support is a question about membership.
# Each published test refers only to the earlier support, never to the next answer.
const MEMBER_CURSOR = "member-concept/cursor"

function member_context(index,obs,before,action)
    item=get(index.owners,MEMBER_CURSOR,nothing)
    epoch=!isnothing(item) && item.origin.event==before && obs.action["id"]!=0 ? item.origin.epoch : before
    domain=semantic_hash([epoch,obs.guid,observation_domain(obs),action_key(action)])
    return (;epoch,domain,space="member-concept/"*domain)
end

member_root(cells,width)=minimum(y*width+x for (x,y,_) in cells)

# A direction measures distance inside the parent. Pin its opposite edge
# and transverse extent, allowing the moving edge to shorten or grow.
function member_edges(cells)
    x,X=extrema(p->p[1],cells)
    y,Y=extrema(p->p[2],cells)
    return ((x,y,Y),(X,y,Y),(y,x,X),(Y,x,X))
end

function member_distances(frame,cells)
    return [contact_readings(frame,(6,x,y)) for (x,y,_) in cells]
end

function member_lessons(before,after,event,scope,groups;parts=nothing)
    frame=last(before.frames)
    outcome=last(after.frames)
    isnothing(parts) && (parts=color_components(frame))
    changed=Dict{Int,Vector{Int}}()
    # Skip all unchanged supports and all uniformly displaced parents
    # before evaluating the four columns.
    for y in axes(frame,1), x in axes(frame,2)
        frame[y,x]==outcome[y,x] && continue
        counts=get!(()->[0,Int(outcome[y,x])],changed,parts.owner[y,x])
        counts[1]+=1
        counts[2]==outcome[y,x] || (counts[2]=-1)
    end
    records=NamedTuple[]
    mixed=0
    root=scoped_event_root(event)
    prior,ref=event["before_ref"],event["event_id"]
    for i in sort!(collect(keys(changed)))
        cells=parts.groups[i]
        n,ink=changed[i]
        n==length(cells) && continue
        mixed+=1
        ink<0 && continue
        edited=BitVector(outcome[y+1,x+1]!=c for (x,y,c) in cells)
        distances=member_distances(frame,cells)
        lanes=member_edges(cells)
        tests=NamedTuple[]
        for axis in 1:4
            inside=maximum(distances[k][axis+1] for k in eachindex(cells) if edited[k])
            outside=minimum(distances[k][axis+1] for k in eachindex(cells) if !edited[k])
            # No interpolation through an unobserved gap.
            outside==inside+1 || continue
            push!(tests,(;axis,limit=inside,edge=lanes[axis]))
        end
        isempty(tests) && continue
        model=(;scope.domain,ink=Int(first(cells)[3]),target=ink,tests)
        definition=semantic_hash(model)
        parent=member_root(cells,size(frame,2))
        id="member-example/"*semantic_hash([root,parent,definition])
        # The witnesses disagree without the new attribute.
        witness=(;edited=cells[findfirst(edited)][1:2],held=cells[findfirst(!,edited)][1:2])
        push!(records,(;id,model,definition,parent,total=length(cells),changed=n,witness,root,
            before=prior,event=ref,sequence=event["sequence"],groups=[get(groups,prior,nothing),get(groups,ref,nothing)]))
    end
    sort!(records;by=r->r.parent)
    return (;mixed,records)
end

function member_candidates(index,space,command)
    # Multiple receipts of one rule are alternative proofs. A single live
    # disproof prevents its re-publication by an old or duplicate witness.
    chosen=Dict{String,NamedTuple}()
    retired=Set{String}()
    rank(r)=(!all(!isnothing,r.groups),length(unique(r.groups))<2,r.sequence,r.id)
    for id in get(index.watches,(:interest,space,1,command),())
        id in index.invalid && continue
        entry=index.owners[id]
        isdisjoint(entry.reads,index.invalid) || continue
        r=entry.origin.fact
        if entry.origin.kind==:member_retirement
            push!(retired,r.definition)
        elseif entry.origin.kind==:member_example
            old=get(chosen,r.definition,nothing)
            (isnothing(old) || rank(r)<rank(old)) && (chosen[r.definition]=r)
        else
            error("Foreign member-concept index entry")
        end
    end
    foreach(k->delete!(chosen,k),retired)
    return [chosen[k] for k in sort!(collect(keys(chosen)))]
end

function member_split(cells,distances,model)
    split=nothing
    for t in model.tests
        mask=BitVector(d[t.axis+1]<=t.limit for d in distances)
        (all(mask) || !any(mask) || !isnothing(split) && mask!=split) && return nothing
        split=mask
    end
    return split
end

function member_partition(frame,cells,mask,before)
    !isnothing(mask) && 0<count(mask)<length(cells) || error("Member did not refine its parent")
    parts=(cells[mask],cells[.!mask])
    bound=member_binding(frame,parts,before)
    !isnothing(bound) && bound.support==cells || error("Missing, overlapping or dislocated members")
    x0,y0=anchor(cells)
    template=shape_template(cells)
    names=["partition-role/"*semantic_hash([template,[(x-x0,y-y0) for (x,y,_) in p]]) for p in parts]
    return (;members=names,grouping=semantic_hash(bound.grouping),size=length(cells),selected=count(mask))
end

function member_forecast(index,known,obs,before,action;isolated=false,parts=nothing,revise=false,omit=(),reuse=false)
    (isolated || action["id"] ∉ 1:6 || obs.action["id"]==7 || obs.state!="NOT_FINISHED") && return nothing
    scope=member_context(index,obs,before,action)
    active=member_candidates(index,scope.space,action["id"])
    frame=last(obs.frames)
    studies=NamedTuple[]
    if revise
        function current_areas()
            isnothing(parts) && (parts=color_components(frame))
            return member_areas(parts)
        end
        changes=member_revisions(index,scope.space,action["id"],current_areas;omit,reuse)
        studies=changes.studies
        active=NamedTuple[active;changes.revised]
    end
    isempty(active) && isempty(studies) && return nothing
    isnothing(parts) && (parts=color_components(frame))
    wanted=Dict{Tuple,Vector{NamedTuple}}()
    directions=Dict{Int,Set{Int}}()
    for r in active
        t=first(r.model.tests)
        push!(get!(Set{Int},directions,r.model.ink),t.axis)
        push!(get!(Vector{NamedTuple},wanted,(r.model.ink,t.axis,t.edge)),r)
    end
    readings=NamedTuple[]
    conflicts=Int[]
    known_parents=Int[]
    unmatched=0
    for cells in parts.groups
        ink=Int(first(cells)[3])
        length(cells)>1 && haskey(directions,ink) || continue
        edges=member_edges(cells)
        distances=nothing
        parent=member_root(cells,size(frame,2))
        candidates=NamedTuple[]
        for axis in directions[ink], r in get(wanted,(ink,axis,edges[axis]),())
            all(t->t.edge==edges[t.axis],r.model.tests) || continue
            isnothing(distances) && (distances=member_distances(frame,cells))
            mask=member_split(cells,distances,r.model)
            if isnothing(mask)
                unmatched+=1
                continue
            end
            push!(candidates,(;mask,r))
        end
        isempty(candidates) && continue
        sort!(candidates;by=c->c.r.definition)
        head=first(candidates)
        if !all(c->c.mask==head.mask && c.r.model.target==head.r.model.target,candidates)
            push!(conflicts,parent)
            continue
        end
        partition=member_partition(frame,cells,head.mask,before)
        if any(k->k in known,partition.members)
            push!(known_parents,parent)
            continue
        end
        proofs=[member_proof(r) for (;r) in candidates]
        reader=semantic_hash([before,action,parent,partition,proofs])
        push!(readings,(;reader,parent,partition,proofs,model=head.r.model))
    end
    sort!(readings;by=r->r.parent)
    result=(;before,action,scope.domain,active=length(active),readings,unmatched,
        conflicts=sort!(conflicts),known=sort!(known_parents))
    return isempty(studies) ? result : merge(result,(;reopenings=studies))
end

function member_reads(forecast)
    refs=String[ref for r in forecast.readings for p in r.proofs for ref in (p.before,p.event)]
    for study in get(forecast,:reopenings,()), pair in (study.sources,study.failures), p in pair
        push!(refs,p.before,p.event)
    end
    return sort!(unique!(refs))
end

function member_independence(proof,groups,before,event)
    roots=[proof.groups;get(groups,before,nothing);get(groups,event,nothing)]
    any(isnothing,roots) && return "missing_group"
    length(unique(roots))==4 || return "shared_group"
    return "four_groups"
end

function member_answers(forecast,before,after,event,groups,continuous;parts=nothing)
    answers=NamedTuple[]
    isnothing(forecast) && return answers
    forecast.before==event["before_ref"] && forecast.action==event["action"] || error("Changed member command")
    isempty(forecast.readings) && return answers
    frame=last(before.frames)
    isnothing(parts) && (parts=color_components(frame))
    for r in forecast.readings
        y,x=divrem(r.parent,size(frame,2))
        cells=parts.groups[parts.owner[y+1,x+1]]
        mask=member_split(cells,member_distances(frame,cells),r.model)
        r.partition==member_partition(frame,cells,mask,forecast.before) || error("Changed frozen member support")
        result="unread"
        losses=nothing
        if continuous
            screen=last(after.frames)
            computed=0
            held=0
            whole=0
            for (i,(x,y,old)) in pairs(cells)
                value=screen[y+1,x+1]
                held+=value!=old
                whole+=value!=r.model.target
                computed+=value!=(mask[i] ? r.model.target : old)
            end
            losses=(;computed,held,whole)
            result=iszero(computed) ? "supported" : "refuted"
        end
        groups_read=[member_revision_independence(forecast,p,groups,forecast.before,event["event_id"]) for p in r.proofs]
        push!(answers,(;r.reader,r.parent,result,losses,groups=groups_read,
            independent=continuous && any(x->x in ("four_groups","outside_revision"),groups_read)))
    end
    return answers
end

function settle_members!(index,before,after,event,groups,forecast;isolated=false,parts=nothing,revise=false,reuse=false)
    reuse && !revise && error("Member reuse requires revision")
    prior,ref=event["before_ref"],event["event_id"]
    action=event["action"]
    event["completion"]=="confirmed" && action==after.action && prior!=ref || error("Unpaid member reading")
    cursor=get(index.owners,MEMBER_CURSOR,nothing)
    if !isnothing(cursor)
        previous=cursor.origin
        if previous.event==ref
            previous.root==scoped_event_root(event) && previous.frozen==semantic_hash(forecast) &&
                previous.isolated==isolated && get(previous,:revise,false)==revise &&
                get(previous,:reuse,false)==reuse ||
                error("Changed member receipt during replay")
            return previous.result
        end
        previous.sequence<event["sequence"] || error("Out of order member settlement")
    end
    scope=member_context(index,before,prior,action)
    continuous=!isolated && action["id"] in 1:6 && before.action["id"]!=7 &&
        continuous_scene(before,after) && after.state=="NOT_FINISHED" &&
        all(f->size(f)==size(last(before.frames)),after.frames)
    if continuous && isnothing(parts)
        parts=color_components(last(before.frames))
    end
    if !isnothing(forecast)
        !hasproperty(forecast,:reopenings) || revise || error("Unversioned member revision")
        if hasproperty(forecast,:reopenings)
            fresh=member_revisions(index,scope.space,action["id"],()->member_areas(
                isnothing(parts) ? color_components(last(before.frames)) : parts);reuse)
            fresh.studies==forecast.reopenings || error("Member revision lost its original evidence")
        end
        forecast.domain==scope.domain || error("Member concept crossed an observation boundary")
        for r in forecast.readings, p in r.proofs
            owner=index.owners[p.id]
            original=owner.origin.fact
            p.id ∉ index.invalid && isdisjoint(owner.reads,index.invalid) &&
                original.event==p.event && original.before==p.before && original.groups==p.groups &&
                original.definition==p.definition && original.sequence<event["sequence"] ||
                error("Member proposal lost a complete earlier proof")
        end
    end
    answers=member_answers(forecast,before,after,event,groups,continuous;parts)
    learned=continuous ? member_lessons(before,after,event,scope,groups;parts) : (;mixed=0,records=NamedTuple[])
    watch=(;kind=:interest,space=scope.space,pattern=(action["id"],))
    retired=NamedTuple[]
    if !isnothing(forecast)
        for (r,a) in zip(forecast.readings,answers)
            a.result=="refuted" || continue
            for p in r.proofs
                id="member-retirement/"*semantic_hash([ref,r.reader,p.definition])
                fact=(;id,p.definition,proof=p.id,event=ref,before=prior,r.reader)
                push!(retired,fact)
                # A public disproof stays attached to this exact definition,
                # even when its original supporting example is withdrawn.
                register_consumer!(index,id,(;kind=:member_retirement,fact);reads=[prior,ref],watches=[watch])
            end
        end
    end
    for fact in learned.records
        register_consumer!(index,fact.id,(;kind=:member_example,fact);reads=[prior,ref],watches=[watch])
    end
    if revise && (!isempty(learned.records) || !isempty(retired))
        remember_member_areas!(index,parts,prior,ref,groups;seal=reuse)
    end
    epoch=continuous ? scope.epoch : ref
    result=(;answers,learned.mixed,learned.records,retired)
    origin=(;kind=:member_cursor,event=ref,epoch,sequence=event["sequence"],
        root=scoped_event_root(event),isolated,frozen=semantic_hash(forecast),result)
    if reuse
        methods=publish_member_methods!(index,forecast,answers,learned.records)
        isempty(methods) || (result=merge(result,(;methods)))
        origin=merge(origin,(;reuse,result))
    end
    register_consumer!(index,MEMBER_CURSOR,revise ? merge(origin,(;revise)) : origin)
    return result
end

function check_member_permissions(index,record,action,before;obs=nothing,known=(),parts=nothing)
    if get(record,"unclaimed_version",0)>=9
        isnothing(obs) && error("Missing frontier input")
        desired=frontier_forecast(index,obs,before,action;isolated=haskey(record,"isolated_probe"))
        haskey(record,"frontier_forecast")==!isnothing(desired) && desired==get(record,"frontier_forecast",nothing) ||
            error("Changed frontier opportunity at dispatch")
    elseif haskey(record,"frontier_forecast")
        error("Unversioned frontier forecast")
    end
    if get(record,"unclaimed_version",0)>=6
        isnothing(obs) && error("Missing live frame for member revision")
        actual=member_forecast(index,known,obs,before,action;
            isolated=haskey(record,"isolated_probe"),parts,revise=true,reuse=record["unclaimed_version"]>=7)
        haskey(record,"member_forecast")==!isnothing(actual) &&
            actual==get(record,"member_forecast",nothing) || error("Changed member revision at dispatch")
        return nothing
    end
    haskey(record,"member_forecast") || return nothing
    forecast=record["member_forecast"]
    get(record,"unclaimed_version",0)>=5 && !haskey(record,"isolated_probe") &&
        forecast.action==action && forecast.before==before || error("Unbound member forecast")
    active=member_candidates(index,"member-concept/"*forecast.domain,action["id"])
    length(active)==forecast.active || error("Member availability changed before dispatch")
    live=Dict(p.id=>p for p in active)
    for r in forecast.readings
        !isempty(r.proofs) && r.reader==semantic_hash([before,action,r.parent,r.partition,r.proofs]) &&
            semantic_hash(r.model)==first(r.proofs).definition || error("Changed member reading")
        for p in r.proofs
            source=get(live,p.id,nothing)
            !isnothing(source) && source.definition==p.definition && source.before==p.before &&
                source.event==p.event && source.groups==p.groups || error("Retired member evidence")
        end
    end
    return nothing
end

# Replay the original chronology into an empty index. Looking up the final
# live set here would apply later retirements to earlier predictions.
member_history()=(;index=DependencyIndex(),known=Set{String}(),groups=Dict{String,Union{Nothing,String}}())

function verify_member_record!(history,before,after,event,decision,recorded)
    isolated=haskey(decision,"isolated_probe")
    revise=get(decision,"unclaimed_version",0)>=6
    reuse=get(decision,"unclaimed_version",0)>=7
    forecast=member_forecast(history.index,history.known,before,event["before_ref"],event["action"];isolated,revise,reuse)
    haskey(decision,"member_forecast")==!isnothing(forecast) &&
        semantic_hash(get(decision,"member_forecast",nothing))==semantic_hash(forecast) ||
        error("Member projection differs from its paid prefix")
    get(decision,"unclaimed_version",0)>=8 &&
        verify_member_motion!(history.index,before,forecast,event,decision)
    history.groups[event["event_id"]]=recorded["coverage"]["confirmation_group"]
    result=settle_members!(history.index,before,after,event,history.groups,forecast;isolated,revise,reuse)
    semantic_hash(result)==semantic_hash(recorded["member_concepts"]) ||
        error("Changed original member effect or proof")
    if get(decision,"unclaimed_version",0)>=9
        fronts=frontier_forecast(history.index,before,event["before_ref"],event["action"];isolated)
        haskey(decision,"frontier_forecast")==!isnothing(fronts) &&
            semantic_hash(get(decision,"frontier_forecast",nothing))==semantic_hash(fronts) ||
            error("Frontier differs from the paid prefix")
        actual=settle_frontiers!(history.index,before,after,event,history.groups,fronts;isolated)
        semantic_hash(actual)==semantic_hash(recorded["role_frontiers"]) || error("Changed frontier evidence")
    elseif haskey(decision,"frontier_forecast") || haskey(recorded,"role_frontiers")
        error("Unversioned frontier payment")
    end
    for row in get(recorded,"phase_partitions",())
        union!(history.known,row["members"])
    end
    return nothing
end

function verify_member_index(index,history)
    required=isnothing(history) ? () : keys(history.index.owners)
    for id in required
        entry=history.index.owners[id]
        get(index.owners,id,nothing)==entry && all(k->id in get(index.readers,k,()),entry.reads) &&
            all(w->id in get(index.watches,watch_keys(w),()),entry.watches) ||
            error("Missing member proof, reverse read or interest")
    end
    for (id,entry) in index.owners
        get(entry.origin,:kind,nothing) in (:member_cursor,:member_example,:member_retirement,:member_area,:member_method,
            :frontier_cursor,:frontier_example,:frontier_refutation,:exact_response_sample,:exact_response_cursor) || continue
        id in required || error("Injected member evidence in restored knowledge")
    end
    return nothing
end
