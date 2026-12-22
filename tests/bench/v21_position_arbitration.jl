# Same paid intervention history for every arm. Ranking is rebuilt from
# observed relation and intervention history, independent of the issued
# command. This is a controlled reader replay, not a fresh solver run.
include("v21_phase_rebinding.jl")

function position_arbitration(public,limit,sources)
    game=pinned_source(public)
    training=Iterators.flatten(rs for (g,rs) in sources if T.order_game(g)!=T.order_game(game))
    config=TOML.parsefile(joinpath(ROOT,"config/v21_role_vectors.toml"))
    library=T.order_transfer_library(game,training)
    index=T.RolePhaseIndex(config["symbols"])
    for rows in values(library.rows),row in rows
        isnothing(row.value) || T.index_phase_role!(index,row)
    end
    agenda=T.RelationAgenda()
    memory=T.InterventionMemory()
    knowledge=T.OnlineKnowledge()
    attempts=Dict{T.PublicActionKey,Int}()
    commands=Int[]
    bank=history=prior=decision=trials=request=pending=nothing
    steps=0
    println(T.JSON.json((;kind="prefix",public,game,limit)))
    flush(stdout)
    function roles(action)
        T.guard_command(action["id"]) || return NamedTuple[]
        query=T.preaction_orders(history,prior.observation,action,history.before)
        inspections=NamedTuple[]
        for role in query.roles
            plan=T.transfer_plan(library,role.key)
            isempty(plan.observed) && continue
            exact=measure_proposal(library,role,action["id"],index,false)
            phase=measure_proposal(library,role,action["id"],index,true)
            exact.answer==phase.answer || error("Position retrieval lost an exact role")
            push!(inspections,(;role.key,role.site,proposed=length(phase.proof.order),
                changed=exact.proof.order!=phase.proof.order,exact=exact.proof.first_read,phase=phase.proof.first_read,
                expected=exact.answer.expected,status=exact.answer.status,
                work=(;exact=exact.proof.time,phase=phase.proof.time,exact_bytes=exact.proof.bytes,phase_bytes=phase.proof.bytes)))
        end
        return inspections
    end
    function before(q)
        decision=trials=request=pending=nothing
        T.guard_command(q.action["id"]) || return
        obs=prior.observation
        scene=T.relation_context(obs)
        decision=T.ranked_public_actions(knowledge,obs,commands,attempts,24;
            guard_source=T.GuardQueryFrame(q.before,last(obs.frames)))
        clicks=T.intervention_scene(last(obs.frames),decision.groups)
        choices=T.intervention_offers(memory,clicks,obs,decision.ranked,attempts;
            explore=true,goal_learning=true,confirmed_count=steps,agenda,groups=decision.groups)
        trace=NamedTuple[]
        offers=T.relation_experiments(agenda,obs,decision,choices,scene;
            position_bank=bank,before_ref=q.before,position_trace=trace)
        fresh=filter(o->o.intent==:test_position_disagreement,offers)
        baseline=filter(o->o.intent!=:test_position_disagreement,offers)
        if !isempty(fresh)
            direct=T.position_reviews(bank,obs,q.before;method=:direct)
            [r.action for r in direct]==[r.action for r in trace] || error("Position mismatch before arbitration")
            choose(rows,scope_rotation_version=0)=T.task_arbitration(first(decision.ranked),nothing,choices,rows,nothing;
                program=false,continuing_contact=false,conditional=false,object_probes=true,service=T.ServiceRound(),
                scope_rotation_version)
            left,right=choose(baseline),choose(offers)
            for extra in fresh
                any(p->p.source==:relation && p.action==extra.action && p.reason=="test_position_disagreement" &&
                    !p.control,right.candidates) || error("Position failed to enter experimental arbitration")
            end
            function arm(ticket,rotated)
                c=ticket.choice
                ticket.candidates==rotated.candidates || error("Rotation changed the evidence domain")
                p=rotated.choice
                rotation=(;scope_rotation_version=1,p.action,p.source,p.reason,p.question)
                # No VSA score can affect the command. Measure the two exact
                # readers independently on the command it would actually use.
                published=[(;p.source,p.reason,p.action,p.ready,p.question,p.comparison_scope,p.comparison_domain,
                    p.control,p.separation,p.information) for p in ticket.candidates]
                return (;c.action,c.source,c.reason,c.question,ticket.service_index,offers=published,roles=roles(c.action),rotation)
            end
            base,proposed=arm(left,choose(baseline,1)),arm(right,choose(offers,1))
            trials=(;before=q.before,prefix=history.prefix,base,proposed,offers=[(;o.action,o.obligation,
                exact_tests=length(o.tests),sources=o.reads) for o in fresh])
        end
        # Only now use the original command to bind its future receipt.
        request=T.preaction_orders(history,obs,q.action,q.before)
        pending=T.propose_order_transfer(library,request)
    end
    each_receipt(public,limit;before_action=before) do entry
        obs=entry.observation
        obs.game_id==game || error("Unexpected receipt")
        if isnothing(prior)
            history=T.RebindingHistory(game,entry.event["event_id"])
            bank=T.PositionBank(game,history.before,config["functions"])
        else
            previous=prior.observation
            paid=T.settle_role_orders!(history,request,previous,entry)
            root=T.update_positions!(bank,previous,entry)
            root==history.prefix || error("Position model read another receipt prefix")
            if !isnothing(request)
                T.review_order_transfer!(library,pending,paid)
                a=obs.action
                if !isnothing(trials)
                    println(T.JSON.json((;kind="comparison",root,trials...,posted=a,event=entry.event["event_id"])))
                    flush(stdout)
                end
                effects=T.observed_effects(prior,entry)
                clicks=T.intervention_scene(last(previous.frames),decision.groups)
                pick=T.executed_intervention(nothing,clicks,a)
                T.observe_intervention!(memory,pick,prior,entry,effects;ordinal=steps+1)
                T.observe_relations!(agenda,prior,entry,effects,nothing,[],nothing;groups=decision.groups)
                attempts[T.action_key(a)]=get(attempts,T.action_key(a),0)+1
                steps+=1
            end
        end
        if T.guard_command(obs.action["id"])
            push!(commands,obs.action["id"])
        else
            empty!(commands)
            push!(commands,obs.action["id"])
        end
        prior=entry
    end
    println(T.JSON.json((;kind="end",game,steps)))
    flush(stdout)
end

function compare_positions(list,limit,paths)
    training=order_sources(readlines(list),7)
    for path in paths
        position_arbitration(path,limit,training)
    end
end
abspath(PROGRAM_FILE)==(@__FILE__) && compare_positions(ARGS[1],parse(Int,ARGS[2]),ARGS[3:end])
