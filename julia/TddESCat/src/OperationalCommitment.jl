# A trial is a proposal to test one complete group on this prefix. Its
# result can never create a control grant or an independent confirmation.
function operational_claim(response,contract,frame,menu,previous)
    A=AdjacentEffects
    row,offer=contract.row,contract.offer
    role=offer.role
    role.frontier==length(response.records) && offer.command[1] in menu &&
        A.role_matches(frame,role.pattern,offer.origin) || error("Stale response binding")
    program=role_supplier_record(response,role)
    subject=(program.version,offer.origin,offer.group)
    row.admitted && row.command==offer.command && row.group==offer.group && row.origin==offer.origin &&
        row.basis==offer.basis && row.priority==offer.priority && row.experiment==offer.experiment &&
        row.positive==length(offer.positive) && row.negative==length(offer.negative) &&
        contract.subject==subject && row.question==service_question_key(:operational,subject) &&
        row.supplier==service_question_key(:operational,(row.question,offer.command)) ||
        error("Changed response program")
    current=A.role_result(role,offer.origin,offer.command,offer.word,previous)
    !isnothing(current) && !isempty(current.targets) && current.group==offer.group &&
        A.agreement_on_role(role,offer.origin,offer.command,offer.word,previous,current.answer) &&
        A.role_goals(role,offer.origin,current)==offer.targets && semantic_hash(offer.targets)==row.target ||
        error("Unlicensed response target")
    worker=A.ACTIVE_QUOTIENT[]
    isnothing(worker) && error("Missing native witness review")
    positive,negative=A.review_role_evidence(worker,role,offer.group,offer.command,offer.origin,previous,frame,menu)
    positive==offer.positive && negative==offer.negative || error("Lost operational contrast")
    opponent=A.role_opponent(offer,first(offer.negative))
    opponent[1] in menu && opponent!=offer.command &&
        (opponent[1]!=6 || checkbounds(Bool,frame,opponent[3]+1,opponent[2]+1)) ||
        error("Rival not legal on this prefix")
    (;kind=:operational,row.supplier,row.question,row.target,row.slot,subject,row.experiment,
       row.command,opponent,targets=copy(offer.targets),positive,negative=copy(offer.negative))
end

function response_claims(memory,entry,ar,contracts,proposal)
    A=AdjacentEffects
    issued=action_key(ar.choice.action)
    claims=NamedTuple[]
    route=proposal.route
    if ar.choice.source===:base && route.changed && route.proposal==issued && !isempty(route.target)
        all(e->e[1]==0,route.target) || error("Unbound adjacent phase target")
        targets=A.Edit[Base.tail(e) for e in route.target]
        target=semantic_hash(targets)
        supplier=semantic_hash(("adjacent",ar.choice.question,issued,target))
        push!(claims,(;kind=:adjacent,supplier,ar.choice.question,command=issued,targets,target))
    end
    served=Set(ar.served)
    chosen=Set(p.operational_probe.supplier for p in ar.candidates if p.source===:operational &&
        p.ready && p.action==ar.choice.action && p.question in served)
    previous=isnothing(memory.previous) ? 0 : memory.previous.command[1]
    frame=last(entry.observation.frames)
    for c in contracts
        c.row.supplier in chosen || continue
        c.row.command==issued || error("Operational service changed command")
        push!(claims,operational_claim(memory.quotient.responses,c,frame,entry.observation.available_actions,previous))
        delete!(chosen,c.row.supplier)
    end
    isempty(chosen) || error("No source for paid operational service")
    claims
end

function protected_response_sites(generated)
    held=Set{Pixel}()
    for binding in generated.trace.programs.bindings
        binding.status==:issued || continue
        for e in get(binding,:held,())
            push!(held,e[2:3])
        end
    end
    q=get(generated.prediction,:quotient,nothing)
    isnothing(q) || union!(held,q.held)
    held
end

