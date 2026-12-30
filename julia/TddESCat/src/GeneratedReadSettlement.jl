# Do not checkpoint mutable projections. Reconstruct them from the live,
# contiguous suffix of the original trial vector and rebind every source.
function refresh!(d,knowledge,obs,before;observe=nothing)
    index=knowledge.dependencies
    trials=knowledge.trials
    upper=findlast(t->t.sample.event_id==before,trials)
    stop=something(upper,0)
    start=stop+1
    anchor=before
    for i in stop:-1:1
        trial=trials[i]
        sample=trial.sample
        sample.event_id==anchor && !isnothing(trial.effects) || break
        p=trial.effects.pattern
        !isnothing(p) && p.event==anchor && p.before==sample.before_id &&
            sample.action==trial.action["id"] && eligible_history(p,sample.action,size(last(obs.frames))) || break
        owner=action_object_owner(anchor)
        isdisjoint(index.invalid,(owner,anchor,sample.before_id)) || break
        if !isempty(index.invalid) && haskey(index.owners,owner)
            isnothing(response_source_roots(index,trial)) && break
        end
        start=i
        anchor=sample.before_id
    end
    n=stop-start+1
    if anchor!=d.anchor || length(d.samples)>n ||
            any(j->d.samples[j].event!=trials[start+j-1].sample.event_id,eachindex(d.samples))
        begin!(d,anchor,n==0 ? last(obs.frames) : trials[start].sample.before)
    end
    for i in start+length(d.samples):stop
        t=trials[i]
        s=t.sample
        change=adjacent_from_receipt(t.effects.pattern,action_key(t.action),s.before,s.after)
        delta=A.ActionFrameDiff(change.event,change.before,change.command,:continuous,s.before,
            A.ImageDelta[change.windows...],change.endpoint,collect(t.effects.pattern.public_before.available_actions),(-1,-1))
        advance!(d,delta;observe=i==stop ? observe : nothing)
    end
    verify_prefix(d,obs,before)
    empty!(d.retired)
    union!(d.retired,(id for id in index.invalid if startswith(id,"generated-read/")))
    d
end

function pending(index,anchor)
    cursor=get(index.owners,CURSOR,nothing)
    isnothing(cursor) || cursor.origin.anchor!=anchor ? NamedTuple[] : cursor.origin.pending
end

function revisit(d,index,c)
    trials=NamedTuple[]
    dropped=String[]
    for p in pending(index,d.anchor)
        if p.id in index.invalid
            push!(dropped,p.id)
            continue
        end
        eligible=filter(i->ink(d.frame,i)==p.prior,p.sites)
        isempty(eligible) && continue
        full=accepts(d,c,p.path)
        reduced=accepts(d,c,p.short)
        other=accepts(d,c,p.other)
        push!(trials,(;p.id,p.source,sites=eligible,p.prior,p.value,full,reduced,other,
            complete=length(eligible)==length(p.sites),removed=p.removed))
    end
    (;trials,dropped)
end

function study(d,c,b)
    q=query(d,c,b.answers;reference=true)
    q.status=="known" && q.value!=0 || return nothing
    prior,value=ends(q.value)
    all(i->ink(d.frame,i)==prior,b.sites) || return nothing
    reduced=deletion_proof(d,b.answers,q,true)
    other=deletion_proof(d,b.answers,q,false)
    (;q.path,prior,value,short=q.path[reduced.kept],other=q.path[other.kept],
        witnesses=reduced.witnesses,removed=setdiff(q.path,q.path[reduced.kept]))
end

screen(f)=content_hash(vec(f))
function freeze(d,index,obs,before,action;isolated=false)
    verify_prefix(d,obs,before)
    c=command(action)
    if isolated || !legal(c)
        return nothing
    end
    first(c) in obs.available_actions || error("Unissued menu port")
    reads=source_ids(d)
    isdisjoint(reads,index.invalid) || error("Withdrawn discovery prefix")
    cursor=get(index.owners,CURSOR,nothing)
    if !isnothing(cursor) && cursor.origin.anchor==d.anchor
        cursor.origin.event in reads || error("Future reader settlement")
    end
    rows=NamedTuple[]
    repairs=NamedTuple[]
    phases=NamedTuple[]
    paths=Vector{Guard}[]
    untouched=0
    for block in d.groups
        if all(iszero,block.answers)
            untouched+=length(block.sites)
            continue
        end
        (;q,created,withdrawn)=rebound_query(d,c,block,index.invalid)
        append!(repairs,created.repairs)
        push!(paths,q.path)
        prior=ink(d.frame,first(block.sites))
        all(i->ink(d.frame,i)==prior,block.sites) || error("Mixed precondition in a shared history")
        status=q.status=="known" && q.value!=0 && q.value÷256!=prior ? "inapplicable" : q.status
        if status=="known"
            conditions=joint_conditions(d,c,block.answers,q)
            if conditions.status in ("complete","factored")
                value=paint(q.value,prior)
            else
                status=conditions.status
                value=nothing
            end
        else
            conditions=nothing
            value=nothing
        end
        missing=Int[s.i for s in q.steps if isnothing(s.port)]
        conflict=isempty(missing) ? nothing : (last(q.steps).i,last(q.steps).j)
        projection=study(d,c,block)
        id=required_id(block.sites,0,prior,value)
        row=(;id,sites=block.sites,status,prior,value,path=q.path,support=q.active,
            causes=created.ids,conditions,conflict,projection)
        push!(rows,isempty(withdrawn) ? row : merge(row,(;withdrawn,)))
    end
    for r in phase_rows(d,c)
        push!(phases,(;r.id,r.phase,r.members,r.prior,r.value,r.sources))
    end
    status=isempty(d.samples) ? "no_samples" : "frozen"
    (;trials,dropped)=revisit(d,index,c)
    feedback=feedback_plan(d,index,c)
    body=(;version=VERSION,status,d.anchor,before,command=c,extent=size(d.frame),image=screen(d.frame),
        reads,rows,phases,repairs,trials,dropped,untouched,feedback,order=recovery_order(d,paths))
    region=phase_region(d,body,index.invalid)
    isnothing(region) || (body=merge(body,(;region,)))
    phase_projection=project_phases(d,body,index.invalid)
    isnothing(phase_projection) || (body=merge(body,(;phase_projection,)))
    phase_availability=availability_plan(d,index,body)
    isnothing(phase_availability) || (body=merge(body,(;phase_availability,)))
    (;body...,seal=semantic_hash(body))
