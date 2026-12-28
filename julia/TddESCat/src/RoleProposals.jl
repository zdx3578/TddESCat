# Every offer is a testable local service with its own group, target,
# program and evidence. Nothing in this file consumes a task or dispatches.
struct RoleOffer
    role::ObservedRole
    origin::Address
    basis::Symbol
    command::Command
    word::OffsetWord
    group::Int
    targets::Vector{Edit}
    positive::Vector{Int}
    negative::Vector{Int}
    experiment::Symbol
    priority::NTuple{7,Int}
end

mutable struct RoleOffers
    offers::Vector{RoleOffer}
    counts::Dict{Symbol,Int}
    deferred::Vector{NamedTuple}
    projection::Union{Nothing,NamedTuple}
    joint::Union{Nothing,NamedTuple}
    readings::Vector{NamedTuple}
end
RoleOffers()=RoleOffers(RoleOffer[],Dict(),NamedTuple[],nothing,nothing,NamedTuple[])

function count_offer!(plan,name,amount=1)
    plan.counts[name]=get(plan.counts,name,0)+amount
end

function defer_role!(plan,reason,pattern,origins)
    count_offer!(plan,reason)
    push!(plan.deferred,(;reason,pattern,origins))
end

function anchored_roles(worker,index,frame,plan,bind)
    bindings=observed_bindings(index)
    counts=zeros(Int,256)
    for value in frame
        counts[1+Int(value)]+=1
    end
    patterns=RolePattern[]
    for template in sort!(collect(keys(bindings)))
        count_offer!(plan,:definitions)
        all(t->counts[1+t[3]]>0,template) || (count_offer!(plan,:absent_value);continue)
        push!(patterns,template)
    end
    fixed_sites=[sort!(collect(keys(bindings[p]))) for p in patterns]
    reads=bind(worker,patterns,frame;fixed=fixed_sites)
    jobs=NamedTuple[]
    for (pattern,info,origins) in zip(patterns,reads,fixed_sites)
        count_offer!(plan,:tested_members,info.checked)
        count_offer!(plan,:anchor_postings,info.seeds)
        count_offer!(plan,:possible_origins,length(info.origins))
        if isempty(info.origins)
            count_offer!(plan,:occluded)
            continue
        end
        count_offer!(plan,:postings_visited,info.visited)
        count_offer!(plan,:postings_saved,info.seeds-info.visited)
        # Fixed sites and translations have distinct domains. An ambiguous
        # translation is not resolved by picking one extreme of the picture.
        fixed=intersect(origins,info.origins)
        if length(info.origins)>1
            if length(fixed)<length(info.origins)
                defer_role!(plan,:ambiguous,pattern,setdiff(info.origins,fixed))
            end
            isempty(fixed) && continue
        end
        locations=isempty(fixed) ? info.origins : fixed
        basis=isempty(fixed) ? :translated : :fixed
        push!(jobs,(;pattern,origins,basis,locations))
    end
    jobs
end

# Re-evaluate against the current binding and menu, without using the
# proposal's cache, sample count, chosen opponent, or list of witnesses.
function review_role_evidence(worker,role,group,command,origin,previous,frame,menu)
    prior=last.(role.pattern)
    rows=NTuple{5,Int}[]
    for (i,e) in pairs(role.examples)
        c=role.proof.classes[i]
        c in role.conflict && continue
        a,x,y=e.command
        a in menu || continue
        e.answer==role.examples[first(role.support[c])].answer || error("nonconstant observed action")
        if e.answer==prior
            alt=a==6 ? (a,x+origin[1]-e.origin[1],y+origin[2]-e.origin[2]) : e.command
            a==6 && !checkbounds(Bool,frame,alt[3]+1,alt[2]+1) && continue
            key=role_key(role.axes,alt,origin,role.offsets[i],previous,relative_read(role.reader,alt,origin))
            rebound=get(role.classes,key,0)
            if rebound==c && !agreement_on_role(role,origin,alt,role.offsets[i],previous,prior)
                rebound=0
            end
            push!(rows,(i,c,a,rebound,Int(alt==command)))
        elseif c==group
            push!(rows,(i,c,a,-1,0))
        end
    end
    isempty(rows) && error("Missing role witnesses")
    raw=IOBuffer()
    println(raw,length(rows))
    println(raw,group,' ',command[1])
    println(raw,join(Iterators.flatten(rows),' '))
    result=action_exchange(worker,raw,"role_witnesses")
    count=first(result)
    1<=count<length(result)-1 || error("Incomplete native role contrast")
    result[2:1+count],result[2+count:end]