# The original ordered and net evidence remains available for independent
# subtraction. Never resurrect a rejected site or overwrite a registered hold.
function compose_operational(memory,frame,command,generated,claims)
    A=AdjacentEffects
    any(c->c.kind===:operational,claims) || return generated
    prediction=generated.prediction
    original=Set(A.Edit[Base.tail(e) for e in prediction.edits if e[1]==0])
    occupied=Set(e[1:2] for e in original)
    held=protected_response_sites(generated)
    removed=Set(e[2:3] for e in generated.trace.removed)
    extra=Set{A.Edit}()
    blocked=Pixel[]
    for c in claims
        c.kind===:operational || continue
        c.command==command || error("Unissued operational contribution")
        allowed=true
        for e in c.targets
            site=e[1:2]
            if e[3]==e[4]
                if site in occupied
                    push!(blocked,site)
                    allowed=false
                end
                continue
            end
            if site in held || (e ∉ original && (site in removed || site in occupied ||
                    prediction.expects_empty || !isnothing(generated.trace.programs.exterior)))
                push!(blocked,site)
                allowed=false
            end
        end
        allowed && union!(extra,(e for e in c.targets if e[3]!=e[4] && e ∉ original))
    end
    overlay=(version=1,extra=sort!(collect(extra)),blocked=sort!(unique!(blocked)))
    trace=merge(generated.trace,(operational=overlay,))
    isempty(extra) && return merge(generated,(;trace))
    net=sort!(collect(union(original,extra)))
    allunique(e[1:2] for e in net) || error("Nonfunctional operational composition")
    ordered=A.ordered_predict(memory.generated.ordered,frame,command,net,false,trace.programs.sweeps)
    edits=sort!(vcat(prediction.edits,[(0,e...) for e in extra]))
    # Predicted additions carry no inherited proof, credit or causal grant.
    prediction=merge(prediction,(;edits,predicted=length(net),expects_empty=false))
    merge(generated,(;prediction,trace=merge(trace,(;ordered))))
end

function obligation_failures(worker,claims,forecast,blocked)
    isempty(claims) && return NamedTuple[]
    writes=AdjacentEffects.Edit[Base.tail(e) for e in forecast.edits if e[1]==0]
    request=IOBuffer()
    println(request,length(claims))
    println(request,length(writes))
    isempty(writes) || println(request,join(Iterators.flatten(writes),' '))
    for claim in claims
        !isempty(claim.targets) && claim.command==forecast.command &&
            semantic_hash(claim.targets)==claim.target || error("Malformed operational obligation")
        AdjacentEffects.send_role_group(request,[(e...,Int(e[1:2] ∉ blocked)) for e in claim.targets])
    end
    codes=AdjacentEffects.action_exchange(worker,request,"obligations")
    response_failures(claims,writes,codes)
end

function response_failures(claims,writes,codes)
    length(codes)==sum(c->length(c.targets),claims;init=0) || error("Missing native obligation verdict")
    bysite=Dict(e[1:2]=>e for e in writes)
    length(bysite)==length(writes) || error("Duplicate final assignment")
    position=0
    failures=NamedTuple[]
    for c in claims
        missing=NamedTuple[]
        for target in c.targets
            position+=1
            site=target[1:2]
            observed=get(bysite,site,nothing)
            k=codes[position]
            k in 0:3 || error("Unknown native obligation")
            k==0 && continue
            push!(missing,(;target,observed,reason=(:protected,:omitted,:overwritten)[k]))
        end
        isempty(missing) || push!(failures,(;c.supplier,c.question,c.kind,missing))
    end
    failures
end

function response_blocked(adjacent,frame,claims)
    addition=get(adjacent.generation,:operational,nothing)
    blocked=isnothing(addition) ? Set{Pixel}() : Set(addition.blocked)
    if !isnothing(adjacent.registration) && adjacent.registration.mode===:visible
        d=AdjacentEffects.reference_domain(frame,adjacent.registration,adjacent.generation.programs)
        for claim in claims, (x,y,_,_) in claim.targets
            d.unknown[y+1,x+1] && push!(blocked,(x,y))
        end
    end
    blocked
end

