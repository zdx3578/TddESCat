# Late settlement of omissions. Distinguish an exposed pixel from a joint
# question about it, and a repeatable observation from a cause or a policy.
const UNCLAIMED_VERSION=9
const OBSERVATION_SERVICE_VERSION=1

# The paid search restriction currently costs more than an exhaustive
# scan on short public prefixes. Preserve v6 for unrestricted play.
function observation_version(config,frozen)
    frozen && return 0
    budget=get(config.execution,"max_ordinary_actions",nothing)
    return budget isa Int && budget>0 ? UNCLAIMED_VERSION : 6
end

# Every stored shape was a connected component in the source. A later
# superset at the same cells must not silently rebind a merged object.
function role_visible(frame,shape)
    all(cell->frame[cell[2]+1,cell[1]+1]==cell[3],shape) || return false
    cells=Set((c[1],c[2]) for c in shape)
    for (x,y,c) in shape, (dx,dy) in FOUR_NEIGHBORS
        u,v=x+dx,y+dy
        checkbounds(Bool,frame,v+1,u+1) && frame[v+1,u+1]==c && (u,v) ∉ cells && return false
    end
    return true
end

function role_probe_ready(frame,attribute)
    origins=attribute["origins"]
    return role_visible(frame,first(origins)) &&
        !any(shape->role_visible(frame,shape),Iterators.drop(origins,1)) &&
        !any(shape->role_visible(frame,shape),attribute["targets"])
end

function observation_answer(spec,before,after,pattern,alternatives)
    pattern.boundary==:continuous && all(w->w.alignment==:aligned,pattern.windows) || return nothing
    x,y=spec.point
    value(frame)=Int(frame[y+1,x+1])
    value(last(before.frames))==spec.ink || error("Observation lost its bound public input")
    if spec.kind=="role_destination"
        # 0 denotes competing visible destinations. No destination in
        # scope is unknown. A new singleton says nothing about the identity
        # of the old cohort, nor does it grant control.
        result=nothing
        for (i,shape) in enumerate(spec.attribute["targets"])
            role_visible(last(after.frames),shape) || continue
            isnothing(result) || return 0
            result=i
        end
        return result
    elseif spec.kind=="identity"
        return Int(spec.attribute in alternatives)
    elseif spec.kind=="reversal"
        spec.phase+1<length(after.frames) || return nothing
        return Int(value(after.frames[spec.phase+1])==spec.attribute && value(last(after.frames))==spec.ink)
    end
    return value(last(after.frames))
end

function observation_domain(obs)
    return (;game=obs.game_id,level=obs.levels_completed,shape=size(last(obs.frames)),
        available=sort(obs.available_actions))
end

