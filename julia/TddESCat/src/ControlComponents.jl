# Every field is a separate observation of one frozen use. Availability
# of another action cannot serve as an observation of its consequences.
function control_binding_result(use,answer,stability)
    r=get(use,:object_requirement,nothing)
    if isnothing(r)
        if use.definition.owner==:spatial
            return isnothing(get(answer.result,:final,nothing)) ? :unread : :located
        end
        return :not_required
    end
    (r.missing || isnothing(stability)) && return :unread
    rows=filter(x->x.question==use.question,stability.rows)
    length(rows)==1 || return :unread
    x=only(rows)
    x.event==answer.event && x.source==r.source && x.scope==r.scope &&
        x.version==r.version && x.action==r.action && r.before_ref==use.before_ref ||
        error("Control component lost the frozen object")
    isempty(x.missing) && x.source_outside && x.result in ("supported","refuted") || return :unread
    return Symbol(x.result)
end

# The consumer of a single path reads its original frozen action. A
# disjunction can supply a command only through its observed branch.
function goal_next_action(expected,answer)
    hasproperty(expected,:branches) || return expected.next_action
    return answer.status==:supported ? answer.result.next_action : nothing
end

function goal_authority_active()
    !isnothing(NativeActionCategory.CHANNEL[]) && return true
    isnothing(LIVE_AUTHORITY[]) || error("Live continuation lost its native worker")
    false
end

goal_verdict(status)=status===:supported ? 1 : status===:refuted ? 2 : 0

function native_goal_outcome(row)
    answer=authority_request(23,(row,)).reply
    results=row[1]==1 ? (:not_selected,:withdrawn,:suspended,:pending) :
        (:unread,:conflict,:refuted,:supported,:continued)
    length(answer)==3 && answer[1]==23 && answer[2]==row[1] && answer[3] in eachindex(results) ||
        error("Invalid native successor result")
    results[answer[3]]
end

function control_successor(use,answer,after)
    target=get(use.definition,:target,nothing)
    expected=use.definition.owner==:public_goal && !isnothing(target) ? get(target,:successor,nothing) : nothing
    isnothing(expected) && return (;request=nothing,continuation=nothing,continuation_status=:not_requested)
    branch=hasproperty(expected,:branches)
    planned=branch ? get(answer.result,:next_action,nothing) : expected.next_action
    if branch
        ports=answer.result.indices
        observed=filter(b->any(in(ports),b.indices),expected.branches)
        isempty(observed)==isnothing(planned) &&
            all(b->b.successor.next_action==planned,observed) &&
            Set(ports)==Set(i for b in observed for i in b.indices) ||
            error("Unobserved branch supplied a continuation")
    end
    continuation=goal_next_action(expected,answer)
    available=!isnothing(continuation) && after.state=="NOT_FINISHED" &&
        continuation["id"] in after.available_actions
    status=if goal_authority_active()
        native_goal_outcome((1,Int(answer.participation==:dispatch),goal_verdict(answer.status),Int(available),0,0,0))
    else
        answer.participation!=:dispatch ? :not_selected :
            answer.status==:refuted ? :withdrawn :
            answer.status!=:supported || !available ? :suspended : :pending
    end
    request=(;kind=branch ? :branch : :single,planned,available)
    return (;request,continuation,continuation_status=status)
end

# Keep only the outstanding obligation and its exact ballot membership
# on the immutable receipt ticket. A coincident command is not an adoption.
function frozen_goal_offer(recheck,arb)
    linked=filter(p->hasproperty(p,:goal_continuation),arb.candidates)
    length(linked)<=1 || error("Ambiguous continuation offers")
    link=recheck.link
    offer=if !isempty(linked)
        p=only(linked)
        p.goal_continuation.previous==link.event && p.goal_continuation.root_command==link.root_command &&
            p.action==link.next_action && link.status==:supported ||
            error("Continuation is detached from its goal")
        (;p.question,p.action,p.ready,voting=p.question in arb.ranking_ready)
    end
    return (;link,recheck.reason,offer)
end

