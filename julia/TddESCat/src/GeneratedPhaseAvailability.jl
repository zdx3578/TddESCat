# A missing paid use is a request for a different observation. Its value
# is whether that window can be read. It never supplies a colour, changes
# an existing phase, selects a command or certifies object identity.
availability_id(role,body)="generated-availability/"*role*"/"*semantic_hash(body)
availability_item(role,body)=merge(body,(;id=availability_id(role,body)))
availability_body(row)=Base.structdiff(row,(;id=nothing))

function availability_queue(index,anchor)
    entry=get(index.owners,CURSOR,nothing)
    isnothing(entry) || entry.origin.anchor!=anchor ? NamedTuple[] :
        get(entry.origin,:availability,NamedTuple[])
end

function missing_notice(plan,r,ref)
    sites=Int[site(last(plan.extent),x,y) for (x,y) in r.members]
    r.phase>1 && !isempty(sites) && issorted(sites) && allunique(sites) &&
        !isempty(r.sources) && issubset(r.sources,plan.reads) &&
        r.id==required_id(sites,r.phase,r.prior,r.value) || error("Unbound missing phase use")
    availability_item("notice",(;issuer=r.id,origin=plan.seal,source=ref,loss=ref,plan.command,
        sites,r.phase,r.prior,r.value,generation=1,parent=nothing,failure=nothing))
end

function repeat_notice(r,ref,failure)
    body=merge(availability_body(r),(;loss=ref,generation=r.generation+1,parent=r.id,failure))
    availability_item("notice",body)
end

function availability_prefix(d,queue)
    isempty(queue) && return
    events=Dict(s.event=>s for s in d.samples)
    for r in queue
        source=get(events,r.source,nothing)
        !isnothing(source) && haskey(events,r.loss) && source.command==r.command && source.phases<r.phase &&
            !isempty(r.sites) && issorted(r.sites) && allunique(r.sites) &&
            all(i->ink(source.frame,i)==r.prior,r.sites) &&
            r.issuer==required_id(r.sites,r.phase,r.prior,r.value) &&
            r.id==availability_id("notice",availability_body(r)) || error("Unpaid availability request")
    end
end

# Remove unnecessary inputs from the selected path. A masked port proves
# no separation. Retain a conflicting, actually measured row per input.
function availability_key(d,answers,q)
    bad=findall(!=(q.value),answers)
    contrasts=BitSet[]
    for i in bad
        hit=BitSet()
        for (k,g) in pairs(q.path)
            v=column(d,get_port(g))[i]
            v!=OMIT && v!=last(g) && push!(hit,k)
        end
        isempty(hit) && return (;key=Int[],witnesses=Point[],gap=i)
        push!(contrasts,hit)
    end
    kept=BitSet(eachindex(q.path))
    for k in reverse(eachindex(q.path))
        delete!(kept,k)
        any(edge->isdisjoint(kept,edge),contrasts) && push!(kept,k)
    end
    key=collect(kept)
    rows=Int[findfirst(edge->k in edge && count(in(kept),edge)==1,contrasts) for k in key]
    witnesses=Point[(k,bad[i]) for (k,i) in zip(key,rows)]
    # Only the irredundancy witnesses enter the native product. Their
    # positions in the original history remain the binding, never a feature.
    cols=[Int[1;[Int(k ∉ contrasts[i]) for i in rows]] for k in key]
    choices=[Set([q.value]);[Set([answers[bad[i]]]) for i in rows]]
    names=String[d.samples[first(q.active)].event;[d.samples[bad[i]].event for i in rows]]
    proof=joint_reads(cols,choices,names;limit=length(key)+1)
    proof.status=="complete" && proof.minimal==[collect(eachindex(key))] ||
        error("No native witness for availability condition")
    (;key,witnesses,gap=nothing)
end