end

function permissions(index,obs,before,action,plan)
    plan.version==VERSION && plan.before==before && plan.command==command(action) &&
        legal(plan.command) && first(plan.command) in obs.available_actions &&
        plan.extent==size(last(obs.frames)) && plan.image==screen(last(obs.frames)) &&
        allunique(plan.reads) && first(plan.reads)==plan.anchor && last(plan.reads)==before &&
        isdisjoint(plan.reads,index.invalid) &&
        all(r->isdisjoint(r.causes,index.invalid) && issubset(get(r,:withdrawn,()),index.invalid),plan.rows) &&
        all(p->p.id ∉ index.invalid,plan.trials) &&
        all(p->p.notice ∉ index.invalid,plan.feedback.process) &&
        all(p->isdisjoint((p.notice,p.revision),index.invalid),plan.feedback.use) &&
        (!hasproperty(plan,:region) || phase_permissions(plan,index.invalid)) &&
        projection_permissions(plan,index.invalid) &&
        availability_permissions(index,obs,plan) &&
        semantic_hash(Base.structdiff(plan,(;seal=nothing)))==plan.seal ||
        error("Changed, withdrawn or late generated reader")
    true
end

# A common observed operation permits a shared calculation only. Check the
# entire ordered transformation at every member before proposing a candidate.
function effects(delta)
    (;words)=changes(delta)
    width=size(delta.initial,2)
    pieces=Dict{Word,Vector{Int}}()
    omissions=NTuple{5,Int}[]
    for i in sort!(collect(keys(words)))
        word=words[i]
        push!(get!(Vector{Int},pieces,word),i)
        prior=first(word)[2]
        value=last(word)[3]
        for (phase,_,new) in word
            new!=prior && new!=value && push!(omissions,(point(width,i)...,phase,new,value))
        end
    end
    candidates=NamedTuple[]
    for (word,sites) in sort!(collect(pieces);by=x->first(last(x)))
        length(sites)>1 || continue
        members=point.(width,sites)
        bound=all(i->ink(delta.initial,i)==first(word)[2] && words[i]==word,sites)
        bound || error("Unbound operation member")
        trace=FinitePresentations.observed_path([words[i] for i in sites])
        push!(candidates,(;members,word,trace,control=false,identity=false))
    end
    (;candidates,omissions)
end

function uses!(uses,failures,plan,after)
    width=last(plan.extent)
    for r in plan.rows
        r.status=="known" || continue
        buckets=Dict{Int,Vector{Point}}()
        for i in r.sites
            actual=ink(last(after.frames),i)
            push!(get!(Vector{Point},buckets,actual),point(width,i))
        end
        for (actual,members) in sort!(collect(buckets);by=first)
            status=r.value==actual ? "supported" : "refuted"
            for id in (isempty(r.causes) ? (r.id,) : r.causes)
                push!(uses,(;id,expected=r.value,actual,status,members,phase=0))
            end
            if status=="refuted"
                push!(failures,(;id=r.id,expected=r.value,actual,members,scope="endpoint",
                    reason=length(buckets)>1 ? "split_members" : "conflicting_output"))
            end
        end
    end
    for r in plan.phases
        for p in r.members
            actual=r.phase<=length(after.frames) ? Int(after.frames[r.phase][p[2]+1,p[1]+1]) : nothing
            status=isnothing(actual) ? "unknown" : actual==r.value ? "supported" : "refuted"
            push!(uses,(;id=r.id,expected=r.value,actual,status,members=[p],phase=r.phase))
            status=="refuted" && push!(failures,(;id=r.id,expected=r.value,actual,members=[p],
                scope="phase",reason="conflicting_output"))
        end
    end
