# Rebuild a derived view exactly once between the confirmed prefix and
# the public ranking. No part of the reply is an instruction to send.
function prepare_response_prefix!(memory,knowledge,entry,attempts;locked,require_sources=true)
    obs=entry.observation
    frame=last(obs.frames)
    before=entry.event["event_id"]
    require_sources && isnothing(memory.quotient) && error("Missing operational response kernel")
    refresh_adjacent!(memory,knowledge,before;require_sources)
    histories=memory.generated.sweeps.history
    menu=copy(obs.available_actions)
    plan=locked ? AdjacentEffects.RoleOffers() :
        AdjacentEffects.propose_roles(memory,frame,menu,attempts)
    probes=locked || 6 ∉ menu ? NamedTuple[] :
        AdjacentEffects.quotient_click_candidates(memory,frame,attempts)
    points=Pixel[Base.tail(o.command) for o in plan.offers if o.command[1]==6]
    append!(points,(Base.tail(p.command) for p in probes))
    unique!(points)
    for point in points
        checkbounds(Bool,frame,point[2]+1,point[1]+1) && all(coord,point) ||
            error("Operational inverse escaped the public image")
        # The component-specific grid is checked again on the selected click.
        pixel=relative_click(point,(0,0),1)
        image=grid_to_screen((0,0),1,pixel.offset,pixel.denominator)
        !isnothing(image) && image.point==point || error("Noninvertible operational coordinate")
    end
    previous=isempty(histories) ? nothing : last(histories).event
    stamp=(;before,frame=frame_key(frame),extent=size(frame),menu,locked,previous,
           trials=length(knowledge.trials),settled=length(histories))
    (;stamp,histories,plan,probes,points)
end

function verify_response_prefix(prefix,memory,knowledge,entry,locked)
    stamp=prefix.stamp
    obs=entry.observation
    frame=last(obs.frames)
    history=memory.generated.sweeps.history
    prefix.histories===history && stamp.before==entry.event["event_id"] &&
        stamp.extent==size(frame) && stamp.frame==frame_key(frame) &&
        stamp.locked==locked && stamp.menu==obs.available_actions &&
        stamp.trials==length(knowledge.trials) && stamp.settled==length(history) &&
        stamp.previous==(isempty(history) ? nothing : last(history).event) ||
        error("Stale or crossed operational prefix")
    true
end

function role_supplier_record(index,role)
    # One record for every program in use. Compact references to its
    # original rows suffice to rebuild the answers after an interruption.
    atoms=[(index.records[e.id].change.event,e.origin) for e in role.examples]
    program=(;role.pattern,role.origins,alternatives=[string.(k) for k in role.alternatives],axes=string.(role.axes))
    exposures=unique(e.origin for e in role.examples if e.origin ∉ role.origins)
    isempty(exposures) || (program=merge(program,(exposure=only(exposures),)))
    isnothing(role.reader) || (program=merge(program,(reader=role.reader.proof,)))
    isempty(role.scope_deletions) || (program=merge(program,(scope_deletions=role.scope_deletions,)))
    length(role.alternatives)>1 && (program=merge(program,(axis_agreement=1,)))
    haskey(index.counters,:multi_window) && (program=merge(program,(membership=AdjacentEffects.role_membership(index,role),)))
    (;program...,version=semantic_hash((;program,atoms)),atoms,role.obstruction,role.deletions,
       role.unresolved,conflicts=collect(role.conflict))
end

