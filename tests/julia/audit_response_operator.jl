# Read-only rolling-origin check. The callback receives the executed
# command but the response is not opened until after the prediction.
module OperatorReplay
include("audit_partial_public_queries.jl")
function replay(public,limit;reviews=false)
    game=pinned_source(public)
    trials=NamedTuple[]
    prior=nothing
    prediction=ablation=unguarded=uncoupled=unranked=unpainted=unshared=oneway=unplaced=undistinguished=judgment=decision=nothing
    domain_probe=nothing
    monitor=T.OperatorMonitor()
    prior_edge=without_edge=partial=nothing
    previous_repaint=ref->!isnothing(prior_edge) && prior_edge.advance==ref ? prior_edge : nothing
    function before_action(cmd)
        cmd.action["id"]==0 && return
        input=(trials,cmd.before,last(prior.observation.frames),cmd.action)
        # Freeze the population before asking the new rule for a proof. An
        # unseen click can lose an old permit without producing any proof.
        key=T.action_key(cmd.action)
        opportunity=key[1]!=6 ? "other" :
            isempty(T.response_sources(trials,cmd.before,key)) ? "fresh" : "repeat"
        undistinguished=opportunity=="fresh" ? T.freeze_response_operator(input...;previous_repaint,domains=false) : nothing
        domain_probe=(;version=2,opportunity,
            original=isnothing(undistinguished) ? nothing : (;undistinguished.status,undistinguished.scope))
        prediction=T.freeze_response_operator(input...;previous_repaint)
        without_edge=any(p->hasproperty(p,:precedent),prediction.parts) ? T.freeze_response_operator(input...) : nothing
        judgment=T.freeze_operator_judgment(monitor,prediction)
        if reviews
            decision=T.read_json(joinpath(public,"decisions",cmd.id*".json"))
            arb=get(decision,"task_arbitration",nothing)
            judgment=T.paired_operator_judgment(monitor,prediction,nothing,trials,input[3],IdDict();arbitration=arb,previous_repaint)
        end
        # A rolling replay has no active publication chain. Use the frozen
        # public prefix as the epoch and the canonical solver as the parent.
        judgment=T.project_operator(()->nothing,monitor,judgment,prediction,T.response_digest(cmd.before))
        judgment=T.regulate_operator(monitor,judgment)
        ablation=T.freeze_response_operator(input...;previous_repaint,route=false)
        uncoupled=any(p->p.kind=="companion",prediction.parts) ? T.freeze_response_operator(input...;previous_repaint,companions=false) : nothing
        ranked=any(prediction.parts) do p
            exposure=get(p,:exposure,p)
            !isnothing(get(exposure,:stroke,nothing)) && !isnothing(exposure.stroke.ranking)
        end
        shared=any(p->hasproperty(get(p,:exposure,(;)),:shared),prediction.parts)
        unplaced=any(p->p.kind=="placement",prediction.parts) ? T.freeze_response_operator(input...;previous_repaint,placement=false) : nothing
        oneway=any(p->p.kind=="reversible",prediction.parts) ? T.freeze_response_operator(input...;previous_repaint,reversible=false) : nothing
        unshared=shared ? T.freeze_response_operator(input...;previous_repaint,shared_clock=false) : nothing
        unpainted=any(p->p.kind=="recolor",prediction.parts) ? T.freeze_response_operator(input...;previous_repaint,repaint=false) : nothing
        unranked=ranked ? T.freeze_response_operator(input...;previous_repaint,rank_duration=false) : nothing
        partial=isnothing(prediction.contact) ? nothing :
            T.freeze_response_operator(input...;previous_repaint,complete_contacts=false)
        unguarded=isnothing(prediction.contact) ? nothing : T.freeze_response_operator(input...;previous_repaint,contacts=false)
    end
    each_receipt(public,limit;before_action) do entry
        action=entry.event["action"]
        if action["id"]==0
            empty!(trials)
            prior_edge=nothing
        else
            pattern=T.receipt_pattern(prior,entry)
            check=T.settle_response_operator(prediction,prior,entry,pattern)
            feedback=T.settle_operator_judgment(judgment,check,pattern,action)
            T.observe_operator!(monitor,feedback)
            comparisons=nothing
            if reviews
                raw=T.read_json(joinpath(public,"checks",entry.event["command_ref"]*".json"))
                raw["operator_judgment"]=feedback
                scoped=T.compare_window_requests(decision,raw)
                isempty(scoped) || (comparisons=scoped)
            end
            alternative=T.settle_response_operator(ablation,prior,entry,pattern)
            contact_removed=isnothing(unguarded) ? nothing : T.settle_response_operator(unguarded,prior,entry,pattern)
            companion_removed=isnothing(uncoupled) ? nothing : T.settle_response_operator(uncoupled,prior,entry,pattern)
            domain_removed=isnothing(undistinguished) ? nothing : T.settle_response_operator(undistinguished,prior,entry,pattern)
            edge_removed=isnothing(without_edge) ? nothing : T.settle_response_operator(without_edge,prior,entry,pattern)
            placement_removed=isnothing(unplaced) ? nothing : T.settle_response_operator(unplaced,prior,entry,pattern)
            inverse_removed=isnothing(oneway) ? nothing : T.settle_response_operator(oneway,prior,entry,pattern)
            shared_removed=isnothing(unshared) ? nothing : T.settle_response_operator(unshared,prior,entry,pattern)
            repaint_removed=isnothing(unpainted) ? nothing : T.settle_response_operator(unpainted,prior,entry,pattern)
            duration_removed=isnothing(unranked) ? nothing : T.settle_response_operator(unranked,prior,entry,pattern)
            partial_guard=isnothing(partial) ? nothing : T.settle_response_operator(partial,prior,entry,pattern)
            println(T.JSON.json((;game,action,prediction,check,alternative,partial_guard,contact_removed,companion_removed,duration_removed,repaint_removed,shared_removed,inverse_removed,placement_removed,domain_probe,domain_removed,edge_removed,judgment,feedback,comparisons,
                removed=[(;p.kind,p.mode,paid=[a.paid for a in get(p,:attempts,())]) for p in ablation.parts])))
            flush(stdout)
            if pattern.boundary==:continuous && action["id"]!=7 && entry.observation.state=="NOT_FINISHED"
                sample=(;event_id=pattern.event,before_id=pattern.before,action=action["id"],
                    before=last(prior.observation.frames),after=last(entry.observation.frames))
                push!(trials,(;sample,action,effects=(;pattern)))
            else
                prior_edge=T.advancing_repaint(entry.event,prior.observation,entry.observation,prediction)
                empty!(trials)
            end
        end
        prior=entry
    end
end
if abspath(PROGRAM_FILE)==@__FILE__
    reviews=first(ARGS)=="--reviews"
    offset=1+Int(reviews)
    limit=parse(Int,ARGS[offset])
    foreach(p->replay(p,limit;reviews),ARGS[offset+1:end])
end
end