# Bind the complete supplier table to the actual endpoint. GAP sees every
# target, including protected and unchanged members, before choosing a retry.
function final_response_decision(active,claims,writes,blocked,removed,base,fallback)
    rows=Tuple[(0,length(active),length(writes),length(claims),Int(base),Int(fallback),1)]
    for a in active
        r=a.row
        push!(rows,(1,authority_id(r.supplier),authority_id(r.question),authority_id(r.target),
            Int(r.supplier in removed),0,0))
    end
    for e in writes
        push!(rows,(2,e...,0,0))
    end
    for (j,c) in pairs(claims)
        kind=c.kind===:operational ? 1 : c.kind===:adjacent ? 2 : 0
        c.target==semantic_hash(c.targets) || error("Changed final target")
        push!(rows,(3,authority_id(c.supplier),authority_id(c.question),authority_id(c.target),
            kind,length(c.targets),Int(c.supplier in removed)))
        for e in c.targets
            push!(rows,(4,e...,Int(e[1:2] ∉ blocked),j))
        end
    end
    verdict=authority_request(7,rows).reply
    length(verdict)>=3 && verdict[1]==7 && verdict[2] in 1:3 && 0<=verdict[3]<=length(active) ||
        error("Invalid native supplier decision")
    n=verdict[3]
    codes=@view verdict[4+n:end]
    failures=response_failures(claims,writes,codes)
    committed=verdict[2]==1
    restore=verdict[2]==3
    committed==isempty(failures) || error("Unaccounted response failure")
    if committed
        n==0 || error("Unexpected alternative after commit")
        return (;committed,restore,active,failures)
    end
    indices=verdict[4:3+n]
    issorted(indices) && allunique(indices) && all(in(eachindex(active)),indices) &&
        length(active)-n+Int(restore)==length(failures) || error("Invalid native supplier selection")
    return (;committed,restore,active=active[indices],failures)
end

function operational_grades(proof,claims,observed)
    if isnothing(NativeActionCategory.CHANNEL[])
        # Recovery and frozen evidence replay must not start a worker.
        isnothing(LIVE_AUTHORITY[]) || error("Lost native receipt owner")
        return [(isnothing(values) ? nothing : values==last.(c.targets), c.supplier==proof.primary,
                 c.supplier==proof.primary && proof.changed_by_supplier) for (c,values) in zip(claims,observed)]
    end
    rows=Tuple[]
    primary=authority_id(proof.primary)
    for (i,c) in enumerate(claims)
        push!(rows,(-i,authority_id(c.supplier),primary,Int(proof.changed_by_supplier)))
        for (j,(x,y,_,desired)) in enumerate(c.targets)
            0<=x<64 && 0<=y<64 || error("Out-of-frame response target")
            value=isnothing(observed[i]) ? -1 : observed[i][j]
            push!(rows,(i,64*y+x,desired,value))
        end
    end
    verdict=authority_request(8,rows).reply
    length(verdict)==3*length(claims)+1 && first(verdict)==8 ||
        error("Missing native operational verdict")
    [(verdict[i]==-1 ? nothing : Bool(verdict[i]),Bool(verdict[i+1]),Bool(verdict[i+2]))
     for i in 2:3:length(verdict)]
end

# At most one deletion per original supplier, plus the local adjacent
# promotion. A failed batch cannot advance a caller's cursor or service.
function resolve_response_round(decide,preview,initial,proposal,allowed,baseline)
    active=allowed
    item=initial
    local_offer=proposal
    attempts=NamedTuple[]
    removed=Set{String}()
    fallback=false
    for _ in 1:length(allowed)+2
        ar=decide(item,active)
        isnothing(ar) && error("No authorized supplier after withdrawal")
        selected=ar.choice
        trial=preview(ar,active,local_offer)
        writes=AdjacentEffects.Edit[]
        if !isempty(trial.claims)
            forecast=trial.adjacent.forecast
            forecast.command==action_key(selected.action) && all(c->c.command==forecast.command,trial.claims) ||
                error("Changed command in response round")
            append!(writes,(Base.tail(e) for e in forecast.edits if e[1]==0))
        end
        verdict=final_response_decision(active,trial.claims,writes,trial.blocked,removed,selected.source===:base,fallback)
        if verdict.committed
            return (;ar,item,proposal=local_offer,attempts,claims=trial.claims,preview=trial.adjacent)
        end
        active=verdict.active
        if verdict.restore
            item,local_offer=baseline()
            fallback=true
        end
        union!(removed,(r.supplier for r in verdict.failures))
        decision=(;selected.source,selected.action,selected.question)
        push!(attempts,(;decision,ar.served,trial.claims,verdict.failures,blocked=sort!(collect(trial.blocked)),
            endpoint=writes))
    end
    error("Nonterminating authorization loop")