# One initial distinction per source type and colour transition. The rest
# remain locatable by their exact event and are not assumed equivalent.
function unclaimed_observations(before,after,event,pattern,claims,residual,alternatives,operator;
        isolated=false,role_questions=())
    unknown=String[]
    rows=NamedTuple[]
    covered=Set{Pixel}()
    reused=String[]
    for q in claims
        q.event==event["event_id"] && q.action==event["action"] || error("Foreign omission reader")
        push!(reused,q.id)
        q.window=="final" && union!(covered,q.points)
    end
    if isolated || pattern.boundary!=:continuous || any(w->w.alignment!=:aligned,pattern.windows)
        push!(unknown,isolated ? "isolated" : "missing_successor")
        return (;rows,unknown,reused=sort!(unique!(reused)))
    end
    left,right=last(before.frames),last(after.frames)
    at(f,p)=Int(f[p[2]+1,p[1]+1])
    action=event["action"]
    domain=observation_domain(before)
    seen=Set{Tuple}()
    function request(kind,p,phase,attribute,cause)
        old=at(left,p)
        signature=(kind,old,attribute,phase)
        signature in seen && return
        push!(seen,signature)
        spec=(;kind,point=p,phase,attribute,ink=old)
        answer=observation_answer(spec,before,after,pattern,alternatives)
        rival=kind in ("identity","reversal") ? 1-answer : kind=="held" ? attribute : old
        answer==rival && return
        scope=response_digest((;domain,command=action_key(action),spec))
        push!(rows,(;scope,spec,answer,rival,cause))
    end
    forecast=!isnothing(operator) && operator.status=="forecast"
    writes=Set{Pixel}()
    images=NTuple{9,Int}[]
    pixels=Pixel[]
    catalog=Set{NTuple{9,Int}}()
    function collect_image(origin,p,old,attr,phase)
        r=(origin,at(left,p),at(right,p),old,attr,phase,Int(forecast),Int(p in covered),Int(p in writes))
        r in catalog && return
        push!(catalog,r)
        push!(images,r)
        push!(pixels,p)
    end
    if forecast
        for part in operator.parts, (x,y,old,new) in part.writes
            p=(Int(x),Int(y))
            push!(writes,p)
            old!=new && collect_image(1,p,Int(old),Int(new),-1)
        end
    end
    for p in sort(residual)
        at(left,p)==at(right,p) && continue
        collect_image(2,p,0,0,-1)
    end
    # The existing indexed reader explains a single phase. It does not
    # answer whether that same point also regains its *before* value.
    first_change=nothing
    for (i,w) in enumerate(pattern.windows)
        i==length(pattern.windows) && !forecast && !isnothing(first_change) && break
        for j in 1:4:length(w.edits)
            p=(Int(w.edits[j]),Int(w.edits[j+1]))
            isnothing(first_change) && (first_change=p)
            !forecast && i==length(pattern.windows) && break
            collect_image(3,p,0,Int(w.edits[j+3]),i<length(pattern.windows) ? i-1 : -1)
        end
    end
    count_work!("unclaimed_input_classes",length(images))
    for (i,mode,phase,attr) in unclaimed_dimensions(images)
        kind,cause=UNCLAIMED_DIMENSIONS[mode]
        request(kind,pixels[i],phase,attr,cause)
    end
    for name in sort!(unique(alternatives))
        name in ("competing_support_correspondences","ambiguous_selection_binding") || continue
        point=name=="ambiguous_selection_binding" && action["id"]==6 ?
            (action["x"],action["y"]) : first_change
        if isnothing(point) || !checkbounds(Bool,left,point[2]+1,point[1]+1)
            push!(unknown,"missing_role_anchor")
        else
            request("identity",point,-1,name,"unresolved_role")
        end
    end
    for q in role_questions
        q.event==event["event_id"] && q.before==event["before_ref"] && q.action==action ||
            error("Foreign role ambiguity")
        spec=q.spec
        all(s->role_visible(left,s),spec.attribute["origins"]) &&
            all(s->role_visible(right,s),spec.attribute["targets"]) || error("Unobserved competing roles")
        answer=observation_answer(spec,before,after,pattern,alternatives)
        answer==0 || error("Single destination declared ambiguous")
        scope=response_digest((;domain,command=action_key(action),spec))
        push!(rows,(;scope,spec,answer,rival=1,cause="competing_role_destinations"))
    end
    return (;rows=sort!(rows;by=r->r.scope),unknown,reused=sort!(unique!(reused)))
end

function observation_example(before,event,group,row)
    x,y=row.spec.point
    readings=contact_readings(last(before.frames),(6,x,y))
    root=scoped_event_root(event)
    id="observation-fact/"*response_digest([row.scope,root])
    fact=(;id,row.scope,row.spec,row.answer,row.rival,readings,root,group,
        event=event["event_id"],before=event["before_ref"],sequence=event["sequence"])
    return hasproperty(row,:role_sources) ? merge(fact,(role_sources=String.(row.role_sources),)) : fact
end

function publish_observations!(knowledge,before,event,group,opened,answered)
    index=knowledge.dependencies
    domain=observation_domain(before)
    action=event["action"]
    published=String[]
    for row in Iterators.flatten((answered,opened))
        isnothing(row.answer) && continue
        fact=observation_example(before,event,group,row)
        fact.id in published && continue
        push!(published,fact.id)
        key="observation-question/"*row.scope
        old=get(index.owners,fact.id,nothing)
        if !isnothing(old)
            old.origin.fact==fact || error("Conflicting public observation replay")
            continue
        end
        write_construction_owner!(knowledge,fact.id,(;kind=:observation_fact,fact);
            reads=[fact.before,fact.event])
        prior=get(index.owners,key,nothing)
        facts=isnothing(prior) ? [fact.id] : [prior.origin.facts;fact.id]
        # Only this lookup index survives withdrawal. Every future consumer
        # has to rebind at least one independent live reading.
        watch=(;kind=:interest,space="observation/"*response_digest(domain),pattern=(action["id"],))
        write_construction_owner!(knowledge,key,(;kind=:observation_question,action,facts);
            reads=String[],watches=[watch])
    end
    return sort!(published)
