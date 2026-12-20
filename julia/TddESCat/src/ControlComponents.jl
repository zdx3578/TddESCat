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

function control_components(use,answer,before,after,event,inputs,stability)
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
    return (;version=1,answer.event,use.before_ref,action=event["action"],use.question,use.scope,
        answer.participation,answer.group,answer.source_outside,binding,ports,joint,preparation,progress,
        continuation,continuation_status=isnothing(continuation) ? :not_requested : :pending,
        authorization=!isnothing(answer.admitted),revoked=!isnothing(answer.withdrawal))
end
