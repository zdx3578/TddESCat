"""
Online spatial experiment over a length-prefixed public response stream.
Only a confirmed observation can advance the reader. It has no game API,
replay input, imported route, or authority to issue a control grant.
"""
function run_spatial_session(game,input::IO,output::IO;all_levels=true)
    control,spatial,meters=VisualControl(),SpatialLearning(),MeterContext()
    prior=regions=ticket=choice=nothing
    attempts=Dict{Int,Int}()
    origin=nothing
    id=0
    index=0
    while !eof(input)
        index+=1
        raw=read(input,parse(Int,readline(input)))
        action=Dict("id"=>id)
        obs=validate_response(raw,game,isnothing(prior) ? nothing : prior.observation.guid,action)
        digest=content_hash(raw)
        ref=string(index,"-",digest)
        event=Dict("event_id"=>ref,"before_ref"=>isnothing(prior) ? nothing : prior.event["event_id"],
            "response_blob"=>digest,"action"=>action,"completion"=>"confirmed",
            "frame_count"=>length(obs.frames),"sequence"=>index+1)
        entry=(;event,observation=obs)
        advanced=!isnothing(prior) && obs.levels_completed>prior.observation.levels_completed
        if (advanced && !all_levels) || obs.state=="WIN" || (!all_levels && obs.state!="NOT_FINISHED")
            terminal=(;ref,advanced,obs.state,obs.levels_completed)
            if all_levels && !isnothing(prior) && id!=0
                contact=observe_visual_contact!(control,spatial,prior,entry)
                terminal=merge(terminal,(outcome=isnothing(contact) ? nothing : contact.outcome,))
            end
            println(output,JSON.json(terminal))
            flush(output)
            return
        end
        after_regions=receipt_regions(entry;previous=prior,previous_regions=regions)
        move=feedback=outcome=nothing
        if isnothing(prior)
            origin=last(obs.frames)
        elseif id==0
            obs.full_reset===false || error("Failure retry must preserve session")
            if last(obs.frames)==origin && !isnothing(locate_role(last(obs.frames),spatial))
                begin_visual_attempt!(control)
            else
                begin_visual_level!(control,spatial)
                spatial=rebind_spatial(spatial,last(obs.frames),ref)
                empty!(attempts)
            end
            origin=last(obs.frames)
        elseif all_levels && !advanced && obs.state=="NOT_FINISHED" &&
                visual_attempt_boundary(control,spatial,origin,last(prior.observation.frames),last(obs.frames))
            begin_visual_attempt!(control)
        else
            effects=observed_effects(prior,entry;meters,before_regions=regions,after_regions)
            contact=observe_visual_contact!(control,spatial,prior,entry)
            outcome=isnothing(contact) ? nothing : contact.outcome
            if advanced
                origin=last(obs.frames)
                begin_visual_level!(control,spatial)
                spatial=rebind_spatial(spatial,last(obs.frames),ref)
                empty!(attempts)
            else
                move=observe_spatial!(spatial,prior,entry,effects)
                update_contact_sites!(control,spatial,entry)
                observe_visual!(control,spatial,prior,entry,move,effects)
                if !isnothing(control.field) && !isnothing(get(something(choice,(;)),:expected,nothing))
                    actual=visual_value(last(obs.frames),control.field)
                    ok=!isnothing(move) && move.after==choice.destination && choice.expected==actual
                    feedback=(;actual,verdict=ok ? "supported" : "refuted")
                end
                settle_visual_plan!(control,ticket,choice,obs,move,feedback;event,boundary=receipt_query_boundary(prior.observation,obs),preparation_version=2)
            end
        end
        if obs.state=="GAME_OVER"
            if !may_retry_visual_attempt!(control,spatial,obs.levels_completed)
                println(output,JSON.json((;ref,advanced,obs.state,obs.levels_completed)))
                flush(output)
                return
            end
            prior,regions=entry,after_regions
            id=0
            println(output,JSON.json((;ref,advanced,id,obs.levels_completed,reason="retry_with_new_evidence",
                revisions=length(control.exhausted_evidence))))
            flush(output)
            continue
        end
        all_levels && meter_context!(meters,obs)
        ids=sort!(filter(!=(6),obs.available_actions);by=a->(get(attempts,a,0),a))
        isempty(ids) && error("No non-coordinate public command")
        decision=(budget_experiment=all_levels,ranked=[(action=Dict("id"=>a),) for a in ids],)
        refresh_visual_facts!(control,spatial,obs,ref)
        goal=all_levels ? learned_advancement(control,obs.action["id"],ref) : nothing
        ticket=peek_visual_plan(control,spatial,obs,decision,ref;preparation_version=2,goal)
        choice=isnothing(ticket.proposal) ? spatial_experiment(spatial,obs,decision;regions=after_regions) : ticket.proposal
        id=isnothing(choice) ? first(ids) : choice.id
        id in ids || error("out of domain")
        attempts[id]=get(attempts,id,0)+1
        prior,regions=entry,after_regions
        here=locate_role(last(obs.frames),spatial)
        signal=isnothing(control.field) ? nothing : visual_value(last(obs.frames),control.field)
        targets=sort!(collect(keys(control.targets)))
        budget=all_levels ? experimental_budget(control,last(obs.frames)) : nothing
        summary=isnothing(budget) ? nothing : (rate=only(budget.scopes).rate,gains=length(budget.gains),
            charge=resource_readings(budget,last(obs.frames)),hypothesis=true,
            observations=length(only(budget.scopes).reads))
        clock=all_levels ? scene_clock(control.scene,spatial) : nothing
        tracking=isnothing(clock) ? nothing : (;clock.period,control.scene.tick,control.attempt_epoch,
            unbound=count(isnothing,values(clock.moving)),active=length(clock.moving),remaining=first.(contact_facts(control,id).remaining))
        answer=(;ref,advanced,id,here,signal,outcome,targets,choice,summary)
        println(output,JSON.json(all_levels ? (;answer...,obs.levels_completed,tracking) : answer))
        flush(output)
    end
end