end

function close_trials!(index,plan,event,after,failures,received)
    closed=NamedTuple[]
    width=last(plan.extent)
    for t in plan.trials
        full=t.full ? t.value : t.prior
        reduced=t.reduced ? t.value : t.prior
        other=t.other ? t.value : t.prior
        actual=Int[ink(last(after.frames),i) for i in t.sites]
        broken=findall(v->v==full && v!=reduced,actual)
        if !isempty(broken)
            # Only the cross-context simplification lost its witness.
            # The full recipe and the original raw action remain available.
            scope=report_loss!(index,received,plan,t,t.sites[broken],event["event_id"])
            push!(failures,(;id=scope,expected=reduced,actual=full,
                members=point.(width,t.sites[broken]),scope="reduced",reason="lost_guard"))
        end
        push!(closed,(;t.id,t.source,t.sites,t.complete,full,reduced,other,actual,
            removed=t.removed,regressed=length(broken),
            improved=count(v->v!=full && v==reduced,actual)))
    end
    queue=NamedTuple[]
    seen=Dict(t.id=>t.sites for t in plan.trials)
    for p in pending(index,plan.anchor)
        p.id in index.invalid && continue
        sites=haskey(seen,p.id) ? setdiff(p.sites,seen[p.id]) : p.sites
        isempty(sites) || push!(queue,merge(p,(;sites,)))
    end
    for r in plan.rows
        p=r.projection
        isnothing(p) && continue
        all(i->ink(last(after.frames),i)==p.value,r.sites) || continue
        source=event["event_id"]
        id="generated-revisit/"*semantic_hash((source,r.sites,p))
        register_consumer!(index,id,(;kind=:generated_revisit,source,r.sites,p);
            reads=union(plan.reads,[source]))
        id in index.invalid || push!(queue,(;id,source,r.sites,p.path,p.short,p.other,p.prior,p.value,p.removed))
    end
    (;closed,queue)
end

function settle!(index,before,after,event,plan)
    prior=event["before_ref"]
    ref=event["event_id"]
    root=scoped_event_root(event)
    ref!=prior && after.action==event["action"] && ref ∉ plan.reads ||
        error("Unbound generated read settlement")
    permissions(index,before,prior,event["action"],plan)
    digest=semantic_hash((root,plan.seal,after.guid,after.state,after.levels_completed,
        after.full_reset,[(size(f),screen(f)) for f in after.frames]))
    cursor=get(index.owners,CURSOR,nothing)
    if !isnothing(cursor)
        previous=cursor.origin
        if previous.event==ref
            previous.digest==digest || error("Changed public receipt for generated read")
            return previous.result
        end
        previous.sequence<event["sequence"] || error("Out-of-order discovery receipt")
    end
    boundary=receipt_query_boundary(before,after).history
    active=boundary==:continuous && ref ∉ index.invalid
    status=active ? "settled" : boundary==:continuous ? "withdrawn" : string(boundary)
    repairs=NamedTuple[]
    uses=NamedTuple[]
    failures=NamedTuple[]
    received=NamedTuple[]
    omissions=NTuple{5,Int}[]
    candidates=NamedTuple[]
    closed=NamedTuple[]
    queue=NamedTuple[]
    if active
        delta=A.action_frame_diff(ref,prior,plan.command,last(before.frames),after.frames;
            menu=before.available_actions,progress=(before.levels_completed,after.levels_completed))
        (;omissions,candidates)=effects(delta)
        for r in plan.repairs
            old=get(index.owners,r.id,nothing)
            if isnothing(old)
                register_consumer!(index,r.id,(;kind=:generated_read,source=ref,read=r);reads=r.sources)
                push!(repairs,r)
            end
        end
        uses!(uses,failures,plan,after)
        (;closed,queue)=close_trials!(index,plan,event,after,failures,received)
    end
    followup=settle_feedback!(index,plan,received,after,ref,active)
    result=(;status,event=ref,source=plan.seal,repairs,uses,failures,omissions,candidates,feedback=followup.result,
        trials=closed,waiting=sum(p->length(p.sites),queue;init=0),dropped=plan.dropped)
    if hasproperty(plan,:region)
        region=phase_settlement!(index,plan,active ? delta : nothing,ref)
        result=merge(result,(;region,))
    end
    if hasproperty(plan,:phase_projection)
        phase_projection=projection_settlement!(index,plan,active ? after : nothing,ref)
        result=merge(result,(;phase_projection,))
    end
    availability=availability_settlement!(index,plan,active ? after : nothing,ref)
    isnothing(availability.result) || (result=merge(result,(;phase_availability=availability.result,)))
    cursor=(;kind=:generated_read_cursor,event=ref,sequence=event["sequence"],digest,
        anchor=plan.anchor,pending=queue,result,feedback=followup.queue)
    isempty(availability.queue) || (cursor=merge(cursor,(;availability=availability.queue,)))
    register_consumer!(index,CURSOR,cursor)
    result
end
