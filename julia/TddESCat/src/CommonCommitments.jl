# The ordinary menu is assembled before this service. Reconstruct the schedule
# even when a primitive has no measured motion alternative in that menu.
function primitive_admission(offers,menu,level,schedule,ordinal)
    eligible=Int[]
    deferred=NamedTuple[]
    for id in sort!(unique([k for k in menu if 1<=k<=5]))
        repeats,due=get(schedule,(level,id),(0,0))
        if ordinal<due
            # Only a contact already attested by the primitive service may
            # release a deferred command. A common hypothesis cannot do so.
            released=any(offers) do option
                option.reason=="sample_action_alternative" && isnothing(option.goal) &&
                    option.action["id"]==id || return false
                probe=get(option,:operator_probe,nothing)
                !isnothing(probe) && get(probe,:version,0)==4 &&
                    get(probe,:release,nothing)==(;repeats,due,ordinal) &&
                    !isempty(probe.sweeps) && all(p->hasproperty(p,:contact),probe.sweeps)
            end
            push!(deferred,(;id,repeats,due,released))
            released || continue
        end
        push!(eligible,id)
    end
    (;level,ordinal,eligible,deferred)
end

# Validate the same measured noncentral point at both the offer and the
# arbitration boundary. No representative credit or fallback visit is earned.
function measured_coordinate(option,key)
    first(key)==6 && get(option,:probe,nothing)==:coordinate &&
        option.reason=="retest_observed_coordinate" || return false
    claim=get(option.common_probe,:binding,nothing)
    candidate=get(option,:candidate,nothing)
    (isnothing(claim) || isnothing(candidate) || isempty(claim.button)) && return false
    repeated=get(claim,:evidence,nothing)==:repeated_coordinate
    claim.mode==:coordinate && claim.command==key && key in claim.aliases &&
        claim.representative ∉ claim.aliases && length(claim.sources)>1 &&
        (repeated ? length(claim.aliases)==1 : length(claim.aliases)>1) &&
        allunique(claim.aliases) && allunique(claim.sources) &&
        length(claim.sources)>=length(claim.aliases) && claim.representative==(6,candidate.point...) &&
        A.binding_center(claim.button)==candidate.point && key[2:3] in claim.button &&
        sort!(A.Address[p[1:2] for p in candidate.support])==claim.button
end

# One proposal may be superseded before dispatch. Only the final issued
# binding can be settled. All other paths retain their pre-action record.
function attach!(offers,book,history,obs,scene,before,worker,invalid;locked=false,
                 schedule=Dict{Tuple{Int,Int},Tuple{Int,Int}}(),ordinal=0,binding_proof=nothing,
                 binding_mode=:observed)
    if book.level!=obs.levels_completed
        book.live=nothing
        empty!(book.failures)
        empty!(book.attempted)
        book.level=obs.levels_completed
    end
    if !isnothing(book.last) && book.last.event!=before
        book.live=nothing
        empty!(book.attempted)
    end
    for ids in values(book.successes)
        filter!(id->id ∉ invalid,ids)
    end
    for ids in values(book.failures)
        filter!(id->id ∉ invalid,ids)
    end
    if locked || isnothing(offers)
        return (;status=:locked,before,elapsed_ns=0)
    end
    frame=last(obs.frames)
    started=time_ns()
    admission=primitive_admission(offers,obs.available_actions,obs.levels_completed,schedule,ordinal)
    menu=filter(k->k==6 || k in admission.eligible,obs.available_actions)
    bindings=legal_bindings(menu,scene)
    result=propose(book,history,frame,obs.available_actions,bindings,worker,before,invalid;binding_proof,binding_mode)
    if result.status==:offered
        key=result.command
        claim=nothing
        if !isnothing(result.plan)
            for entry in get(result.plan,:shared_bindings,())
                entry.command==key && (claim=entry)
            end
        end
        coordinate=!isnothing(claim) && claim.mode==:coordinate
        candidate=bindings[coordinate ? claim.representative : key]
        action=key[1]==6 ? click_action(key[2:3]) : Dict("id"=>first(key))
        reason=coordinate ? "retest_observed_coordinate" :
            first(key)==6 ? "probe_visible_object" : "sample_action_alternative"
        index=findfirst(option->option.reason==reason && isnothing(option.goal) &&
                action_key(option.action)==key,offers)
        supplied=isnothing(index)
        if supplied
            probe=coordinate ? :coordinate : first(key)==6 ? :representative : :primitive
            push!(offers,(;action,probe,candidate,goal=nothing,fallback=nothing,reason))
            index=length(offers)
        end
        probe=(;version=1,before,result.id,result.purpose,result.step,result.command,supplied,
            selected=result.backend.result.selected,question_supported=!isnothing(result.plan) &&
                !isempty(result.plan.question.supported),cost=result.backend.input.costs[result.backend.result.selected])
        isnothing(claim) || (probe=merge(probe,(;binding=claim)))
        offers[index]=merge(offers[index],(;common_probe=probe))
        coordinate && !measured_coordinate(offers[index],key) && error("Invalid coordinate binding")
        result=merge(result,(;probe))
    end
    merge(result,(;before,admission,elapsed_ns=Int(time_ns()-started)))