end

function observation_reader(live,frame,before,action)
    ordered=sort(live;by=r->(r.sequence,r.id))
    source=first(ordered)
    spec=source.spec
    x,y=spec.point
    frame[y+1,x+1]==spec.ink || return nothing
    spec.kind=="role_destination" && !role_probe_ready(frame,spec.attribute) && return nothing
    current=contact_readings(frame,(6,x,y))
    answer=source.answer
    keys=Vector{Int}[]
    mode="repeat"
    if any(r->r.answer!=answer,ordered)
        columns=[Int[r.readings[k] for r in ordered] for k in 2:5]
        distinctions=witnessed_joint_refinements(columns,[Set([r.answer]) for r in ordered];
            bindings=getproperty.(ordered,:id))
        distinctions.status=="complete" || return nothing
        keys=distinctions.minimal
        predictions=Set{Int}()
        for key in keys
            i=findfirst(r->all(k->r.readings[k+1]==current[k+1],key),ordered)
            isnothing(i) && return nothing
            push!(predictions,ordered[i].answer)
        end
        length(predictions)==1 || return nothing
        answer=only(predictions)
        mode="before_partition"
    end
    independent=length(Set(r.group for r in ordered if !isnothing(r.group)))
    independent>1 && mode=="repeat" && (mode="subsequent")
    rival=answer==source.answer ? source.rival : source.answer
    return (;before,action,source.scope,spec,answer,rival,mode,keys,current,
        facts=getproperty.(ordered,:id),events=getproperty.(ordered,:event),
        groups=getproperty.(ordered,:group),first_sequence=source.sequence)
end

function pending_observations(index,obs,before;rebind=false,services=nothing)
    domain=observation_domain(obs)
    space="observation/"*response_digest(domain)
    # A new request may share the paid command with an already learned
    # forecast. Rank independently so neither purpose displaces the other.
    proposals=NamedTuple[]
    for id in obs.available_actions
        1<=id<=6 || continue
        for key in get(index.watches,(:interest,space,1,id),())
            key in index.invalid && continue
            origin=index.owners[key].origin
            live=[index.owners[r].origin.fact for r in origin.facts if r ∉ index.invalid]
            isempty(live) && continue
            proposal=observation_reader(live,last(obs.frames),before,origin.action)
            isnothing(proposal) && continue
            push!(proposals,proposal)
        end
    end
    # Only representatives can enter the vote. Keep every eligible scope
    # by command until arbitration names the actual audience. Role transfer
    # is evaluated lazily for additional readers on the issued command.
    if !isnothing(services)
        for p in proposals
            push!(get!(Vector{NamedTuple},services,action_key(p.action)),p)
        end
    end
    return map(observation_agenda(proposals)) do k
        p=proposals[k]
        rebind && p.mode=="repeat" && p.spec.kind=="role_destination" ?
            merge(p,(role_rebinding=role_rebinding(index,space,p),)) : p
    end
end

observation_order(p)=(p.mode!="repeat",length(p.facts),p.first_sequence,p.scope)

function served_observations(index,obs,action,before,contracts,services;rebind=false)
    active=Set{String}(c.observation_probe.scope for c in contracts if hasproperty(c,:observation_probe))
    proposals=get(services,action_key(action),())
    space="observation/"*response_digest(observation_domain(obs))
    selected=NamedTuple[]
    for p in proposals
        p.before==before && p.action==action || error("Foreign observation service")
        p.scope in active && continue
        if rebind && p.mode=="repeat" && p.spec.kind=="role_destination"
            p=merge(p,(role_rebinding=role_rebinding(index,space,p),))
        end
        push!(selected,p)
    end
    allunique(p.scope for p in selected) || error("Duplicate observation service")
    sort!(selected;by=observation_order)
end

