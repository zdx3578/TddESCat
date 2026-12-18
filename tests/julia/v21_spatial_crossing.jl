using Test, TddESCat

@testset "换侧预测从运动学习到同指令结算，停留与缺测分离" begin
    T=TddESCat
    function frame(point;shift=0,duplicate=false,rotated=false)
        f=zeros(UInt8,10,14)
        # The upright and foot enclose empty cells in the reference box.
        f[3:7,8+shift].=3
        f[7,8+shift:10+shift].=3
        if !isnothing(point)
            x,y=point
            if rotated
                f[y+1:y+2,x+1].=2
            else
                f[y+1,x+1:x+2].=2
            end
        end
        duplicate && (f[1:2,14].=2)
        return f
    end
    function entry(ref,prior,id,frames;level=0,state="NOT_FINISHED")
        observation=T.PublicObservation("crossing","record",frames,state,level,2,Dict("id"=>id),[1],false)
        event=Dict("event_id"=>ref,"before_ref"=>prior,"action"=>observation.action,"completion"=>"confirmed",
            "sequence"=>ref=="start" ? 1 : ref=="before" ? 2 : 3)
        return (;observation,event)
    end
    source=entry("start",nothing,0,[frame((0,4))])
    before=entry("before","start",1,[frame((5,4))])
    model=T.SpatialLearning()
    T.observe_spatial!(model,source,before,T.observed_effects(source,before))
    item=(action=Dict("id"=>1),reason="ordinary_public_option")
    proposal=T.spatial_experiment(model,before.observation,(;ranked=[item]))
    @test proposal.destination==(10,4)
    probe=T.spatial_probe_contract(model,proposal,before.observation,"before")
    @test hasproperty(probe,:side_forecast)
    if hasproperty(probe,:side_forecast)
        ref=only(probe.side_forecast.references)
        @test (ref.axis,ref.box,ref.entry,ref.expected)==(1,(7,2,9,6),-1,1)
        service=T.ServiceRound()
        arb=T.task_arbitration(item,proposal,nothing,nothing,nothing;program=false,continuing_contact=false,
            conditional=false,object_probes=false,service)
        contracts=T.freeze_question_contracts(arb,item,"before",(),nothing;spatial_probe=probe)
        contract=only(c for c in contracts if c.source==:spatial)
        @test !hasproperty(contract,:control_use) || isnothing(contract.control_use)
        records=Dict{String,Any}()
        function record(row)
            raw=row.observation
            response=(;raw.game_id,raw.guid,raw.levels_completed,raw.state,raw.available_actions,raw.full_reset,
                frame=[collect(eachrow(f)) for f in raw.frames])
            records[row.event["event_id"]]=(;row.event,response)
        end
        record(source)
        record(before)
        cases=NamedTuple[]
        function replay(name,frames;level=0,state="NOT_FINISHED")
            current=entry(name,"before",1,frames;level,state)
            record(current)
            answer=T.spatial_probe_answer(contract.spatial_probe,before.observation,current.observation)
            result=T.settle_service!(deepcopy(service),merge(arb,(;contracts)),current.event;
                observations=(;spatial_probes=Dict(contract.question=>answer)))
            row=only(r for r in result.questions if r.question==contract.question)
            @test row.observed==answer.observed
            push!(cases,(;name,row))
            return only(answer.observed.side_forecast),answer.observed
        end
        hit,obs=replay("supported",[frame((10,4))])
        @test hit.status==:supported && hit.window==:unsampled && isempty(hit.samples)
        miss,obs=replay("same-side",[frame((5,4))])
        @test miss.status==:refuted && miss.side == -1 && miss.window==:not_compared
        beyond,obs=replay("different-landing",[frame((11,4))])
        @test beyond.status==:supported && obs.forecast_agreement==:refuted
        sampled,obs=replay("hollow",[frame((8,3)),frame((10,4))])
        @test only(obs.occupation.references).clearance[1]<0
        @test only(sampled.samples)==(;phase=0,gap=2) && sampled.window==:sampled
        uncertain,obs=replay("missing",[frame(nothing),frame((10,4))])
        @test uncertain.window==:missing_binding && uncertain.status==:supported && isempty(uncertain.samples)
        moving,obs=replay("reference-moved",[frame((10,4);shift=1),frame((10,4))])
        @test moving.status==:unknown && moving.window==:changing_reference
        other,obs=replay("rotated-copy",[frame((10,4);duplicate=true)])
        @test obs.forecast_agreement==:supported && other.status==:unknown
        turn,obs=replay("unlearned-turn",[frame((10,4);rotated=true)])
        @test turn.status==:unknown && turn.window==:unbound
        broken,obs=replay("level",[frame((10,4))];level=1)
        @test broken.status==:unknown && broken.window==:outside_extent
        terminal,obs=replay("terminal",[frame((10,4))];state="GAME_OVER")
        @test terminal.status==:unknown && terminal.window==:outside_extent
        resized,obs=replay("resized",[zeros(UInt8,6,6),frame((10,4))])
        @test resized.status==:unknown && resized.window==:outside_extent
        @test isnothing(T.crossing_prediction(probe,probe.forecast,frame((5,4);duplicate=true)))
        upright=zeros(UInt8,7,12)
        upright[3:4,9].=2
        upright[4,6]=3
        vertical=(role=T.ColorCell[(0,0,2),(0,1,2)],orientations=T.MotionShape[],
            binding=(point=(8,2),orientation=1))
        @test length(T.crossing_templates(vertical))==2
        @test isnothing(T.crossing_prediction(vertical,(destination=(4,2),orientation=nothing),upright))
        known=T.crossing_prediction(vertical,(destination=(4,2),orientation=1),upright)
        @test only(known.references).expected== -1
        bad=merge(probe,(side_forecast=(;version=1,references=[merge(ref,(expected=-1,))]),))
        @test_throws ErrorException T.spatial_probe_answer(bad,before.observation,entry("bad","before",1,[frame((10,4))]).observation)
        if haskey(ENV,"TD_TEST_CROSSING")
            T.atomic_json(ENV["TD_TEST_CROSSING"],(;contract,records,cases))
        end
    end
end