end

const ROLE_DECISIONS=(:preimages,:outside,:unresolved,:no_opponent,:unknown_reading,
    :competing_readings,:unknown_and_competing,:same_control,:unsupported_command)

function role_witness_pool(fields,at,n)
    m=fields[at]; at+=1
    0<=m<=n && at+m<=length(fields)+1 || error("Unbound intervention witnesses")
    rows=fields[at:at+m-1]
    issorted(rows) && allunique(rows) && all(i->1<=i<=n,rows) || error("Invalid intervention witnesses")
    rows,at+m
end

# A row number is meaningful only under the sorted job, binding and
# frozen event list. Do not persist another copy of the input images.
function blocked_role_pairs(table,fields)
    n=length(table.examples)
    length(fields)>=3 && isodd(length(fields)) && fields[1]==-3 || error("Truncated blocked role")
    pairs=Tuple{Int,Int}[]
    for k in 2:2:length(fields)
        i,j=fields[k],fields[k+1]
        1<=i<j<=n || error("Unknown blocked role row")
        a,b=table.examples[i],table.examples[j]
        a.origin==b.origin && a.previous==b.previous && a.command[1]==b.command[1] &&
            a.answer!=b.answer || error("Unbound blocked role")
        if a.command!=b.command
            # A displaced click may yield the same complete signed word.
            function nearest(e)
                point=role_query(e)[3:4]
                distances=[point .- site for site in role_geometry(table.pattern)]
                minimum_cost=minimum(d->sum(abs,d),distances)
                sort!(filter!(d->sum(abs,d)==minimum_cost,distances))
            end
            a.command[1]==6 && nearest(a)==nearest(b) || error("Displaced blocked role")
        end
        push!(pairs,(i,j))
    end
    issorted(pairs) && allunique(first.(pairs)) || error("Repeated blocked role")
    pairs
end

function competing_cuts(role,fields,at)
    extra=Tuple{Int,Int}[]
    if isempty(role.scope_deletions)
        for key in Iterators.drop(role.alternatives,1), name in key
            at+1<=length(fields) || error("Missing competing role witness")
            i,j=fields[at],fields[at+1]
            at+=2
            1<=i<j<=length(role.examples) && role.labels[i]!=role.labels[j] ||
                error("Unknown competing role witness")
            function projected(row)
                e=role.examples[row]
                role_key(key,e.command,e.origin,role.offsets[row],e.previous,
                    relative_read(role.reader,e.command,e.origin))
            end
            left,right=projected(i),projected(j)
            all(k->(left[k]!=right[k])==(key[k]==name),eachindex(key)) ||
                error("Inconsistent competing role witness")
            push!(extra,(i,j))
        end
    end
    at==length(fields)+1 || error("Trailing competing role witness")
    extra
end