availability_basis(plan)=semantic_hash((plan.before,plan.command,plan.reads))
function availability_program(d,plan,phase)
    labels=Int[s.phases>=phase for s in d.samples]
    minimum(labels)==0 && maximum(labels)==1 || error("Missing historical phase contrast")
    q=query(d,plan.command,labels)
    status=q.status
    value=nothing
    key=Int[]
    witnesses=Point[]
    gap=nothing
    conflict=nothing
    if status=="known"
        (;key,witnesses,gap)=availability_key(d,labels,q)
        if isnothing(gap)
            # Execute only the irredundant projection. No historical gap
            # becomes a negative and no unmeasured label reaches the caller.
            guards=q.path[key]
            accepts(d,plan.command,guards) || error("Changed current availability input")
            values=Set(labels[i] for i in eachindex(labels) if all(g->observed(d,i,g),guards))
            length(values)==1 && only(values)==q.value || error("Ambiguous availability program")
            value=only(values)==1
        else
            status="missing_read"
        end
    elseif status in ("inseparable","missing_read")
        conflict=(last(q.steps).i,last(q.steps).j)
    end
    availability_item("program",(;basis=availability_basis(plan),phase,status,value,q.path,
        q.active,key,witnesses,conflict,gap))
end

# One program per eligible time. Earlier complete claims and every partial
# overlap retain the whole original role. No unclaimed subset is extracted.
function availability_offer(make,frame,plan,queue,invalid)
    isempty(queue) && return nothing
    isdisjoint(invalid,plan.reads) || error("Withdrawn availability history")
    programs=NamedTuple[]
    indices=Dict{Int,Int}()
    trials=NamedTuple[]
    occupied=Set{Point}((r.phase,site(size(frame,2),x,y)) for r in plan.phases for (x,y) in r.members)
    assigned=Set{Point}()
    seen=Set{String}()
    for r in queue
        r.id ∉ seen || error("Duplicate availability notice")
        push!(seen,r.id)
        program=covered=0
        if !isdisjoint(invalid,(r.id,r.issuer,r.origin,r.parent))
            mode="withdrawn"
        elseif r.command!=plan.command || any(i->ink(frame,i)!=r.prior,r.sites)
            continue
        elseif hasproperty(plan,:region)
            mode="region"
        elseif (covered=count(i->(r.phase,i) in occupied,r.sites))>0
            mode=covered==length(r.sites) ? "existing" : "partial"
        elseif any(i->(r.phase,i) in assigned,r.sites)
            mode="overlap"
        else
            union!(assigned,((r.phase,i) for i in r.sites))
            program=get!(indices,r.phase) do
                push!(programs,make(r.phase,length(programs)+1))
                length(programs)
            end
            p=programs[program]
            mode=p.id in invalid ? "withdrawn" : isnothing(p.value) ? "unanswered" : p.value ? "read" : "defer"
        end
        push!(trials,(;notice=r.id,r.phase,mode,program,covered))
    end
    isempty(trials) && return nothing
    basis=semantic_hash((plan.before,plan.command,plan.reads,plan.phases))
    offer=availability_item("issue",(;version=1,control=false,programs,trials,basis))
    offer.id ∉ invalid || error("Withdrawn availability issue")
    offer
end

function availability_plan(d,index,plan)
    queue=availability_queue(index,plan.anchor)
    availability_prefix(d,queue)
    availability_offer(d.frame,plan,queue,index.invalid) do phase,_
        availability_program(d,plan,phase)
    end
end

