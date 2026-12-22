using Test, TddESCat

# Recreate the role from the public images before asking whether a recorded
# unbound proposal had two eligible earlier stationary trials.
function audit_stationary_prefix(path)
    T=TddESCat
    store=T.RunStore(path)
    spatial=T.SpatialLearning()
    observations=Dict{String,T.PublicEffects}()
    previous=nothing
    meters=T.MeterContext()
    rows=NamedTuple[]
    for entry in T.recover_run(store;read_only=true)
        event=entry.event
        ref=event["event_id"]
        if event["action"]["id"]==0
            if !isnothing(previous) && (previous.observation.state!="NOT_FINISHED" ||
                    previous.observation.levels_completed!=entry.observation.levels_completed)
                spatial=T.rebind_spatial(spatial,last(entry.observation.frames),ref)
                meters=T.MeterContext()
            end
            previous=entry
            continue
        end
        name=event["command_ref"]*".json"
        decision=T.read_json(T.store_path(store,"decisions",name))
        prior=previous.observation
        offer=get(decision,"spatial_baseline",get(decision,"spatial_experiment",nothing))
        existing=get(decision,"spatial_probe_review",nothing)
        if !isnothing(existing) || (!isnothing(offer) && offer["reason"]=="test_unbound_spatial_action")
            id=isnothing(existing) ? offer["id"] : existing["basis"]["id"]
            proposal=T.spatial_unbound(spatial,T.locate_role(last(prior.frames),spatial),[id],prior)
            @test !isnothing(proposal)
            if isnothing(existing)
                @test collect(proposal.role)==offer["role"]
                @test proposal.probe_scope==get(offer,"probe_scope",nothing)
            end
            input=T.stationary_opportunity(spatial,proposal,prior,event["before_ref"])
            basis=T.stationary_probe_basis(spatial,proposal,prior,observations)
            push!(rows,(;ref,input,basis,reported=!isnothing(existing)))
        end
        if prior.levels_completed==entry.observation.levels_completed
            effects=T.observed_effects(previous,entry;meters)
            observations[ref]=effects
            T.observe_spatial!(spatial,previous,entry,effects)
        else
            spatial=T.rebind_spatial(spatial,last(entry.observation.frames),ref)
        end
        previous=entry
    end
    return (;path,rows)
end

@testset "从公开图像重建静止依据与未报机会" begin
    output,paths=ARGS
    ispath(output) && error("Refusing to replace a previous census")
    open(output,"w") do io
        for path in readlines(paths)
            row=audit_stationary_prefix(path)
            println(io,TddESCat.JSON.json(row))
            flush(io)
        end
    end
end