# References are positive for a ranked proposal and negative for a
# rejected attempt. A rejected row never enters the arbitration domain.
function joint_admission(joint,index,slots,n)
    programs=NamedTuple[]
    rejected=NamedTuple[]
    order=zeros(Int,n+length(joint.rejected))
    length(joint.rank)==length(joint.retained)==n || error("Incomplete joint order")
    for (slot,i) in pairs(joint.rank)
        order[joint.retained[i]]=slot
    end
    for (j,o) in pairs(joint.excluded)
        p=get!(slots,o.role.examples) do
            push!(programs,role_supplier_record(index,o.role))
            -length(programs)
        end
        push!(rejected,(;program=p,o.origin,o.basis,o.command,o.group,positive=length(o.positive),
            negative=length(o.negative),target=semantic_hash(o.targets)))
        order[joint.rejected[j]]=-j
    end
    allunique(order) && !any(iszero,order) || error("Unbound preimage row")
    record=(;version=1,order,rejected,programs,proofs=joint.proofs)
    hasproperty(joint,:contacts) ? merge(record,(;version=2,joint.contacts)) : record
end

function admit_response_roles(prefix,memory,knowledge,entry,decision,capacity)
    stamp=prefix.stamp
    verify_response_prefix(prefix,memory,knowledge,entry,stamp.locked)
    domain=decision.click_domain
    actions=Set(action_key(row.action) for row in decision.ranked)
    all(q->q[1] in stamp.menu,actions) || error("Non-public command in ranking")
    if !isnothing(domain)
        all(p->(6,p...) in actions,domain.selected) || error("Unranked operational click")
        issubset(domain.protected,domain.selected) || error("Mandatory program click removed")
    end
    allowed=NamedTuple[]
    offers=NamedTuple[]
    programs=NamedTuple[]
    slots=IdDict{Any,Int}()
    q=memory.quotient
    index=isnothing(q) ? nothing : q.responses
    for (slot,offer) in pairs(prefix.plan.offers)
        admitted=offer.command in actions
        if !admitted
            offer.command[1]==6 && !isnothing(domain) && Base.tail(offer.command) in domain.dropped ||
                error("Unexplained operational exclusion")
        end
        p=get!(slots,offer.role.examples) do
            push!(programs,role_supplier_record(index,offer.role))
            length(programs)
        end
        # A service is an effect on a particular binding. Alternative
        # parameters remain separate proposals for this service.
        subject=(programs[p].version,offer.origin,offer.group)
        question=service_question_key(:operational,subject)
        supplier=service_question_key(:operational,(question,offer.command))
        row=(;slot,program=p,offer.origin,offer.basis,offer.command,offer.group,offer.experiment,
            offer.priority,question,supplier,admitted,positive=length(offer.positive),
            negative=length(offer.negative),target=semantic_hash(offer.targets))
        push!(offers,row)
        admitted && push!(allowed,(;row,offer,subject))
    end
    allunique(r.supplier for r in offers) || error("Duplicate operational supplier")
    probes=[(;p.command,p.prior,p.value,p.witness,admitted=p.command in actions) for p in prefix.probes]
    counts=Dict(string(k)=>v for (k,v) in prefix.plan.counts)
    census=isnothing(index) ? nothing : Dict(string(k)=>v for (k,v) in index.counters)
    # The previous optional domain and explicit capacity exclusions make
    # candidate deletion different from an ablation of the ranking signal.
    events=isnothing(index) ? String[] : String[r.change.event for r in index.records]
    reading_review=(;version=1,rows=prefix.plan.readings)
    report=(;version=1,stamp,capacity,domain,programs,offers,probes,counts,census,events,reading_review)
    if !isnothing(prefix.plan.projection) && hasproperty(prefix.plan.projection,:translations)
        report=merge(report,(translation_review=1,))
    end
    joint=prefix.plan.joint
    isnothing(joint) || (report=merge(report,(joint=joint_admission(joint,index,slots,length(offers)),)))
    !isnothing(index) && haskey(index.counters,:multi_window) && (report=merge(report,(member_version=2,)))
    (;allowed,report,actions)
end

# Goal preparation and final metering can add a fully evaluated command
# afterwards. It cannot retroactively qualify a dropped role offer.
function freeze_response_domain(admission,ranked)
    extra=sort!(collect(setdiff(Set(action_key(x.action) for x in ranked),admission.actions)))
    merge(admission.report,(;supplements=extra))
end
