# A read-only pre-dispatch reconstruction. Only prior receipts are
# available when a probe is emitted. A selected game outcome is never
# inferred from the outcome of another command.
module SlotProbeReplay
include("audit_partial_public_queries.jl")
function replay(public,limit;composition=false)
    game=pinned_source(public)
    entries=Dict{String,Any}()
    outcomes=NamedTuple[]
    trials=NamedTuple[]
    index=IdDict()
    cache=Dict{String,Any}()
    function freeze(cmd)
        cmd.action["id"]==0 && return
        obs=entries[cmd.before].observation
        f=last(obs.frames)
        scene=T.intervention_scene(f,T.public_components(f))
        offers=NamedTuple[(;candidate=c,action=T.click_action(c.point),reason="probe_visible_object") for c in scene]
        T.bind_slot_probes!(offers,outcomes,obs,trials,cmd.before,index,cache,ref->entries[ref];composition,scene)
        selected=[(;p.action,p.slot_probes) for p in offers if hasproperty(p,:slot_probes)]
        result=(;game,cmd.before,cmd.sequence,selected,version=T.SLOT_PROBE_VERSION)
        if composition
            probes=[(;p.action,p.permutation_probe) for p in offers if hasproperty(p,:permutation_probe)]
            result=merge(result,(;probes,plan_version=T.PERMUTATION_PLAN_VERSION))
        end
        println(T.JSON.json(result))
    end
    each_receipt(public,limit;before_action=freeze) do e
        entries[e.event["event_id"]]=e
        action=e.event["action"]
        if action["id"]==0
            empty!(trials)
        else
            prior=entries[e.event["before_ref"]]
            pattern=T.receipt_pattern(prior,e)
            proof=T.witnessed_slot_progress(prior,e,ref->entries[ref])
            a=isnothing(proof) ? nothing : T.slot_preparation(proof)
            if !isnothing(a)
                push!(outcomes,(slot_progress=proof,slot_preparation=a,event=pattern.event,before=pattern.before))
            end
            if pattern.boundary==:continuous && action["id"]!=7 && e.observation.state=="NOT_FINISHED"
                sample=(;event_id=pattern.event,before_id=pattern.before,action=action["id"],
                    before=last(prior.observation.frames),after=last(e.observation.frames))
                push!(trials,(;sample,action,effects=(;pattern)))
            else
                empty!(trials)
            end
        end
    end
end
if abspath(PROGRAM_FILE)==@__FILE__
    composition=first(ARGS)=="--composition"
    args=composition ? ARGS[2:end] : ARGS
    foreach(p->replay(p,parse(Int,first(args));composition),args[2:end])
end
end
