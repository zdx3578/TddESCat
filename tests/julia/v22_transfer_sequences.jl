# A sequence can predict the next change. It cannot select a command.
function sequence_surface(positions;source=false)
    grid=fill(UInt8(source ? 2 : 4),12,12)
    grid[source ? [3,7] : [4,8],collect(positions).+1].=source ? 5 : 9
    grid
end

function sequence_event(id,prev,positions,action;source=false)
    image=sequence_surface(positions;source)
    observation=T.PublicObservation("target-new","run",[image],"NOT_FINISHED",source ? 0 : 1,4,
                                    Dict("id"=>action),[1,2,3,4,7],false)
    sequence=findfirst(==(id),["p","q","r","a","b","c","d"])
    event=Dict("event_id"=>id,"before_ref"=>prev,"action"=>observation.action,"response_blob"=>"image"*id,
               "sequence"=>sequence,"command_ref"=>"command"*id,"completion"=>"confirmed")
    (;observation,event)
end

function check_sequences(h)
    p=sequence_event("p",nothing,1:0,0;source=true)
    q=sequence_event("q","p",1:1,1;source=true)
    r=sequence_event("r","q",1:2,1;source=true)
    k=T.OnlineKnowledge()
    domain=("target-new",0,(12,12))
    k.trial_archive[domain]=[trial(p,q),trial(q,r)]
    a=sequence_event("a",nothing,1:0,0)
    b=sequence_event("b","a",4:4,4)
    c=sequence_event("c","b",4:5,4)
    d=sequence_event("d","b",[4,7],4)
    for (left,right) in ((p,q),(q,r),(a,b))
        effects=T.observed_effects(left,right)
        T.read_action_object!(k.dependencies,left,right,effects.pattern,"decision"*right.event["event_id"],(),Dict())
    end
    push!(k.trials,trial(a,b))
    image=only(b.observation.frames)
    future=only(c.observation.frames)
    changes=A.edits(image,future)
    cmd=(4,-1,-1)
    licensed(h,"sealed") do _,state
        selected=issue(k,b,[2,4])
        @test isnothing(selected.transport.probe)
        @test isempty(selected.transport.trials)
        signed=issue(k,b,[2,4];id=4)
        @test isnothing(signed.transport.probe)
        @test isempty(V.questions(state,image,cmd).trials)
        t=only(signed.transport.trials)
        @test t.kind=="continuation" && t.changes==changes
        @test t.level.status==1 && t.game.status==2 && t.providers==["level"]
        @test t.reads==["a","b","p","q","r"] && t.sources==["r"] && isempty(t.target_sources)
        @test V.issued_trials(state,image,cmd)==[t]
        @test isempty(V.issued_trials(state,image,(2,-1,-1)))
        @test isempty(V.questions(state,image,cmd).trials)
        m=A.Memory(;solve=N.solve)
        common=A.common_forecast(m.history,image,cmd,b.observation.available_actions)
        g=A.generated_forecast(m.generated,m,image,cmd,common;equalize=N.equalize)
        baseline=T.finish_adjacent_suffix(m,b,cmd,g,nothing,nothing)
        @test isempty(baseline.forecast.edits)
        out=V.compose(m,b,cmd,g,nothing,baseline)
        @test out.transport.extra==changes && Base.tail.(out.forecast.edits)==changes
        @test isempty(out.forecast.confirmed)
        @test only(T.transport_settlement(out.transport,[future],true).confirmed)
        @test !only(T.transport_settlement(out.transport,d.observation.frames,true).confirmed)
        @test isempty(V.resolve([t],baseline.forecast,Set(changes),g,nothing,image).extra)
        @test V.resolve([t],baseline.forecast,Set([(5,3,4,1)]),g,nothing,image).reasons==[:conflicting]
        @test V.resolve([t],(;expects_empty=true),Set(),g,nothing,image).reasons==[:expected_hold]
        proof=Dict("adjacent_effect"=>signed,"action"=>Dict("id"=>4))
        @test isnothing(V.revision(k,b,proof))
        for lost in ("q","decisionq","imager",T.action_object_owner("r"))
            push!(k.dependencies.invalid,lost)
            @test V.revision(k,b,proof).reason==:transfer_sources
            @test isempty(issue(k,b,[4]).transport.trials)
            empty!(k.dependencies.invalid)
            @test only(issue(k,b,[4]).transport.trials)==t
        end
        push!(k.trials,trial(b,c))
        known=only(issue(k,c,[4]).transport.trials)
        @test known.level.status==10 && known.target_sources==["c"] && isempty(known.changes)
        k.trials[end]=trial(b,d)
        blocked=only(issue(k,d,[4]).transport.trials)
        @test blocked.level.status==9 && blocked.level.blockers==["d"] && isempty(blocked.changes)
        pop!(k.trials)
        @test only(issue(k,b,[4]).transport.trials)==t
        empty!(k.trial_archive)
        withdrawn=issue(k,b,[2,4];id=4)
        @test isempty(withdrawn.transport.trials)
        @test setdiff(Base.tail.(signed.forecast.edits),signed.transport.extra)==Base.tail.(withdrawn.forecast.edits)
        @test isempty(V.compose(m,b,cmd,g,nothing,baseline).transport.extra)
        check_answer_multiplicity(state)
    end
    k.trial_archive[domain]=[trial(p,q),trial(q,r)]
    licensed(h,"cold") do _,_
        target=issue(k,b,[4])
        @test isempty(target.transport.trials) && isempty(target.transport.archived)
        @test isnothing(target.transport.probe) && isempty(target.transport.extra)
    end
end

function check_answer_multiplicity(state)
    function records(steps,prefix,cmd;source=false)
        out=NamedTuple[]
        original=sequence_surface(1:0;source)
        for (i,positions) in pairs(steps)
            result=sequence_surface(positions;source)
            push!(out,(;before=prefix*string(i-1),event=prefix*string(i),command=cmd,original,result))
            original=result
        end
        out
    end
    cmd=(4,-1,-1)
    old=records((1:1,1:2,1:3,[1,2,3,5]),"o",(1,-1,-1);source=true)
    current=records((4:4,[4,6],[4,6,8]),"l",cmd)
    function ask(old,current)
        lastrow=last(current)
        V.refresh!(state,old,current,lastrow.event)
        only(V.issued_trials(state,lastrow.result,cmd))
    end
    error=ask(old,current[1:1])
    @test error.level.status==3 && error.peer=="o4" && error.peer_origin==(3,2)
    @test error.sources==["o2","o3","o4"] && error.origins==[(1,2),(2,2),(3,2)]
    yes=ask(old[1:3],current[1:1])
    @test yes.level.status==1 && yes.sources==["o2","o3"]
    veto=ask(old[1:3],current)
    @test veto.level.status==9 && veto.level.blockers==["l2","l3"]
    @test veto.target_sources==["l2","l3"] && isempty(veto.changes)
    V.refresh!(state,old[[1,3]],current[1:1],"l1")
    @test isempty(V.issued_trials(state,first(current).result,cmd))
end