function check_observation_services(index,record,contracts,action,before)
    version=get(record,"observation_service_version",0)
    batch=get(record,"observation_forecast",nothing)
    if version===0
        batch isa AbstractVector && error("Unversioned observation services")
        return
    end
    version===OBSERVATION_SERVICE_VERSION && get(record,"unclaimed_version",0)>=4 ||
        error("Unknown observation service protocol")
    !haskey(record,"observation_forecast") && return
    batch isa AbstractVector && !isempty(batch) && !haskey(record,"isolated_probe") &&
        issorted(batch;by=observation_order) || error("Invalid observation audience")
    seen=Set{String}(c.observation_probe.scope for c in contracts if hasproperty(c,:observation_probe))
    for p in batch
        p.action==action && p.before==before && p.scope ∉ seen && !isempty(p.facts) &&
            length(p.facts)==length(p.events)==length(p.groups) && allunique(p.facts) &&
            isdisjoint(p.facts,index.invalid) && isdisjoint(p.events,index.invalid) ||
            error("Withdrawn or overlapping observation")
        question="observation-question/"*p.scope
        question ∉ index.invalid && index.owners[question].origin.action==action ||
            error("Changed observation service binding")
        for (id,event,group) in zip(p.facts,p.events,p.groups)
            fact=index.owners[id].origin.fact
            fact.scope==p.scope && fact.event==event && fact.group==group && fact.spec==p.spec ||
                error("Changed source of observation service")
        end
        push!(seen,p.scope)
    end
    check_role_permissions(index,((observation_probe=p,) for p in batch))
end

function observation_offers(readers)
    return [(;p.action,definition=p.scope,identity=("unclaimed",p.scope,p.facts),
        reason="test_unclaimed_observation",observation_probe=p) for p in readers if p.mode=="repeat"]
end

function read_observation_probes(contracts,passive,obs,after,event,pattern,alternatives)
    readings=NamedTuple[]
    function read(p,question)
        p.before==event["before_ref"] && p.action==event["action"] &&
            event["event_id"] ∉ p.events || error("Unbound observation probe")
        actual=observation_answer(p.spec,obs,after,pattern,alternatives)
        status=isnothing(actual) ? "unknown" : actual==p.answer ? "supported" : "refuted"
        row=(;question,p.scope,p.spec,rival=actual==p.rival ? p.answer : p.rival,answer=actual,expected=p.answer,status,
            p.mode,p.groups,event=event["event_id"])
        push!(readings,hasproperty(p,:role_rebinding) ? merge(row,(role_probe=p,)) : row)
    end
    for c in contracts
        hasproperty(c,:observation_probe) && read(c.observation_probe,c.question)
    end
    if passive isa AbstractVector
        foreach(p->read(p,nothing),passive)
    elseif !isnothing(passive)
        read(passive,nothing)
    end
    return readings
end

function close_observations!(knowledge,obs,after,event,effects,readings,decision,check)
    feedback=something(check["public_relation_feedback"],(;))
    isolated=haskey(decision,"isolated_probe")
    role_questions=!isolated && get(decision,"unclaimed_version",0)>=2 &&
        "competing_support_correspondences" in effects.alternatives ? competing_role_questions(effects) : ()
    missed=unclaimed_observations(obs,after,event,effects.pattern,get(feedback,:residual_questions,()),
        effects.residual,effects.alternatives,get(decision,"response_operator",nothing);isolated,role_questions)
    group=check["coverage"]["confirmation_group"]
    answers=map(readings) do r
        outside=!isnothing(group) && all(!isnothing,r.groups) && group ∉ r.groups
        hasproperty(r,:role_probe) || return (;r...,outside)
        get(decision,"unclaimed_version",0)>=4 || error("Unversioned role forecast")
        clean=Base.structdiff(r,(role_probe=nothing,))
        return role_observation(r.role_probe,(;clean...,outside),group)
    end
    fresh=publish_observations!(knowledge,obs,event,group,missed.rows,answers)
    return (;missed,answers,fresh)
end