function availability_permissions(index,obs,plan)
    # A confirmed re-delivery is checked against the old signed digest in
    # settle!; its pending list has already advanced to the next prefix.
    cursor=get(index.owners,CURSOR,nothing)
    !isnothing(cursor) && hasproperty(cursor.origin,:result) && cursor.origin.result.source==plan.seal && return true
    queue=availability_queue(index,plan.anchor)
    expected=get(plan,:phase_availability,nothing)
    isempty(queue) && return !hasproperty(plan,:phase_availability)
    all(r->r.id in index.invalid || (haskey(index.owners,r.id) &&
        index.owners[r.id].origin.notice==r && r.id==availability_id("notice",availability_body(r))),queue) ||
        error("Detached availability notice")
    current=availability_offer(last(obs.frames),plan,queue,index.invalid) do phase,k
        !isnothing(expected) && k<=length(expected.programs) || error("Missing availability program")
        p=expected.programs[k]
        n=length(plan.reads)-1
        p.id==availability_id("program",availability_body(p)) && p.basis==availability_basis(plan) &&
            p.phase==phase && p.phase>1 && (p.status=="known")==!isnothing(p.value) &&
            all(i->1<=i<=n,p.active) && allunique(p.active) &&
            all(g->0<=first(g)<n && (first(g)>0 || g[2]>=0) && last(g)!=OMIT,p.path) &&
            all(i->1<=i<=length(p.path),p.key) && issorted(p.key) && allunique(p.key) &&
            p.key==first.(p.witnesses) && all(w->1<=last(w)<=n && last(w) ∉ p.active,p.witnesses) &&
            (isnothing(p.value) || (p.value isa Bool && !isempty(p.active) && !isempty(p.key))) ||
            error("Changed availability program")
        p
    end
    current==expected && (!isnothing(current) || !hasproperty(plan,:phase_availability))
end

function availability_settlement!(index,plan,after,ref)
    active=!isnothing(after)
    waiting=availability_queue(index,plan.anchor)
    offer=get(plan,:phase_availability,nothing)
    if isempty(waiting) && isnothing(offer) && (!active || all(r->r.phase<=length(after.frames),plan.phases))
        return (;result=nothing,queue=waiting)
    end
    trials=isnothing(offer) ? Dict{String,NamedTuple}() : Dict(t.notice=>t for t in offer.trials)
    received=NamedTuple[]
    uses=NamedTuple[]
    dropped=String[]
    retired=String[]
    queue=NamedTuple[]
    if active && !isnothing(offer)
        for p in offer.programs
            p.id in index.invalid && continue
            register_consumer!(index,p.id,(;kind=:generated_availability,p,plan.before,plan.command,
                source=ref,control=false);reads=String[plan.reads;ref])
        end
    end
    for r in waiting
        t=get(trials,r.id,nothing)
        if isnothing(t)
            active ? push!(queue,r) : push!(dropped,r.id)
            continue
        end
        mode=t.mode
        asked=mode in ("read","defer")
        present=active && asked ? r.phase<=length(after.frames) : nothing
        colours=nothing
        agreed=disagreed=missed=0
        if !active
            status="boundary"
        elseif !asked
            status=mode
        else
            status=(mode=="read")==present ? "supported" : "refuted"
            if present && mode=="read"
                colours=Int[ink(after.frames[r.phase],i) for i in r.sites]
                agreed=count(==(r.value),colours)
                disagreed=length(colours)-agreed
            elseif present
                missed=length(r.sites)
            end
            if status=="refuted"
                failure=offer.programs[t.program].id
                failure in retired || push!(retired,failure)
                new=repeat_notice(r,ref,failure)
                register_consumer!(index,new.id,(;kind=:generated_observation_notice,notice=new);
                    reads=String[r.id;offer.id;plan.reads;ref])
                push!(received,new)
            end
        end
        use=availability_item("use",(;notice=r.id,issue=offer.id,event=ref,mode,status,
            present,colours,agreed,disagreed,missed))
        if active && asked
            register_consumer!(index,use.id,(;kind=:generated_observation_use,use,control=false);
                reads=[r.id,offer.programs[t.program].id,offer.id,ref])
        end
        push!(uses,use)
    end
    isempty(retired) || invalidate_dependents!(index,retired)
    if active
        for row in plan.phases
            row.phase>length(after.frames) && isdisjoint(index.invalid,(row.id,plan.seal)) || continue
            notice=missing_notice(plan,row,ref)
            notice.id in index.invalid && continue
            register_consumer!(index,notice.id,(;kind=:generated_observation_notice,notice);
                reads=String[plan.reads;ref;row.id;plan.seal])
            push!(received,notice)
        end
    end
    append!(queue,received)
    result=isempty(uses) && isempty(received) && isempty(dropped) ? nothing :
        (;received,uses,retired,dropped,waiting=length(queue))
    (;result,queue)
end
