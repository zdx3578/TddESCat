# Included after CommonCommitments in CommonControl. An open question does
# not authorise its own command. Keep the arbiter and its service locks intact.
include("ContactPreimages.jl")

function contact_input(history,frame,before,menu,target,invalid)
    isempty(history.events) && return :empty_history
    history.previous==frame && last(history.events).change.event==before || return :stale
    size(frame,1)>0 && size(frame,2)>0 && 6 in menu || return :menu
    isempty(target) && return :empty_goal
    allunique(e[1:2] for e in target) || return :ambiguous_goal
    all(e->contact_inside(frame,e[1:2]) && e[3]==A.pixel(frame,e[1:2]) &&
           0<=e[4]<=255 && e[3]!=e[4],target) || return :changed_goal
    prior=first(history.events).change.before
    seen=Set([prior])
    for e in history.events
        c=e.change
        (c.event in invalid || c.before in invalid) && return :withdrawn
        if c.before!=prior || c.event in seen || size(e.frame)!=size(frame) ||
           c.extent!=size(frame) || c.command[1] ∉ 1:6 || c.command[1] ∉ e.menu ||
           (c.command[1]==6 && !contact_inside(frame,c.command[2:3]))
            return :broken_chain
        end
        push!(seen,c.event)
        prior=c.event
    end
    :ready
end

function contact_forecast(reading,c,frame,available,invalid)
    reading isa A.ControlReading && reading.command==c || return :missing
    allunique(reading.reads) && !isempty(reading.reads) &&
        all(k->k in available && k ∉ invalid,reading.reads) || return :detached
    seen=Set{Pixel}()
    reading.hold && !isempty(reading.edits) && return :collision
    for (hold,values) in ((false,reading.edits),(true,reading.held)),e in values
        p=e[1:2]
        if p in seen || !contact_inside(frame,p) || e[3]!=A.pixel(frame,p) ||
            !(0<=e[4]<=255) || (e[3]==e[4])!=hold
            return :collision
        end
        push!(seen,p)
    end
    :ready
end

function contact_coordinate(history,option,key,before,control,invalid)
    probe=get(option,:common_probe,nothing)
    isnothing(probe) && return false
    get(probe,:version,0)==1 && get(probe,:before,nothing)==before &&
        get(probe,:command,nothing)==key || return false
    binding=get(probe,:binding,nothing)
    isnothing(binding) && return false
    all(k->hasproperty(binding,k),(:button,:mode,:command,:aliases,:sources,:representative,:basis,:proof)) ||
        return false
    measured_coordinate(option,key) && binding.button==control.cells || return false
    ids=A.transfer_sources(history,control)
    isnothing(ids) && return false
    aliases=sort!(unique!([history.events[i].change.command for i in ids]))
    sort(binding.aliases)==aliases && all(id->id ∉ invalid,binding.sources) &&
        binding.sources==[history.events[i].change.event for i in ids] || return false
    # Reconstruct the original measurement class. Its proof can be reused
    # only for precisely the still-authorised binding, never a new alias.
    linked=A.binding_candidate(history,history.previous,control,key,ids)
    linked isa NamedTuple && binding.basis==linked.basis || return false
    rule=linked.rule
    if length(aliases)==1
        image=history.events[first(ids)].frame
        any(i->any(p->A.pixel(history.events[i].frame,p)!=A.pixel(image,p),rule.sites),ids) || return false
    end
    binding.proof==(;method=:callback,pairs=sum(b->length(b.sources)^2,rule.map.blocks),
        agreement=length(rule.sites),classes=maximum(linked.signature.left))
end

function contact_domain(history,frame,before,bindings,offers,invalid,c,cache)
    p=c[2:3]
    if !haskey(cache,p)
        control=A.transfer_button(frame,p)
        point=A.binding_center(control.cells)
        key=(6,point...)
        candidate=get(bindings,key,nothing)
        ok=!isnothing(candidate) && candidate.point==point &&
            sort!(Pixel[q[1:2] for q in candidate.support if q[3]==control.value])==control.cells &&
            length(candidate.support)==length(control.cells)
        check=(;control,key,ok)
        for i in control.cells
            cache[i]=check
        end
    end
    (;control,key,ok)=cache[p]
    mode=:outside_scene
    if ok && all(x->0<=x<64,p)
        if c==key
            mode=:representative
        else
            mode=:unregistered
            for row in offers
                if get(row,:probe,nothing)==:coordinate && isnothing(get(row,:goal,nothing)) &&
                   action_key(row.action)==c && contact_coordinate(history,row,c,before,control,invalid)
                    mode=:coordinate
                    break
                end
            end
        end
    end
    (;mode,representative=key,area=length(control.cells))
