# Offline replay only. The public request is made available to the reader
# before the response. One line is flushed before any of its labels are read.
include("v21_order_knowledge.jl")

function transition_trace(public,limit;propose=(s,p)->p,receive=(s,o,p,r)->nothing)
    game=pinned_source(public)
    state=history=previous=nothing
    request=packet=offer=nothing
    function before(q)
        request=packet=offer=nothing
        T.guard_command(q.action["id"]) || return
        prior=previous.observation
        frame=last(prior.frames)
        scene=T.rebind_scene(frame)
        request=T.preaction_orders(history,prior,q.action,q.before,scene)
        packet=T.transition_inputs!(state,request,frame,scene)
        offer=propose(state,packet)
    end
    each_receipt(public,limit;before_action=before) do entry
        obs=entry.observation
        obs.game_id==game || error("Changed source game")
        event=entry.event["event_id"]
        if isnothing(history)
            obs.action["id"]==0 || error("Missing initial RESET")
            history=T.RebindingHistory(game,event)
            state=T.TransitionHistory(game,event)
        else
            rows=T.settle_role_orders!(history,request,previous.observation,entry)
            if isnothing(request)
                T.transition_boundary!(state,entry.event["before_ref"],event)
            else
                group=paid_order_group(public,rows)
                receipt=T.settle_transition_inputs!(state,packet,last(previous.observation.frames),rows,group)
                receive(state,offer,packet,receipt)
            end
        end
        previous=entry
    end
    isnothing(state.pending) || error("Unpaid transition inputs")
    return (;game,actions=length(state.payments))
end

function transition_training(public,limit)
    rows=NamedTuple[]
    receive(s,o,p,r)=append!(rows,T.transition_rows(p,r))
    summary=transition_trace(public,limit;receive)
    return (;summary.game,rows)
end

function transition_fold(io,public,limit,sources)
    game=pinned_source(public)
    external=Iterators.flatten(s.rows for s in sources if T.order_game(s.game)!=T.order_game(game))
    price(t)=(elapsed_ns=T.compression_ns(t),allocated=t.bytes)
    init=@timed T.transition_study(T.transition_library(game,external))
    study=init.value
    function emit(kind,value,t)
        println(io,T.JSON.json((;kind,value,price=price(t))))
        flush(io)
    end
    emit(:library,study.manifest,init)
    function propose(state,packet)
        t=@timed T.transition_trial!(study,state,packet)
        emit(:before,t.value,t)
        return t.value
    end
    function receive(state,offer,packet,receipt)
        t=@timed T.transition_paid!(study,state,offer,receipt)
        emit(:after,t.value,t)
    end
    summary=transition_trace(public,limit;propose,receive)
    isempty(study.pending) && length(study.payments)==summary.actions || error("Unpaid predictions")
    println(T.JSON.json((;summary...,rows=length(study.library.rows),plans=length(study.library.plans),
        retired=length(study.retired))))
    flush(stdout)
end

function transition_studies(out,limit,paths)
    !ispath(out) && length(paths)>1 && allunique(T.order_game.(pinned_source.(paths))) ||
        error("Use new output and different families")
    collection=@timed [transition_training(p,limit) for p in paths]
    open(out,"w") do io
        println(io,T.JSON.json((;kind=:training,version=1,limit,inputs=length(paths),
            elapsed_ns=T.compression_ns(collection),allocated=collection.bytes)))
        for public in paths
            transition_fold(io,public,limit,collection.value)
        end
    end
end
abspath(PROGRAM_FILE)==(@__FILE__) && transition_studies(ARGS[1],parse(Int,ARGS[2]),ARGS[3:end])
