# Join a concrete click to the exact visible component, including its
# relative contact point. An unchanged coordinate on a new support starts
# another question. A click can observe an effect without causing it.
function register_click_query!(agenda,obs,decision,meters,action,view;endpoint=(),service=nothing,selected=false)
    batch=decision.query_batch
    (batch.transfer || action["id"]!=6 || 6 ∉ obs.available_actions) && return
    point=action_key(action)[2:3]
    all(coord,point) || throw(ArgumentError("Incomplete public click"))
    target=click_binding_site(view,point)
    site=merge(target,(kind=String(target.kind),))
    request=(;use="local_effect",batch.level,action,window="final",site)
    id=semantic_hash(request)
    haskey(batch.attempts,id) && return batch.attempts[id]
    if target.kind!=:object
        selected || return
        binding=(;action,reason="click_role_unproved",producers=String[],reads=String[],
            rejections=(),readers=String[])
    else
        binding=query_binding!(agenda,obs,decision,meters,action,())
        if !selected && binding.reason=="missing_target_producer"
            prior=get(agenda.query_heads,id,nothing)
            binding=query_endpoint_source!(batch,binding,prior,endpoint,service)
        end
    end
    return register_blocked_query!(agenda,batch,request,(owner="relation",),[binding],binding.reason)
end

# Before arbitration, use current demands, concrete endpoint contrasts
# and the first ranked object. Never expand the 4096 protocol addresses.
# A different final selection can open a question only for a future round.
function offer_click_queries!(agenda,obs,decision,meters,view,endpoint,service,offers)
    (isnothing(view) || 6 ∉ obs.available_actions || decision.query_batch.transfer) && return
    actions=Dict{PublicActionKey,Any}()
    for p in Iterators.flatten((offers,endpoint))
        key=action_key(p.action)
        key[1]==6 && (actions[key]=p.action)
    end
    for row in decision.ranked
        a=row.action
        a["id"]==6 || continue
        key=action_key(a)
        click_binding_class(view,key[2:3])==:object || continue
        actions[key]=a
        break
    end
    for key in sort!(collect(keys(actions)))
        click_binding_class(view,key[2:3])==:object || continue
        register_click_query!(agenda,obs,decision,meters,actions[key],view;endpoint,service)
    end
end