function bound_role_offers!(worker,plan,pending,index,job,table,fields,previous,frame,menu,attempts,slot)
    n=fields[1]
    if n==-3
        pairs=blocked_role_pairs(table,fields)
        push!(plan.readings,(;slot,status="blocked",pairs))
        count_offer!(plan,:no_action_read)
        return
    elseif n<=0
        n in (-2,-1,0) && length(fields)==1 || error("Unknown role rejection")
        n==0 && push!(plan.readings,(;slot,status="no_action_axis"))
        count_offer!(plan,n==-2 ? :unsupported_translation : n==-1 ? :no_contrast : :no_action_read)
        return
    end
    n+1+length(ROLE_DECISIONS)<length(fields) || error("Missing inverse")
    fit=checked_role_plan(fields[2:n+1],table,true)
    role=materialize_role(worker,table,fit)
    count_offer!(plan,:fits)
    isnothing(role.reader) || count_offer!(plan,:reader_solutions,length(role.reader.proof.policies))
    :generated in role.axes && count_offer!(plan,:reader_uses)
    count_offer!(plan,:disputed_rows,role.unresolved)
    at=n+2
    stats=fields[at:at+length(ROLE_DECISIONS)-1]
    at+=length(stats)
    all(>=(0),stats) && stats[3]==sum(stats[5:7])+stats[9] && stats[8]<=stats[6]+stats[7] ||
        error("Incomplete intervention accounting")
    for (name,value) in zip(ROLE_DECISIONS,stats)
        value==0 || count_offer!(plan,name,value)
    end
    m=fields[at]; at+=1
    0<=m<=length(role.examples) || error("Invalid action classes")
    pools=Vector{Int}[]
    for _ in 1:m
        rows,at=role_witness_pool(fields,at,length(role.examples))
        isempty(rows) && error("Unwitnessed command")
        push!(pools,rows)
    end
    start=length(pending)
    for origin in job.locations
        negative,at=role_witness_pool(fields,at,length(role.examples))
        count=fields[at]; at+=1
        0<=count<=stats[1] && at+5count<=length(fields)+1 &&
            (count==0 || !isempty(negative)) || error("Missing operational rivals")
        for _ in 1:count
            i,x,y,group,pool=fields[at:at+4]; at+=5
            1<=i<=length(role.examples) && 1<=pool<=length(pools) || error("Foreign intervention")
            a=role.examples[i].command[1]
            command=a==6 ? (a,x+origin[1],y+origin[2]) : (a,x,y)
            word=role.offsets[i]
            a in menu && (a==6 ? checkbounds(Bool,frame,command[3]+1,command[2]+1) &&
                verify_offset(word,role_geometry(role.pattern),(x,y)) : x==y==-1) ||
                error("Native inverse escaped its binding")
            role_offer!(pending,index,role,origin,job.basis,command,word,previous,attempts,group,pools[pool],negative)
        end
    end
    extra=competing_cuts(role,fields,at)
    push!(plan.readings,(;slot,status="fitted",extra,unknown=stats[5],conflict=stats[6],both=stats[7]))
    length(pending)-start==stats[1]-sum(stats[2:4]) ||
        error("Lost inverse command")
end

function role_offer!(pending,index,role,origin,basis,command,word,previous,attempts,group,positive,negative)
    predicted=role_result(role,origin,command,word,previous)
    !isnothing(predicted) && !isempty(predicted.targets) && predicted.group==group &&
        all(i->role.proof.classes[i]==group && role.examples[i].command[1]==command[1],positive) ||
        error("Unwitnessed role offer")
    ids=unique(role.examples[i].id for i in positive)
    contexts=unique(index.records[i].change.before for i in ids)
    bindings=unique(role.examples[i].origin for i in positive)
    # Even many hits in one stream are only local evidence. The distinction
    # is used to order experiments, never to grant lasting causal credit.
    targets=role_goals(role,origin,predicted)
    inverses=0
    if previous>0
        last_record=last(index.records)
        inverses=count(targets) do (sx,sy,old,value)
            last_record.prior[sy+1,sx+1]==value && get(last_record.net,(sx,sy),1)==(old==value ? 1 : 2+256value+old)
        end
    end
    push!(pending,(;role,origin,basis,command,word,predicted.group,targets,positive,negative,
        tries=get(attempts,command,0),contexts=length(contexts),bindings=length(bindings),inverses))
end

function rank_role_offers!(plan,worker,admissible)
    isempty(admissible) && return
    raw=IOBuffer()
    println(raw,length(admissible))
    for o in admissible
        println(raw,join((o.tries,o.contexts,o.bindings,o.inverses,length(o.targets),o.command...,o.origin...),' '))
    end
    fields=action_exchange(worker,raw,"trial_order")
    n=length(admissible)
    length(fields)==8n && isperm(fields[1:8:end]) || error("Native order lost an operational offer")
    isnothing(plan.joint) || append!(plan.joint.rank,fields[1:8:end])
    for i in 1:8:length(fields)
        p=admissible[fields[i]]
        priority=ntuple(j->fields[i+j],7)
        all(j->priority[j] in (0,1),1:4) &&
            priority[5:7]==(p.contexts,length(p.targets),-p.tries) || error("Invalid native trial weight")
        experiment=priority[2]==1 ? :local_repeat : :probe
        push!(plan.offers,RoleOffer(p.role,p.origin,p.basis,p.command,p.word,p.group,
            p.targets,copy(p.positive),copy(p.negative),experiment,priority))
    end
end

