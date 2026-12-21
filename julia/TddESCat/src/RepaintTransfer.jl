# A transition can expose a final, isolated tile edit before replacing the
# whole scene. Keep that witnessed edge distinct from the current trial
# domain. It is not a prediction of a level change or of a colour cycle.
function advancing_repaint(event,prior,result,contract)
    action=event["action"]
    action["id"]==6 && prior.game_id==result.game_id && prior.guid==result.guid &&
        result.levels_completed==prior.levels_completed+1 && length(result.frames)>1 || return nothing
    !isnothing(contract) && response_field(contract,:status)=="forecast" &&
        response_field(contract,:before)==event["before_ref"] &&
        Tuple(response_field(contract,:command))==action_key(action) || return nothing
    edits=filter(p->response_field(p,:kind)=="recolor",response_field(contract,:parts))
    length(edits)==1 || return nothing
    effect=only(edits)
    isnothing(response_field(effect,:precedent)) || return nothing
    sources=response_field(effect,:sources)
    length(unique(sources))>=2 || return nothing
    box=Tuple(response_field(effect,:box))
    x,y,w,h,ink=box
    color=Int(response_field(effect,:color))
    color!=ink && pulse_center(box)==action_key(action)[2:3] || return nothing
    old,new=last(prior.frames),first(result.frames)
    size(old)==size(new) && response_rect_value(old,x,y,w,h)==ink &&
        response_rect_value(new,x,y,w,h)==color &&
        length(response_edits(old,new))==w*h || return nothing
    return (;advance=event["event_id"],before=event["before_ref"],level=prior.levels_completed,
        box,color,sources=String[sources...])
end

function read_repaint_precedent(store,ref)
    event=experiment_event(store,ref)
    event["action"]["id"]==6 || return nothing
    result=experiment_entry(store,event).observation
    length(result.frames)>1 || return nothing
    prior=experiment_entry(store,experiment_event(store,event["before_ref"])).observation
    result.levels_completed==prior.levels_completed+1 || return nothing
    decision=read_public_decision(store,event["command_ref"]*".json")
    decision["command_id"]==event["command_ref"] && decision["action"]==event["action"] &&
        decision["before_ref"]==event["before_ref"] || error("Detached repaint source")
    return advancing_repaint(event,prior,result,get(decision,"response_operator",nothing))
end

function transfer_repaint(lookup,seed,box,members,boxes)
    isnothing(lookup) && return nothing
    old=lookup()
    !isnothing(old) && old.box[3:5]==box[3:5] || return nothing
    domain=Set((seed,box[5],old.color))
    length(domain)==3 || return nothing
    # The strip certifies only a common vocabulary. Its order supplies
    # neither the successor nor the cost of the next step.
    strip=distinct_alphabet(boxes,domain,b->b ∉ members)
    (isnothing(strip) || ismissing(strip)) && return nothing
    return (;old...,strip)
end