end

function contact_attempt(proof,kind,reading,target,rival,equalize)
    selected=A.control_answers(target,reading,equalize)
    count(==(1),selected)==length(target) || return nothing
    strict=any(==(1),rival) ? :refuted : all(==(-1),rival) ? :supported : :unknown
    (;kind,strict,proof,reading)
end

function contact_alternatives(history,frame,menu,entry,target,current,rival,equalize,binding_proof,work)
    c=entry.command
    examples=A.EvidenceRow[r for r in history.events if r.change.command==c && sort(r.menu)==menu]
    nearest=contact_nearest(examples,frame,target)
    offers=NamedTuple[]
    profiles=NamedTuple[]
    if isempty(nearest.counterexamples)
        option=contact_attempt(nothing,:current,current,target,rival,equalize)
        isnothing(option) || push!(offers,option)
    end
    function origins(rows,condition)
        result=contact_origin(rows,frame,target,current,binding_proof,work)
        push!(profiles,(;condition,result.status,sources=[e.change.event for e in rows]))
        if result.status==:verified
            proof=merge(result.proof,(;condition))
            option=contact_attempt(proof,:origins,result.forecast,target,rival,equalize)
            isnothing(option) || push!(offers,option)
        end
    end
    if length(examples)>=2
        origins(examples,:same_command)
        p=c[2:3]
        selected=filter(r->A.pixel(r.frame,p)==A.pixel(frame,p),examples)
        2<=length(selected)<length(examples) && origins(selected,:same_trigger)
    end
    (;nearest...,profiles,offers)
end

function contact_choice(rows;origins=true)
    best=score=nothing
    for row in rows,option in row.offers
        isorigin=option.kind==:origins
        isorigin && !origins && continue
        priority=(isorigin ? 0 : 1,isorigin ? -length(option.proof.sources) : 0,
                  -length(row.direct),-length(row.aligned),row.command)
        if isnothing(score) || priority<score
            score=priority
            best=(;row.command,row.mode,row.representative,row.model,option...)
        end
    end
    best
end

function contact_material(reading)
    (;reading.command,reading.edits,reading.held,reading.hold,reading.reads)
end

function contact_signature(before,frame,menu,target,original,anchor,opponent,sources,chosen)
    (isnothing(chosen) || isempty(target)) && return nothing
    # The identifier includes negative evidence, command domain and actual
    # frame. It carries no score or permission to issue.
    writes=contact_material(chosen.reading)
    proof=isnothing(chosen.proof) ? nothing : merge(chosen.proof,(condition=String(chosen.proof.condition),))
    semantic_hash((;before,extent=size(frame),pixels=vec(frame),menu=sort(menu),
        target=sort(target),original=sort(original),anchor,opponent,sources,
        mode=String(chosen.mode),chosen.representative,kind=String(chosen.kind),
        strict=String(chosen.strict),writes,proof,chosen.model))
end

function contact_generated(memory,frame,menu,command,equalize)
    common=A.common_forecast(memory.history,frame,command,menu)
    result=A.generated_forecast(memory.generated,memory,frame,command,common;equalize)
    A.control_reading(result)
end