end

function expected_at(plan,distance)
    1<=distance<=length(plan.steps) || throw(BoundsError(plan.steps,distance))
    expected=reshape(copy(plan.reference),plan.extent)
    for t in 1:distance
        A.write_edits!(expected,plan.steps[t].writes)
    end
    expected
end

function commitments_at(plan,step)
    previous=step==1 ? plan.question.start : plan.trace[step-1]
    move=plan.moves[plan.path[step]]
    stable=plan.purpose.stable
    map(role_targets(plan.question)) do test
        before=covers(previous,test)
        after=covers(plan.trace[step],test)
        scheduled=!isnothing(stable) && stable.role==test.role && stable.site==test.site &&
            step>=stable.at
        # Exchange is a prediction about a fixed map, not an observed
        # identity. It can be refuted by coverage without proving identity.
        (;test.role,test.site,before,after,scheduled,
            exchange_model=before && after && move[test.site]!=test.site)
    end
end

function commitment(proposal,choice,command)
    isnothing(proposal) && return nothing
    proposal.status==:offered || return merge(proposal,(;issued=command,adopted=false))
    marker=get(choice,:common_probe,nothing)
    adopted=!isnothing(marker) && marker==proposal.probe && proposal.command==command
    (;plan,step)=proposal
    current=if !isnothing(plan)
        scheduled=plan.steps[step]
        # Reference recomposition, including independent residuals. A
        # screen acquired in the middle is never fed to this function.
        image=expected_at(plan,step)
        (;step,length=length(plan.steps),plan.origin,plan.sites,plan.members,plan.question,
            plan.extent,values=scheduled.values,side=scheduled.side,expected=copy(vec(image)),
            positions=plan.trace[step],scheduled.command,relations=commitments_at(plan,step))
    end
    # A resumed prefix retains the original ID. Its full frozen sequence
    # was persisted at distance one and is not re-issued as a shorter win.
    result=(;proposal.status,proposal.purpose,proposal.id,proposal.step,proposal.before,proposal.sources,
        proposal.command,proposal.elapsed_ns,proposal.backend,proposal.debate,proposal.trial,
        admission=get(proposal,:admission,nothing),
        proposal.reports,probe=proposal.probe,interrupted=get(proposal,:interrupted,nothing),
        options=get(proposal,:options,nothing),plan=step==1 ? plan : nothing,
        current,issued=command,adopted,matched=proposal.command==command)
    hasproperty(proposal,:binding_review) ? merge(result,(;proposal.binding_review)) : result
end

function assess_rivals(frozen,window)
    isnothing(frozen.debate) && return nothing
    debate=frozen.debate
    selected=frozen.backend.result.selected
    retained=Int[]
    rejected=Int[]
    pending=Int[]
    usable=window.status==:compared && window.complete && window.references
    for (index,row) in pairs(debate.classes)
        prediction=row[selected]
        if !usable || isnothing(prediction)
            push!(pending,index)
        elseif debate.reads[first(prediction)].positions==window.observed
            push!(retained,index)
        else
            push!(rejected,index)
        end
    end
    (;retained,rejected,pending,scope=debate.scope)
end