function settle_goal_offer(frozen,pending,choice,event,progress)
    (;link,offer,reason)=frozen
    link==pending ||
        error("Goal payment lost its frozen predecessor")
    chosen=!isnothing(offer) && choice.question==offer.question
    withdrawn=reason=="goal_permission_withdrawn"
    disposition=if goal_authority_active()
        offered=!isnothing(offer)
        command(a)=isnothing(a) ? 0 : authority_id(response_digest(a))
        row=(goal_verdict(link.status),Int(offered && offer.ready),Int(offered && offer.voting),
            offered ? authority_id(offer.question) : 0,authority_id(choice.question),Int(choice.source==:public_goal),
            command(choice.action),command(link.next_action),offered ? command(offer.action) : 0,Int(withdrawn),
            authority_id(event["before_ref"]),authority_id(link.event),command(event["action"]),authority_id(event["event_id"]))
        answer=authority_request(22,(row,)).reply
        length(answer)==2 && answer[1]==22 && answer[2] in 1:4 || error("Invalid native goal offer")
        (:withdrawn,:suspended,:issued,:switched)[answer[2]]
    else
        event["before_ref"]==link.event!=event["event_id"] && event["action"]==choice.action ||
            error("Goal payment lost its frozen predecessor")
        eligible=!isnothing(offer) && offer.ready && offer.voting
        chosen && !(eligible && choice.source==:public_goal && choice.action==link.next_action) &&
            error("Goal command does not serve the confirmed continuation")
        !isnothing(offer) && (withdrawn || link.status!=:supported || offer.action!=link.next_action) &&
            error("Unconfirmed continuation entered ranking")
        link.status==:refuted || withdrawn ? :withdrawn : !eligible ? :suspended : chosen ? :issued : :switched
    end
    return (;version=1,link.root_command,previous=link.event,link.scope,link.next_action,reason,offer,
        disposition,event=event["event_id"],choice.question,action=event["action"],
        progress=chosen ? progress : :unread)
end

function control_components(use,answer,before,after,event,inputs,stability;version=1)
    version in (1,2) || error("Unknown control component version")
    answer.event==event["event_id"] && answer.question==use.question &&
        answer.scope==use.scope && use.before_ref==event["before_ref"] &&
        use.definition.action==event["action"]==after.action ||
        error("Control component changed its paid intervention")
    boundary=receipt_query_boundary(before,after)
    progress=boundary.reason in (:continuous,:level_boundary) ?
        (after.state=="WIN" || boundary.advanced ? :advanced : :unchanged) : :unread
    required=get(answer.result,:indices,collect(eachindex(use.ports)))
    allunique(required) && all(i->strict_integer(i) && i in eachindex(use.ports),required) ||
        error("Unknown branch port")
    ports=map(eachindex(use.ports)) do i
        port=use.ports[i]
        # A joint refutation must never overwrite the independent observation
        # of a sibling. Unselected alternatives receive no observation at all.
        if i ∉ required
            return (;index=i,port.kind,port.query,status=:outside_branch)
        end
        single=only(control_port_results((port,),inputs.effects,inputs.endpoints,answer.event))
        return (;index=i,port.kind,port.query,single.status)
    end
    selected=[use.ports[i].query for i in required]
    covered=!isempty(selected) && allunique(selected) && all(!isnothing,selected) &&
        length(answer.ports)==length(selected) && Set(p.query for p in answer.ports)==Set(selected)
    joint=isempty(use.ports) ? :not_required :
        any(p->p.status==:refuted,answer.ports) || any(p->p.status==:refuted,ports) ? :refuted :
        !answer.scope_conflict && covered && all(p->p.status==:supported,answer.ports) &&
            all(i->ports[i].status==:supported,required) ? :supported : :unread
    binding=control_binding_result(use,answer,stability)
    preparation=get(answer.result,:preparation,nothing)
    continuation=get(answer.result,:next_action,nothing)
    result=(;version,answer.event,use.before_ref,action=event["action"],use.question,use.scope,
        answer.participation,answer.group,answer.source_outside,binding,ports,joint,preparation,progress,
        continuation,continuation_status=isnothing(continuation) ? :not_requested : :pending,
        authorization=!isnothing(answer.admitted),revoked=!isnothing(answer.withdrawal))
    return version==1 ? result : merge(result,control_successor(use,answer,after))
end