"""
Return purpose-relative *requests*, never a dispatch. Supply the existing
complete candidate menu and a pure, pre-action read function. Ordinary role
eligibility, service ownership, priority and costs stay with the caller.
"""
function contact_request(memory,frame,menu,scene,before,target,original,anchor,opponent;
                         locked=true,fallback=false,offers=(),invalid=Set{String}(),
                         equalize=A.local_equalizer,binding_proof=nothing,
                         work=1<<18,proof_work=1<<18,
                         forecast=c->contact_generated(memory,frame,menu,c,equalize))
    history=memory.history
    rows=NamedTuple[]
    sources=String[]
    anchors=queries=0
    budget=Ref(proof_work)
    stop(status)=(;status,before,anchor,opponent,rows,anchors,queries,
        product=proof_work-budget[],sources,current=nothing,origins=nothing,signature=nothing)
    locked && return stop(:locked)
    fallback || return stop(:retained)
    (work<0 || proof_work<0) && return stop(:budget)
    state=contact_input(history,frame,before,menu,target,invalid)
    state==:ready || return stop(state)
    if anchor==opponent || anchor ∉ original || opponent ∉ original || !allunique(original) ||
       any(c->c[1] ∉ menu || c[1] ∉ 1:6 || (c[1]==6 ?
               !contact_inside(frame,c[2:3]) || any(>=(64),c[2:3]) : c[2:3]!=(-1,-1)),original)
        return stop(:unbound_menu)
    end
    # The continuous chain supplies origins and actuator transforms. Previously
    # settled, same-level public evidence may support a predictor read only.
    available=memory.generated.reads
    isdisjoint(available,invalid) || return stop(:withdrawn)
    push!(sources,first(history.events).change.before)
    append!(sources,[e.change.event for e in history.events])
    all(k->k in available,sources) || return stop(:missing_history)
    generated=contact_points(history,frame,menu,target,Set(original);work)
    anchors=generated.anchors
    generated.complete || return stop(:budget)
    isempty(generated.rows) && return stop(:no_contact)
    rivals=Int8[]
    dependencies=copy(available)
    for c in sort(original)
        reading=forecast(c)
        queries+=1
        check=contact_forecast(reading,c,frame,available,invalid)
        check==:ready || return stop(check)
        answer=A.control_answers(target,reading,equalize)
        if c==opponent
            rivals=answer
        elseif all(==(1),answer)
            # A refreshed original commitment can close the gap itself.
            return stop(:already_covered)
        end
    end
    bindings=legal_bindings(menu,scene)
    cache=Dict{Pixel,NamedTuple}()
    agenda=sort(menu)
    for entry in generated.rows
        c=entry.command
        permission=contact_domain(history,frame,before,bindings,offers,invalid,c,cache)
        record=(;entry...,permission...,offers=NamedTuple[])
        if permission.mode ∉ (:representative,:coordinate)
            push!(rows,merge(record,(;status=:unbound_point)))
            continue
        end
        reading=forecast(c)
        queries+=1
        check=contact_forecast(reading,c,frame,available,invalid)
        if check!=:ready
            push!(rows,merge(record,(;status=check)))
            continue
        end
        decisions=contact_alternatives(history,frame,agenda,entry,target,reading,rivals,
                                       equalize,binding_proof,budget)
        fingerprint=semantic_hash(contact_material(reading))
        push!(rows,merge(record,decisions,(;status=:queried,model=fingerprint)))
    end
    # Reject a mutable callback that settled, invalidated or moved a prefix.
    if dependencies!=memory.generated.reads || memory.history!==history ||
       contact_input(history,frame,before,menu,target,invalid)!=:ready ||
       !isdisjoint(dependencies,invalid)
        return stop(:changed)
    end
    current=contact_choice(rows;origins=false)
    origins=contact_choice(rows)
    status=isnothing(origins) ? :unsupported : :proposed
    if !isnothing(origins)
        append!(sources,sort!(collect(setdiff(dependencies,Set(sources)))))
    end
    signature=contact_signature(before,frame,menu,target,original,anchor,opponent,sources,origins)
    merge(stop(status),(;current,origins,signature))
end