end

function preview_operational(memory,knowledge,entry,ar,allowed,proposal,common_offer)
    claims=response_claims(memory,entry,ar,allowed,proposal)
    isempty(claims) && return (;claims,blocked=Set{Pixel}(),adjacent=nothing)
    choice=ar.choice
    control=CommonControl.commitment(common_offer,choice,action_key(choice.action))
    adjacent=adjacent_commitment(memory,entry,choice.action,proposal,choice.source;
        archive=knowledge,control,claims)
    blocked=response_blocked(adjacent,last(entry.observation.frames),claims)
    (;adjacent,claims,blocked)
end

function evidence_scope(memory,knowledge)
    response=memory.quotient.responses
    events=String[]
    roots=String[]
    for r in response.records
        push!(events,r.change.event)
        append!(roots,r.dependencies)
    end
    sort!(unique!(roots))
    isdisjoint(roots,knowledge.dependencies.invalid) || error("Withdrawn operational source")
    (;events,roots,version=semantic_hash((events,roots)))
end

function freeze_response_commitment(memory,knowledge,prefix,round,adjacent)
    isempty(round.claims) && isempty(round.attempts) && return adjacent
    forecast=adjacent.forecast
    choice=round.ar.choice
    forecast.command==action_key(choice.action) && adjacent.before==prefix.stamp.before ||
        error("Preview and final command diverged")
    scope=evidence_scope(memory,knowledge)
    served=Set(round.ar.served)
    all(c->c.command==forecast.command && c.question in served,round.claims) ||
        error("Served set changed after authorization")
    # Early removal, late deletion and signal suppression have distinct
    # denominators. None gives an unissued candidate a receipt.
    replay=get(round.ar,:source_replay,nothing)
    contrast=isnothing(replay) ? nothing : findfirst(r->r.source===:operational,replay.contrasts)
    changed=!isnothing(contrast) && replay.contrasts[contrast].changed_command
    primary=choice.source===:operational ? choice.operational_probe.supplier : nothing
    changed_by_supplier=!isnothing(primary) && changed
    proof=(;version=1,prefix.stamp,round.attempts,round.claims,scope,primary,changed_by_supplier)
    reads=sort!(union(adjacent.reads,scope.events))
    merge(adjacent,(;reads,operational=proof,category=NativeActionCategory.certificate()))
end


function current_response_scope(index,knowledge)
    events=String[]
    roots=String[]
    for t in knowledge.trials
        sample=t.sample
        (sample.event_id in index.invalid || sample.before_id in index.invalid) && continue
        adjacent_trial_continuous(t) || continue
        refs=response_source_roots(index,t)
        isnothing(refs) && continue
        append!(roots,refs)
        push!(events,sample.event_id)
    end
    sort!(unique!(roots))
    (;events,roots,version=semantic_hash((events,roots)))
end