# Recovery authenticates every indexed example against the paid readout,
# including both sides of the observation. A pointer is never its own proof.
function check_observation_record!(index,before,event,decision,recorded,expected,counts)
    version=get(decision,"unclaimed_version",0)
    version isa Int && version in 0:UNCLAIMED_VERSION &&
        (version>0)==haskey(recorded,"unclaimed") ||
        error("Unversioned or missing observation settlement")
    audience=get(decision,"observation_service_version",0)
    audience===0 || audience===OBSERVATION_SERVICE_VERSION && version>=4 ||
        error("Unknown recovered observation service protocol")
    if haskey(decision,"observation_forecast")
        !haskey(decision,"isolated_probe") && version>0 &&
            (decision["observation_forecast"] isa AbstractVector)==(audience==1) ||
            error("Unversioned or isolated observation audience")
    end
    version==0 && return
    data=recorded["unclaimed"]
    if version>=3 && !haskey(decision,"isolated_probe")
        ar=decision["task_arbitration"]
        ranked=Set(ar["ranking_ready"])
        readers=Dict{String,Any}()
        for p in ar["candidates"]
            haskey(p,"observation_probe") && p["action"]==event["action"] || continue
            probe=p["observation_probe"]
            !haskey(readers,p["question"]) && p["ready"] && !p["control"] && !haskey(p,"control_use") &&
                p["source"]=="effect_discrimination" && p["reason"]=="test_unclaimed_observation" &&
                probe["mode"]=="repeat" && probe["action"]==event["action"] &&
                probe["before"]==event["before_ref"] || error("Changed observation candidate")
            readers[p["question"]]=probe
        end
        offered=sort!(collect(setdiff(keys(readers),ranked)))
        contracted=[c for c in decision["question_contracts"] if haskey(c,"observation_probe")]
        matched=String[r["question"] for r in data["answers"] if !isnothing(r["question"])]
        offered==ar["observation_companions"] && allunique(p["scope"] for p in values(readers)) &&
            ar["choice"]["question"] ∉ offered && length(readers)==length(contracted) &&
            all(c->c["action"]==event["action"] && isempty(c["queries"]) &&
                c["observation_probe"]==get(readers,c["question"],nothing),contracted) &&
            allunique(matched) && issetequal(matched,keys(readers)) && issubset(matched,ar["served"]) ||
            error("Observation companion recovery changed its paid command or reader")
        services=Dict{String,Any}()
        if audience===OBSERVATION_SERVICE_VERSION
            passive=get(decision,"observation_forecast",[])
            passive isa AbstractVector && (!haskey(decision,"observation_forecast") || !isempty(passive)) ||
                error("Malformed paid observation batch")
            received=[r for r in data["answers"] if isnothing(r["question"])]
            active=Set(p["scope"] for p in values(readers))
            issorted(passive;by=p->(p["mode"]!="repeat",length(p["facts"]),p["first_sequence"],p["scope"])) &&
                length(passive)==length(received) || error("Dropped observation service")
            for (p,r) in zip(passive,received)
                scope=p["scope"]
                scope ∉ active && !haskey(services,scope) && scope==r["scope"] &&
                    p["before"]==event["before_ref"] && p["action"]==event["action"] &&
                    p["spec"]==r["spec"] && p["mode"]==r["mode"] && p["answer"]==r["expected"] &&
                    p["groups"]==r["groups"] && !isempty(p["facts"]) &&
                    length(p["facts"])==length(p["events"])==length(p["groups"]) && allunique(p["facts"]) ||
                    error("Changed observation service")
                index.owners["observation-question/"*scope].origin.action==event["action"] ||
                    error("Recovered a foreign observation service")
                for (id,source,source_group) in zip(p["facts"],p["events"],p["groups"])
                    fact=index.owners[id].origin.fact
                    fact.sequence<event["sequence"] && fact.event==source && fact.group==source_group &&
                        fact.scope==scope && response_digest(fact.spec)==response_digest(p["spec"]) ||
                        error("Late or unrelated observation service")
                end
                services[scope]=p
            end
        end
        version>=4 && verify_role_record!(index,before,event,readers,data,recorded["coverage"]["confirmation_group"];services)
    end
    group=recorded["coverage"]["confirmation_group"]
    retained=Set{String}()
    for row in Iterators.flatten((data["answers"],data["missed"]["rows"]))
        isnothing(row["answer"]) && continue
        spec=row["spec"]
        version<2 && spec["kind"]=="role_destination" && error("Unversioned role experiment")
        reading=(scope=row["scope"],spec=(kind=spec["kind"],point=Tuple(spec["point"]),phase=spec["phase"],
            attribute=spec["attribute"],ink=spec["ink"]),answer=row["answer"],rival=row["rival"])
        if haskey(row,"role_sources")
            version>=4 && spec["kind"]=="role_destination" || error("Unversioned role sources")
            reading=merge(reading,(role_sources=row["role_sources"],))
        end
        fact=observation_example(before,event,group,reading)
        fact.id in retained && continue
        fact.id ∉ expected || error("Repeated recovered observation")
        push!(retained,fact.id)
        key="observation-question/"*fact.scope
        push!(expected,key,fact.id)
        item=index.owners[fact.id]
        item.origin.fact==fact && item.reads==sort([fact.event,fact.before]) &&
            all(ref->fact.id in get(index.readers,ref,()),item.reads) || error("Lost original observation")
        question=index.owners[key].origin
        question.action==event["action"] && fact.id in question.facts || error("Changed observation binding")
        space="observation/"*response_digest(observation_domain(before))
        key in get(index.watches,(:interest,space,1,event["action"]["id"]),()) ||
            error("Observation lost its wake-up condition")
        counts[key]=get(counts,key,0)+1
    end
    sort!(collect(retained))==data["fresh"] || error("Restored observation census differs")