function review_projections(worker,jobs,pending)
    # Restrict the equality diagram before transmission. Commands with a
    # single writer and sites without overlap cannot have two answers.
    commands=Dict{Command,Int}()
    for offer in pending
        commands[offer.command]=get(commands,offer.command,0)+1
    end
    writes=Dict{Tuple{Command,Address},Vector{NTuple{3,Int}}}()
    for (i,o) in pairs(pending)
        commands[o.command]>1 || continue
        for (j,(x,y,_,value)) in pairs(o.targets)
            push!(get!(Vector{NTuple{3,Int}},writes,(o.command,(x,y))),(i,value,j))
        end
    end
    shared=filter(v->length(v)>1,collect(values(writes)))
    input=IOBuffer()
    println(input,length(jobs))
    println(input,length(pending),' ',sum(length,shared;init=0))
    for job in jobs
        print(input,length(job.pattern),' ')
    end
    println(input)
    for (key,rows) in pairs(shared), (i,v,_) in rows
        print(input,key,' ',i,' ',v,' ')
    end
    println(input)
    result=action_exchange(worker,input,"projection_review")
    disputed=result[2:end]
    1<=first(result)<=length(jobs) && issorted(disputed) && allunique(disputed) &&
        all(in(eachindex(shared)),disputed) || error("Invalid projection review")
    blocked=Dict{Int,BitSet}()
    for k in disputed, (i,_,j) in shared[k]
        push!(get!(BitSet,blocked,i),j)
    end
    return (;job=first(result),conflicts=sort!(collect(keys(blocked))),blocked)
end

# Every row below names a real supplier occurrence. Even equal commands
# remain separate authorization attempts. Columns can be shared only
# while computing the pure finite inverse image.
function joint_role_image!(plan,worker,pending,blocked)
    isempty(pending) && return
    scopes=Dict{Vector{NTuple{3,Int}},Int}()
    groups=Vector{Int}[]
    for (i,o) in pairs(pending)
        shape=NTuple{3,Int}[e[1:3] for e in o.targets]
        k=get!(scopes,shape) do
            push!(groups,Int[])
            length(groups)
        end
        push!(groups[k],i)
    end
    physical=Dict{Vector{Vector{Int}},NamedTuple}()
    keep=falses(length(pending))
    proofs=NamedTuple[]
    for group in groups
        demands=Dict{Vector{Int},Int}()
        terms=Vector{Int}[]
        voters=Vector{Int}[]
        rivals=Set{Command}()
        for i in group
            o=pending[i]
            target=last.(o.targets)
            slot=get!(demands,target) do
                push!(terms,target)
                push!(voters,Int[])
                length(terms)
            end
            push!(voters[slot],i)
            if hasproperty(o,:negative)
                for j in o.negative
                    push!(rivals,role_opponent(o,j))
                end
            end
        end
        prior=Int[e[3] for e in pending[first(group)].targets]
        holds=sort!(collect(rivals))
        active=trues(length(group)+length(holds))
        for (wanted,owners) in zip(terms,voters)
            answers=Vector{Int}[]
            for i in group
                # A known contradictory write also defeats a required
                # hold. Neither a missing edit nor a different supplier
                # can stand in for a known, supported member.
                sites=get(blocked,i,nothing)
                push!(answers,Int[(!isnothing(sites) && j in sites) || e[4]!=wanted[j] ? -1 : 1
                                  for (j,e) in pairs(pending[i].targets)])
            end
            hold=Int[v==w ? 1 : -1 for (v,w) in zip(prior,wanted)]
            append!(answers,fill(hold,length(holds)))
            proof=goal_fiber(active,answers;worker,resolve=physical)
            for row in proof.selected
                row<=length(group) && group[row] in owners || error("Borrowed joint goal")
                keep[group[row]]=true
            end
            push!(proofs,(;anchor=first(owners),proof.selected,proof.unknown,proof.core))
            count_offer!(plan,:joint_commands,length(answers))
            count_offer!(plan,:joint_members,length(wanted))
            count_offer!(plan,:joint_columns,maximum(proof.binding))
            isempty(proof.core) || count_offer!(plan,:joint_conflicts)
            isempty(proof.unknown) || count_offer!(plan,:joint_unknown,length(proof.unknown))
        end
    end
    count_offer!(plan,:joint_uses,length(proofs))
    count_offer!(plan,:joint_computations,length(physical))
    rejected=findall(!,keep)
    for i in rejected
        o=pending[i]
        defer_role!(plan,:incompatible,o.role.pattern,[o.origin])
    end
    plan.joint=(;proofs,retained=findall(keep),rejected,excluded=pending[rejected],rank=Int[])
    deleteat!(pending,rejected)
end

