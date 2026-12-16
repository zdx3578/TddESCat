# A separate ablation reader. It has no access to the validator's replay actions.
using TddESCat
const T=TddESCat

function run_reader()
    game=only(ARGS)
    control,spatial,meters=T.VisualControl(),T.SpatialLearning(),T.MeterContext()
    prior=regions=ticket=choice=nothing
    attempts=Dict{Int,Int}()
    id=0
    index=0
    while !eof(stdin)
        index+=1
        raw=read(stdin,parse(Int,readline(stdin)))
        action=Dict("id"=>id)
        obs=T.validate_response(raw,game,isnothing(prior) ? nothing : prior.observation.guid,action)
        digest=T.content_hash(raw)
        ref=string(index,"-",digest)
        event=Dict("event_id"=>ref,"before_ref"=>isnothing(prior) ? nothing : prior.event["event_id"],
            "response_blob"=>digest,"action"=>action,"completion"=>"confirmed",
            "frame_count"=>length(obs.frames),"sequence"=>index+1)
        entry=(;event,observation=obs)
        advanced=!isnothing(prior) && obs.levels_completed>prior.observation.levels_completed
        if advanced || obs.state!="NOT_FINISHED"
            println(T.JSON.json((;ref,advanced,obs.state,obs.levels_completed)));flush(stdout)
            return
        end
        after_regions=T.receipt_regions(entry;previous=prior,previous_regions=regions)
        move=feedback=outcome=nothing
        if !isnothing(prior)
            effects=T.observed_effects(prior,entry;meters,before_regions=regions,after_regions)
            contact=T.observe_visual_contact!(control,spatial,prior,entry)
            outcome=isnothing(contact) ? nothing : contact.outcome
            move=T.observe_spatial!(spatial,prior,entry,effects)
            T.update_contact_sites!(control,spatial,entry)
            T.observe_visual!(control,spatial,prior,entry,move,effects)
            if !isnothing(control.field) && !isnothing(get(something(choice,(;)),:expected,nothing))
                actual=T.visual_value(last(obs.frames),control.field)
                ok=!isnothing(move) && move.after==choice.destination && choice.expected==actual
                feedback=(;actual,verdict=ok ? "supported" : "refuted")
            end
            T.settle_visual_plan!(control,ticket,choice,obs,move,feedback;event,boundary=T.receipt_query_boundary(prior.observation,obs),preparation_version=2)
        end
        ids=sort!(filter(!=(6),obs.available_actions);by=a->(get(attempts,a,0),a))
        isempty(ids) && error("No non-coordinate public command")
        decision=(ranked=[(action=Dict("id"=>a),) for a in ids],)
        T.refresh_visual_facts!(control,spatial,obs,ref)
        ticket=T.peek_visual_plan(control,spatial,obs,decision,ref;preparation_version=2)
        choice=isnothing(ticket.proposal) ? T.spatial_experiment(spatial,obs,decision;regions=after_regions) : ticket.proposal
        id=isnothing(choice) ? first(ids) : choice.id
        id in ids || error("out of domain")
        attempts[id]=get(attempts,id,0)+1
        prior,regions=entry,after_regions
        here=T.locate_role(last(obs.frames),spatial)
        signal=isnothing(control.field) ? nothing : T.visual_value(last(obs.frames),control.field)
        targets=sort!(collect(keys(control.targets)))
        println(T.JSON.json((;ref,advanced,id,here,signal,outcome,targets,choice)))
        flush(stdout)
    end
end
run_reader()