function settle(frozen,concrete,frames)
    isnothing(frozen) && return nothing
    frozen.before==concrete.before && frozen.issued==concrete.command ||
        error("control verdict detached from public receipt")
    event=concrete.event
    progress=concrete.progress
    advanced=progress[2]>progress[1]
    base=(;event,concrete.before,concrete.command,concrete.boundary,progress,advanced)
    frozen.status==:offered || return merge(base,(;status=frozen.status))
    record=merge(base,(;frozen.id,frozen.step,frozen.purpose))
    frozen.adopted || return merge(record,(;status=:not_dispatched,matched=frozen.matched))
    now=frozen.current
    if isnothing(now)
        return merge(record,(;status=:measured,changed=isnothing(concrete.endpoint) ? nothing :
                length(concrete.endpoint)))
    end
    now.command==concrete.command || error("wrong issued prefix")
    expected=reshape(now.expected,now.extent)
    region=Set(p for cells in now.members for p in cells)
    function inspect(image)
        size(image)==size(expected) || return (;status=:incomparable)
        missed=0
        first_error=nothing
        for (i,group) in pairs(now.members),p in group
            observed=A.pixel(image,p)
            predicted=now.values[i]
            A.pixel(expected,p)==predicted || error("inconsistent frozen member")
            if observed!=predicted
                missed+=1
                isnothing(first_error) && (first_error=(;i,p,observed,predicted))
            end
        end
        values=[A.pixel(image,p) for p in now.sites]
        readings=[findall(==(c.color),values) for c in components(now.question)]
        observed=reduce(vcat,readings)
        assigned=all(length(s)==length(c.start) for (s,c) in zip(readings,components(now.question)))
        references=reference_present(image,now.question)
        complete=all(group->all(p->A.pixel(image,p)==A.pixel(image,first(group)),group),now.members)
        screen=count(image .!= expected)
        structure=A.inspect_relations(now.members,image)
        relations=map(now.relations) do r
            covered=r.site in readings[r.role]
            observed_relation=complete && references ? covered : nothing
            (;r.role,r.site,observed=observed_relation,
                contact=covered && !r.before,retained=covered && r.before,
                lost=!covered && r.before,scheduled=r.scheduled)
        end
        (;status=:compared,members=length(region),missed,first_error,screen,structure,relations,assigned,
            outside=screen-missed,covered=now.side!=:unknown,observed,references,complete,
            projected=assigned && observed==now.positions,
            goal=assigned && complete && observed==now.question.targets && references)
    end
    windows=inspect.(frames)
    # On advancement the first public image may still be the previous
    # board. The final new board is audited separately and never trains
    # the old binding.
    index=concrete.boundary==:level_boundary ? 1 : length(windows)
    checked=windows[index]
    paired=checked.status==:compared
    reached=paired ? checked.goal : nothing
    valid=paired && checked.missed==0 && checked.projected && checked.references
    relation=if !paired
        :incomparable
    elseif !checked.references
        :lost_reference
    elseif !valid
        :member_counterexample
    elseif reached
        advanced ? :supported_progress : :reached_without_progress
    elseif advanced
        :progress_without_goal
    else
        :in_transit
    end
    continuation=valid && !reached && now.step<now.length && concrete.boundary==:continuous
    debate=assess_rivals(frozen,checked)
    merge(record,(;status=:checked,now.origin,now.length,windows,index,reached,debate,
        relation,continuation,residual_only=valid && checked.outside>0))
end

function feedback!(book,proposal,verdict)
    if isnothing(proposal) || isnothing(verdict)
        book.live=nothing
        return
    end
    !isnothing(book.last) && book.last.event==verdict.event &&
        error("duplicate common-action settlement")
    book.last=(;verdict.event,verdict.status)
    previous=book.live
    book.live=nothing
    if verdict.status==:measured
        isnothing(proposal.trial) || push!(book.attempted,proposal.trial)
    elseif verdict.status==:checked
        plan=isnothing(proposal.plan) ? previous.plan : proposal.plan
        plan.id==verdict.id && plan.steps[verdict.step].command==verdict.command ||
            error("settlement does not belong to the original plan")
        if verdict.step>1
            previous.step==verdict.step && previous.plan.id==verdict.id &&
                last(previous.receipts)==verdict.before || error("broken common-action prefix")
        end
        question=plan.question
        if verdict.relation==:supported_progress
            # A confirmed conjunction does not independently certify
            # every other weaker relation that happened to coincide.
            push!(get!(Vector{String},book.successes,question.relation),verdict.event)
        elseif verdict.relation==:reached_without_progress
            push!(get!(Vector{String},book.failures,question.signature),verdict.event)
        end
        if verdict.continuation
            receipts=verdict.step==1 ? String[] : copy(previous.receipts)
            push!(receipts,verdict.event)
            book.live=(;plan,step=verdict.step+1,receipts)
        end
    end
end