# A click can have two sufficient readings on exactly the same original
# rows. The directed offsets predict a change. A contact reading can refute
# that *binary* part of the prediction, never certify the resulting colours.
# Build the image once per fitted table, including disputed geometry and
# exposures. A conflicting, unobserved or non-click fibre grants no veto.
function contact_image(worker,index,role)
    ids=Int[]
    colors=Int[]
    actions=Bool[]
    anchors=Dict{Int,Int}()
    seen=Set{Tuple{Int,Bool}}()
    for (i,e) in pairs(role.examples)
        a,x,y=e.command
        a==6 || continue
        source=index.records[e.id]
        source.change.command==e.command || error("Unbound click source")
        value=Int(source.prior[y+1,x+1])
        changed=any(j->role.pattern[j][3]!=e.answer[j],eachindex(role.pattern))
        # Equal (reading, effect) pairs have one equation, even on many
        # bindings. Keep the first raw row of *each* side of a conflict.
        pair=(value,changed)
        pair in seen && continue
        push!(seen,pair)
        push!(ids,i)
        push!(colors,value)
        push!(actions,changed)
        get!(anchors,value,length(ids))
    end
    isempty(ids) && error("No click source for a pointer proposal")
    # Keep the original indices for retraction, even when the numeric
    # partition and the two answer classes were already solved elsewhere.
    labels=unique(actions)
    proof=quotient_factor!(worker,[quotient_codes(colors)],quotient_codes(actions))
    (;ids,anchors,proof,labels)
end

function contact_reviews!(worker,index,frame,pending,blocked)
    images=IdDict{Any,NamedTuple}()
    rows=NamedTuple[]
    holds=Set{Tuple{Command,Address}}()
    for (slot,offer) in pairs(pending)
        a,x,y=offer.command
        a==6 || continue
        image=get!(images,offer.role.examples) do
            contact_image(worker,index,offer.role)
        end
        color=Int(frame[y+1,x+1])
        k=get(image.anchors,color,0)
        conflict=image.proof.witness
        if conflict!=(0,0)
            status=k==0 ? :split_unknown : :split
            witness=(image.ids[conflict[1]],image.ids[conflict[2]])
        elseif k==0
            status=:unknown
            witness=(0,0)
        else
            status=image.labels[image.proof.table[image.proof.classes[k]]] ? :change : :hold
            witness=(image.ids[k],0)
            if status===:hold
                for e in offer.targets
                    push!(holds,(offer.command,e[1:2]))
                end
            end
        end
        push!(rows,(;slot,color,status,witness))
    end
    # Every writer of a changed site must respect the competing whole
    # hold. Leave existing contradictions and obligations intact.
    if !isempty(holds)
        for (slot,offer) in pairs(pending), (j,e) in pairs(offer.targets)
            e[3]!=e[4] && (offer.command,e[1:2]) in holds || continue
            push!(get!(BitSet,blocked,slot),j)
        end
    end
    rows
end

function apply_projection_review!(worker,work,plan,jobs,pending;index=nothing,frame=nothing)
    isempty(jobs) && return
    review=review_projections(worker,jobs,pending)
    next=jobs[review.job]
    work.expected=(next.pattern,first(next.origins))
    contacts=isnothing(index) ? nothing : contact_reviews!(worker,index,frame,pending,review.blocked)
    joint_role_image!(plan,worker,pending,review.blocked)
    if !isnothing(contacts) && !isnothing(plan.joint)
        plan.joint=merge(plan.joint,(;contacts))
        count_offer!(plan,:contact_uses,length(contacts))
    end
end