end

const UNCLAIMED_DIMENSIONS=(("held","promised_change_absent"),("change","no_final_reader"),
                             ("reversal","no_joint_window"),("hold_breach","implicit_hold_failed"))

function unclaimed_dimensions(images)
    isempty(images) && return NTuple{4,Int}[]
    worker=NativeActionCategory.CHANNEL[]
    if isnothing(worker)
        isnothing(LIVE_AUTHORITY[]) || error("Missing observation solver")
        rows=NTuple{4,Int}[]
        seen=Set{NTuple{4,Int}}()
        for (i,(origin,ink,last,old,value,t,forecast,claimed,written)) in pairs(images)
            row=if origin==1
                forecast==1 && last==old!=value || continue
                (1,-1,value)
            elseif origin==3 && t>=0 && value!=ink==last
                (3,t,value)
            else
                ink!=last && claimed==written==0 && (origin==2 || forecast==1) || continue
                (origin==2 ? 2 : 4,-1,last)
            end
            key=(ink,row...)
            key in seen && continue
            push!(seen,key)
            push!(rows,(i,row...))
        end
        return rows
    end
    input=IOBuffer()
    println(input,length(images))
    for row in images
        println(input,join(row,' '))
    end
    raw=NativeActionCategory.exchange(worker,input,"unclaimed")
    length(raw)%4==0 || error("Truncated observation reply")
    rows=NTuple{4,Int}[(raw[i],raw[i+1],raw[i+2],raw[i+3]) for i in 1:4:length(raw)]
    all(((i,m,t,v),)->1<=i<=length(images) && 1<=m<=4 && (m==3 ? t==images[i][6] : t==-1) &&
        v==images[i][m in (1,3) ? 5 : 3],rows) && all(i->rows[i-1][1]<rows[i][1],2:length(rows)) ||
        error("Unbound omission returned by native solver")
    return rows
end

function observation_agenda(proposals)
    isempty(proposals) && return Int[]
    worker=NativeActionCategory.CHANNEL[]
    if isnothing(worker)
        isnothing(LIVE_AUTHORITY[]) || error("Missing observation agenda")
        selected=Dict{Tuple{PublicActionKey,Bool},Int}()
        order(p)=(length(p.facts),p.first_sequence,p.scope)
        for (i,p) in pairs(proposals)
            key=(action_key(p.action),p.mode!="repeat")
            prior=get(selected,key,0)
            (iszero(prior) || order(p)<order(proposals[prior])) && (selected[key]=i)
        end
        return [selected[k] for k in sort!(collect(keys(selected)))]
    end
    # Command and scope ordinals preserve the previous total tie-breaker.
    commands=sort!(unique!(PublicActionKey[action_key(p.action) for p in proposals]))
    scopes=sort!(unique!(String[p.scope for p in proposals]))
    input=IOBuffer()
    println(input,length(proposals))
    for p in proposals
        println(input,searchsortedfirst(commands,action_key(p.action)),' ',Int(p.mode!="repeat"),' ',
                length(p.facts),' ',p.first_sequence,' ',searchsortedfirst(scopes,p.scope))
    end
    order=NativeActionCategory.exchange(worker,input,"observation_agenda")
    all(i->i in eachindex(proposals),order) || error("Foreign observation selection")
    key(p)=(action_key(p.action),p.mode!="repeat")
    key.(proposals[order])==sort!(unique!(key.(proposals))) || error("Dropped observation purpose")
    return order
end
