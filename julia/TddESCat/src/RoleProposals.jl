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
end
RoleOffers()=RoleOffers(RoleOffer[],Dict(),NamedTuple[],nothing)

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

# A contrast belongs to one fitted role, actual binding, menu, and pre-action
# history. Share only within this enumeration. Offers still own their vectors.
struct RoleWitnesses
    positive::Dict{Tuple{Int,Int},Vector{Int}}
    alternatives::Vector{Tuple{Int,Command}}
end

function contrast_basis(role,origin,previous,frame,menu)
    ref=last.(role.pattern)
    positive=Dict{Tuple{Int,Int},Vector{Int}}()
    alternatives=Tuple{Int,Command}[]
    for (i,e) in pairs(role.examples)
        a,x,y=e.command
        a in menu || continue
        group=role.proof.classes[i]
        group in role.conflict && continue
        if e.answer!=ref
            e.answer==role.examples[first(role.support[group])].answer || error("nonconstant observed action")
            push!(get!(Vector{Int},positive,(group,a)),i)
            continue
        end
        alt=a==6 ? (a,x+origin[1]-e.origin[1],y+origin[2]-e.origin[2]) : e.command
        a==6 && !checkbounds(Bool,frame,alt[3]+1,alt[2]+1) && continue
        key=role_key(role.axes,alt,origin,role.offsets[i],previous,relative_read(role.reader,alt,origin))
        rebound=get(role.classes,key,0)
        rebound==group && push!(alternatives,(i,alt))
    end
    RoleWitnesses(positive,alternatives)
end

function role_evidence(basis,group,command)
    positive=copy(basis.positive[(group,command[1])])
    positive,Int[i for (i,alt) in basis.alternatives if alt!=command]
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
            push!(rows,(i,c,a,get(role.classes,key,0),Int(alt==command)))
        elseif c==group
            push!(rows,(i,c,a,-1,0))
        end
    end
    isempty(rows) && error("Missing role witnesses")
    raw=IOBuffer()
    println(raw,"51 ",length(rows))
    println(raw,group,' ',command[1])
    println(raw,join(Iterators.flatten(rows),' '))
    result=action_exchange(worker,raw,"role_witnesses")
    count=first(result)
    1<=count<length(result)-1 || error("Incomplete native role contrast")
    result[2:1+count],result[2+count:end]
end

function role_offer!(plan,pending,cache,index,role,origin,basis,command,word,previous,frame,menu,attempts)
    a,x,y=command
    count_offer!(plan,:preimages)
    if a==6 && !checkbounds(Bool,frame,y+1,x+1)
        count_offer!(plan,:outside)
        return
    end
    predicted=role_result(role,origin,command,word,previous)
    if isnothing(predicted) || isempty(predicted.targets)
        count_offer!(plan,:unresolved)
        return
    end
    if isnothing(cache[])
        cache[]=contrast_basis(role,origin,previous,frame,menu)
    end
    positive,negative=role_evidence(cache[],predicted.group,command)
    isempty(positive) && error("unwitnessed role offer")
    if isempty(negative)
        count_offer!(plan,:no_opponent)
        return
    end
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
    println(raw,"17 ",length(admissible))
    for o in admissible
        println(raw,join((o.tries,o.contexts,o.bindings,o.inverses,length(o.targets),o.command...,o.origin...),' '))
    end
    fields=action_exchange(worker,raw,"trial_order")
    n=length(admissible)
    length(fields)==8n && isperm(fields[1:8:end]) || error("Native order lost an operational offer")
    for i in 1:8:length(fields)
        p=admissible[fields[i]]
        priority=ntuple(j->fields[i+j],7)
        all(j->priority[j] in (0,1),1:4) &&
            priority[5:7]==(p.contexts,length(p.targets),-p.tries) || error("Invalid native trial weight")
        experiment=priority[2]==1 ? :local_repeat : :probe
        push!(plan.offers,RoleOffer(p.role,p.origin,p.basis,p.command,p.word,p.group,
            p.targets,p.positive,p.negative,experiment,priority))
    end
end

function review_projections(worker,jobs,pending)
    # Restrict the equality diagram before transmission. Commands with a
    # single writer and sites without overlap cannot have two answers.
    commands=Dict{Command,Int}()
    for offer in pending
        commands[offer.command]=get(commands,offer.command,0)+1
    end
    writes=Dict{Tuple{Command,Address},Vector{Tuple{Int,Int}}}()
    for (i,o) in pairs(pending)
        commands[o.command]>1 || continue
        for (x,y,_,value) in o.targets
            push!(get!(Vector{Tuple{Int,Int}},writes,(o.command,(x,y))),(i,value))
        end
    end
    shared=filter(v->length(v)>1,collect(values(writes)))
    input=IOBuffer()
    println(input,"50 ",length(jobs))
    println(input,length(pending),' ',sum(length,shared;init=0))
    for job in jobs
        print(input,length(job.pattern),' ')
    end
    println(input)
    for (key,rows) in pairs(shared), (i,v) in rows
        print(input,key,' ',i,' ',v,' ')
    end
    println(input)
    result=action_exchange(worker,input,"projection_review")
    conflicts=result[2:end]
    1<=first(result)<=length(jobs) && issorted(conflicts) && allunique(conflicts) &&
        all(i->1<=i<=length(pending),conflicts) || error("Invalid projection review")
    return (;job=first(result),conflicts)
end

function apply_projection_review!(worker,work,plan,jobs,pending)
    isempty(jobs) && return
    review=review_projections(worker,jobs,pending)
    next=jobs[review.job]
    work.expected=(next.pattern,first(next.origins))
    for i in review.conflicts
        offer=pending[i]
        defer_role!(plan,:incompatible,offer.role.pattern,[offer.origin])
    end
    deleteat!(pending,review.conflicts)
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
    for job in jobs
        examples=projection_examples!(work,index,job.pattern,job.origins)
        count_offer!(plan,:bound_examples,length(examples))
        prior=last.(job.pattern)
        if !any(x->x.command[1] in menu && x.answer==prior,examples) ||
                !any(x->x.command[1] in menu && x.answer!=prior,examples)
            count_offer!(plan,:no_contrast)
            continue
        end
        role=fit_role(worker,job.pattern,job.origins,examples,length(index.records))
        if isnothing(role) || isdisjoint(role.axes,(:command,:offsets,:radius,:generated))
            count_offer!(plan,:no_action_read)
            continue
        end
        count_offer!(plan,:fits)
        isnothing(role.reader) || count_offer!(plan,:reader_solutions,length(role.reader.proof.policies))
        :generated in role.axes && count_offer!(plan,:reader_uses)
        count_offer!(plan,:disputed_rows,role.unresolved)
        candidates=role_preimages(worker,role,previous,menu)
        for origin in job.locations
            cache=Ref{Union{Nothing,RoleWitnesses}}(nothing)
            for (relative,word) in candidates
                a,x,y=relative
                command=a==6 ? (a,x+origin[1],y+origin[2]) : relative
                role_offer!(plan,pending,cache,index,role,origin,job.basis,command,word,previous,frame,menu,attempts)
            end
        end
    end
    apply_projection_review!(worker,work,plan,jobs,pending)
    plan.projection=projection_diagnosis(index.work,work)
    haskey(index.counters,:multi_window) && (plan.projection=merge(plan.projection,(version=2,)))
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