# A translation is a question about this site, never a new structural
# anchor. Re-read its past public responses too. Even a perfect match at
# the destination may have had a second possible location in an old frame.
# Only the unique pre-action matches can answer the transferred question.
function translated_examples!(worker,index,work,jobs,structural)
    pending=Dict{Int,Vector{Tuple{BoundRole,RoleExample}}}()
    anchors=Dict{BoundRole,Vector{Address}}()
    matched=retained=covered=0
    for (job,base) in zip(jobs,structural)
        job.basis===:translated || continue
        origin=only(job.locations)
        origin in job.origins && error("Translation already has structural support")
        key=(job.pattern,origin)
        anchors[key]=job.origins
        raw=projection_examples!(work,index,job.pattern,[origin])
        previous=get(index.work.translations,key,nothing)
        through=isnothing(previous) ? 0 : index.work.scopes[key].through
        accepted=isnothing(previous) ? RoleExample[] : copy(previous)
        work.translations[key]=accepted
        matched+=length(raw)
        # A fixed match already proves non-uniqueness. Do not send its
        # pixels or expand another posting list to find a second site.
        witnessed=isempty(raw) ? BitSet() : BitSet(e.id for e in base)
        for example in raw
            if example.id<=through
                retained+=1
            elseif example.id in witnessed
                covered+=1
            else
                push!(get!(Vector{Tuple{BoundRole,RoleExample}},pending,example.id),(key,example))
            end
        end
    end
    isempty(work.translations) && return nothing
    # One public image per batch, all requesting patterns on that image.
    # The native search stops at the second match. No answer enters it.
    for id in sort!(collect(keys(pending)))
        rows=pending[id]
        patterns=RolePattern[first(key) for (key,_) in rows]
        fixed=[anchors[key] for (key,_) in rows]
        answers=rebind_roles(worker,patterns,index.records[id].prior;fixed)
        length(rows)==length(answers) || error("Missing historical binding")
        for ((key,example),reply) in zip(rows,answers)
            isempty(reply.origins) && error("Lost historical member")
            length(reply.origins)==1 && only(reply.origins)==example.origin || continue
            push!(work.translations[key],example)
        end
    end
    accepted=sum(length,values(work.translations))
    (;matched,retained,covered,accepted,ambiguous=matched-accepted,frames=length(pending))
end

function projected_role_rows(work,index,job,examples)
    # The exposure is deliberately absent from the membership proof and
    # fixed-location authority. It contributes only actual response rows.
    exposure=nothing
    if job.basis===:translated
        exposure=only(job.locations)
        extra=work.translations[(job.pattern,exposure)]
        if !isempty(extra)
            append!(examples,extra)
            sort!(examples;by=e->(e.id,e.origin))
        end
    end
    role_rows(job.pattern,job.origins,examples,length(index.records);exposure)
end

# This is an ordinary-menu operation. A caller considering an already
# restricted continuation must not expand it with the result.
function propose_roles(worker,index,frame,menu,attempts;previous=0,bind=rebind_roles)
    plan=RoleOffers()
    pending=NamedTuple[]
    isempty(index.records) && return plan
    count_offer!(plan,:scope_rows,length(index.records))
    work=ProjectionWork()
    jobs=anchored_roles(worker,index,frame,plan,bind)
    structural=[projection_examples!(work,index,job.pattern,job.origins) for job in jobs]
    translations=translated_examples!(worker,index,work,jobs,structural)
    if !isempty(jobs)
        tables=map(jobs,structural) do job,examples
            table=projected_role_rows(work,index,job,examples)
            count_offer!(plan,:bound_examples,length(table.examples))
            table
        end
        response=bound_role_request(worker,tables,jobs,frame,menu,previous)
        at=1
        for (slot,(job,table)) in enumerate(zip(jobs,tables))
            n=response[at]
            n>0 && at+n<=length(response) || error("Truncated member response")
            bound_role_offers!(worker,plan,pending,index,job,table,response[at+1:at+n],previous,frame,menu,attempts,slot)
            at+=n+1
        end
        at==length(response)+1 || error("Trailing member responses")
    end
    apply_projection_review!(worker,work,plan,jobs,pending;index,frame)
    plan.projection=projection_diagnosis(index.work,work)
    haskey(index.counters,:multi_window) && (plan.projection=merge(plan.projection,(version=2,)))
    isnothing(translations) || (plan.projection=merge(plan.projection,(;translations)))
    index.work=work
    rank_role_offers!(plan,worker,pending)
    count_offer!(plan,:offered,length(plan.offers))
    count_offer!(plan,:commands,length(unique(o.command for o in plan.offers)))
    plan
end

function propose_roles(memory,frame,menu,attempts)
    learning=memory.quotient
    isnothing(learning) && return RoleOffers()
    previous=isnothing(memory.previous) ? 0 : memory.previous.command[1]
    propose_roles(learning.worker,learning.responses,frame,menu,attempts;previous)
end

function role_opponent(offer,i)
    e=offer.role.examples[i]
    a,x,y=e.command
    a==6 ? (a,x+offer.origin[1]-e.origin[1],y+offer.origin[2]-e.origin[2]) : e.command
end

# Validate the identity and the complete current binding, then expose
# only the original settled predecessors for independent settlement.
function role_dependencies(index,offer)
    role=offer.role
    length(index.records)==role.frontier || error("stale response frontier")
    ids=sort!(unique(x.id for x in role.examples))
    sort!(unique!(reduce(vcat,(index.records[i].dependencies for i in ids);init=String[])))
end