function check_operational_permissions(index,obs,before,action,record,ar;context=nothing,withdraw=false)
    ticket=get(record,"adjacent_effect",nothing)
    proof=isnothing(ticket) ? nothing : get(ticket,:operational,nothing)
    paid=Dict(c.question=>c for c in ar.contracts if c.source===:operational)
    if isnothing(proof)
        isempty(paid) && (isnothing(ticket) || !get(ticket,:adopted,false) || isempty(ticket.route.target)) ||
            error("Missing operational commitment")
        return
    end
    stamp=proof.stamp
    frame=last(obs.frames)
    key=action_key(action)
    proof.version==1 && stamp.before==before==ticket.before &&
        stamp.menu==obs.available_actions && stamp.extent==size(frame) && stamp.frame==frame_key(frame) &&
        key==ticket.forecast.command && action["id"] in stamp.menu && !stamp.locked ||
        error("Expired response prefix")
    failures=Set{String}()
    for row in proof.attempts
        !isempty(row.failures) || error("Empty operational retry")
        for failure in row.failures
            failure.supplier ∉ failures && !isempty(failure.missing) ||
                error("Duplicated response revocation")
            push!(failures,failure.supplier)
        end
    end
    scope=proof.scope
    if !isempty(proof.claims) || !isempty(proof.attempts)
        !isnothing(scope) && !isnothing(context) && all(in(ticket.reads),scope.events) &&
            scope.version==semantic_hash((scope.events,scope.roots)) || error("Corrupt operational evidence")
        # Offline rechecks cannot rely on a live permit. In the locked
        # native path the same snapshot was already sent to the authority.
        if isnothing(NATIVE_PERMISSION[])
            live=current_response_scope(index,context.knowledge)
            excluded=intersect(scope.roots,index.invalid)
            if live!=scope || stamp.trials!=length(context.knowledge.trials) || !isempty(excluded)
                withdraw || error("Changed operational sources")
                return (;reason=:response_sources,previous=scope.version,current=live.version,
                    prior_count=stamp.trials,current_count=length(context.knowledge.trials),excluded)
            end
        end
    else
        error("Unconsumed operational evidence")
    end
    blocked=response_blocked(ticket,frame,proof.claims)
    if isempty(proof.claims)
        writes=[e for e in ticket.forecast.edits if e[1]==0]
        allunique(e->e[2:3],writes) && all(e->e[4]!=e[5],writes) || error("Nonfunctional final response")
    else
        worker=AdjacentEffects.ACTIVE_QUOTIENT[]
        !isnothing(worker) && isempty(obligation_failures(worker,proof.claims,ticket.forecast,blocked)) ||
            error("Invalidated final target")
    end
    count(c->c.kind===:adjacent,proof.claims)==Int(ticket.adopted && !isempty(ticket.route.target)) ||
        error("Missing adjacent authorization")
    primary=nothing
    for claim in proof.claims
        claim.supplier ∉ failures && claim.command==key && !isempty(claim.targets) &&
            semantic_hash(claim.targets)==claim.target &&
            all(e->frame[e[2]+1,e[1]+1]==e[3] && (claim.kind===:operational || e[3]!=e[4]),claim.targets) ||
            error("Invalidated final target")
        if claim.kind===:operational
            c=pop!(paid,claim.question,nothing)
            !isnothing(c) && c.subject==claim.subject && c.operational_probe.supplier==claim.supplier &&
                c.operational_probe.target==claim.target && c.action==action &&
                service_question_key(:operational,c.subject)==c.question &&
                service_question_key(:operational,(c.question,key))==claim.supplier ||
                error("Missing operational authority")
            ar.choice.question==claim.question && (primary=claim.supplier)
        elseif claim.kind===:adjacent
            ar.choice.source===:base && claim.question==ar.choice.question && ticket.adopted &&
                claim.targets==Base.tail.(ticket.route.target) || error("Unserved adjacent promotion")
        else
            error("Unknown operational service")
        end
    end
    isempty(paid) && proof.primary==primary && (ar.choice.source===:operational)==!isnothing(primary) ||
        error("Unaccounted operational service")
    nothing
end

function settle_operational(ticket,concrete,frames,boundary)
    proof=get(ticket,:operational,nothing)
    results=NamedTuple[]
    isnothing(proof) && return results
    claims=filter(c->c.kind===:operational,proof.claims)
    isempty(claims) && return results
    samples=map(claims) do c
        c.command==concrete.command && proof.stamp.before==concrete.before &&
            !isempty(c.targets) && semantic_hash(c.targets)==c.target || error("Detached operational receipt")
        boundary===:continuous ? [Int(last(frames)[y+1,x+1]) for (x,y,_,_) in c.targets] : nothing
    end
    grades=operational_grades(proof,claims,samples)
    for (c,observed,(hit,primary,changed)) in zip(claims,samples,grades)
        push!(results,(;concrete.event,c.question,c.supplier,c.target,c.command,observed,hit,primary,changed))
    end
    results
end

function operational_learning!(changes,results,event)
    isnothing(changes) && return
    for row in results
        isnothing(row.hit) && continue
        record_learning_change!(changes,event,"operational_observation",row.supplier,
            (row.command,row.target),"untested",row.hit ? "supported" : "refuted",row.observed)
    end
end