# A pre-dispatch proposal can be submitted to arbitration only on explicit
# authorisation. Neither the lock nor the dispatch decision is inferred from
# a historical menu. This never alters the original object or its coverage.
function contact_candidate(plan,memory,frame,menu,scene,before,target,original,anchor,opponent;
                           locked=true,authorized=false,invalid=Set{String}(),offers=())
    (locked || !authorized || plan.status!=:proposed || plan.before!=before) && return nothing
    history=memory.history
    contact_input(history,frame,before,menu,target,invalid)==:ready || return nothing
    chosen=plan.origins
    isnothing(chosen) && return nothing
    key=chosen.command
    label=contact_signature(before,frame,menu,target,original,anchor,opponent,plan.sources,chosen)
    plan.signature==label && plan.anchor==anchor && plan.opponent==opponent || return nothing
    available=memory.generated.reads
    isdisjoint(available,invalid) && available==Set(plan.sources) || return nothing
    contact_forecast(chosen.reading,key,frame,available,invalid)==:ready || return nothing
    bindings=legal_bindings(menu,scene)
    permission=contact_domain(history,frame,before,bindings,offers,invalid,key,Dict{Pixel,NamedTuple}())
    permission.mode==chosen.mode && permission.representative==chosen.representative || return nothing
    for offer in offers
        action_key(offer.action)==key || continue
        get(offer,:probe,nothing)==permission.mode && isnothing(get(offer,:goal,nothing)) || continue
        if permission.mode==:coordinate
            control=A.transfer_button(frame,key[2:3])
            contact_coordinate(history,offer,key,before,control,invalid) &&
                return merge(offer,(contact_request=label,))
        elseif permission.mode==:representative && offer.reason=="probe_visible_object" &&
               get(offer,:candidate,nothing)==bindings[key]
            return merge(offer,(contact_request=label,))
        end
    end
    permission.mode==:representative || return nothing
    (;action=click_action(key[2:3]),probe=:representative,candidate=bindings[key],
        goal=nothing,fallback=nothing,reason="probe_visible_object",contact_request=label)
end

# Verify the winner against the final, jointly signed endpoint reading. A
# superseding commitment changes the evidence and requires a fresh request.
# This helper does not mutate the winning option or the predictor.
function contact_commit(plan,arbitration,final,memory,frame,menu,scene,before,target,original,anchor,opponent;
                        locked=true,authorized=false,invalid=Set{String}(),offers=())
    fail(status)=(;status,reading=nothing)
    plan.status==:proposed || return fail(:no_request)
    (locked || !authorized) && return fail(:withheld)
    selected=plan.origins
    choice=get(arbitration,:choice,nothing)
    winner=get(arbitration,:intervention_offer,nothing)
    if isnothing(choice) || isnothing(winner) || !hasproperty(winner,:action) ||
       action_key(winner.action)!=selected.command
        return fail(:not_selected)
    end
    candidate=contact_candidate(plan,memory,frame,menu,scene,before,target,original,anchor,opponent;
                                locked,authorized,invalid,offers)
    isnothing(candidate) && return fail(:withdrawn)
    # Different service goals can legally request exactly the same point.
    # Those dispatches are not interventions attributable to this purpose.
    winner==candidate && choice.source==:intervention && choice.ready && !choice.control &&
        choice.action==candidate.action && choice.reason==candidate.reason &&
        choice.subject==(candidate.reason,selected.command,candidate.candidate.instance,nothing,nothing,nothing) ||
        return fail(:different_task)
    contact_forecast(final,selected.command,frame,memory.generated.reads,invalid)==:ready &&
        semantic_hash(contact_material(final))==selected.model || return fail(:changed_reading)
    status=hasproperty(candidate,:common_probe) ? :accompanying : :matched
    (;status,reading=selected.reading,plan.signature,selected.proof,plan.sources)
end

# Queue an ordinary service offer without duplicating its pre-existing ticket.
# It may still lose a real arbitration, including to another task at this key.
function attach_contact!(offers,plan,args...;kwargs...)
    isnothing(offers) && return (;status=:disabled)
    item=contact_candidate(plan,args...;offers,kwargs...)
    isnothing(item) && return (;status=:withheld)
    indices=findall(option->isnothing(get(option,:goal,nothing)) &&
        option.reason==item.reason && option.action==item.action,offers)
    if isempty(indices)
        item.probe==:representative || return (;status=:missing)
        push!(offers,item)
        index=length(offers)
    else
        length(indices)==1 || return (;status=:ambiguous)
        index=only(indices)
        option=offers[index]
        hasproperty(option,:contact_request) && return (;status=:already_queued)
        merge(option,(contact_request=plan.signature,))==item || return (;status=:conflict)
        offers[index]=item
    end
    (;status=:submitted,index,plan.signature)
end
