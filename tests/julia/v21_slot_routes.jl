using Test,TddESCat

@testset "只复用可逆槽位准备，逐步回绑与撤退" begin
    T=TddESCat
    action=Dict("id"=>1)
    function scene(values;level=0,act=action,guid="t",menu=[1],game="g")
        frame=zeros(UInt8,2,2*length(values)-1)
        frame[1,1:2:end]=values
        T.PublicObservation(game,guid,[frame],"NOT_FINISHED",level,2,act,menu,false)
    end
    scenes=[scene([1,1,2,2,3]),scene([3,1,1,2,2]),scene([2,3,1,1,2])]
    completed=scene([5,5,5,5,5];level=1)
    function train(inputs)
        T.progress_slot_induction(T.progress_slot_view.(inputs,Ref(action)),
            ["s1","s2","s3","s4"],action,"g",0)
    end
    proof=train(scenes)
    anchor=T.slot_preparation(proof)
    @test (anchor.source,anchor.column,anchor.color,anchor.before,anchor.event)==(1,2,3,"s2","s3")
    @test isnothing(T.slot_preparation(merge(proof,(status="partial",))))
    @test isnothing(T.slot_preparation(train([scene([1,2,3]),scene([3,1,2]),scene([2,3,1])])))
    source=(;proof,guid="s",menu=[1])
    route(o)=T.slot_route(proof,o,source.menu,"prior")
    probes=route.(scenes)
    @test getproperty.(probes,:columns)==[[2,1,5],[2,1],[2]]
    @test getproperty.(probes,:witness)==["s2","s3","s4"]
    @test probes[1].expected==probes[2].values && probes[2].expected==probes[3].values
    @test isnothing(probes[3].expected)
    @test probes[3].operation=="test_advancement"
    for o in [scene([1,2,1,2,3]),scene([1,1,2,2,3];game="h"),scene([1,1,2,2,3];menu=[1,2]),
              scene([1,1,2,2,3];level=1),scene([1,1,2,2,3,4]),scene([1,1,2,2,3];menu=[2]),
              scene([2,2,3,1,1]),completed]
        @test isnothing(route(o))
    end
    groups(obs)=T.public_components(last(obs.frames))
    function offer(agenda,obs,ref;transfer=true,sources=[source])
        batch=T.query_batch(ref,obs,T.relation_context(obs),transfer)
        decision=(;groups=groups(obs),ranked=NamedTuple[],query_batch=batch)
        offers=T.query_experiments!(agenda,obs,decision,nothing;slot_sources=sources)
        return (;offers,batch)
    end
    agenda=T.RelationAgenda()
    @test isempty(offer(agenda,scene([1,1,2,2,3];guid="s"),"r1").offers)
    @test isempty(offer(agenda,scenes[1],"r1";sources=[]).offers)
    function issue(agenda,obs,after,i)
        ref="r$i"
        (;offers,batch)=offer(agenda,obs,ref)
        task=only(offers)
        @test task.intent==:probe_blocked_query && task.action==action && task.reads==[ref]
        @test isempty(task.obligation.reopened) && isempty(task.tests)
        row=only(values(batch.attempts))
        @test row.reason=="unverified_slot_route" && isnothing(row.pending_since)
        @test isempty(only(row.bindings).producers)
        selection=T.task_arbitration((;action,reason="coverage"),nothing,nothing,offers,nothing;
            program=false,continuing_contact=false,conditional=false,object_probes=false)
        frozen=T.freeze_query_batch(batch,selection)
        p=only(frozen.proposals)
        @test p.served
        scoped=only(c for c in selection.candidates if c.question==p.question)
        @test !scoped.control
        event=Dict("action"=>action,"event_id"=>"r$(i+1)","before_ref"=>ref,"completion"=>"confirmed")
        function settle()
            T.settle_query_batch!(agenda,frozen,[scoped],obs,after,event,groups(obs),groups(after),
                T.receipt_query_boundary(obs,after),nothing)
        end
        answer=settle()
        if obs.levels_completed==after.levels_completed
            @test settle()==answer
        else
            # The level boundary has already ended this request chain.
            @test_throws ErrorException settle()
        end
        @test isempty(agenda.producers)
        return only(only(answer.results).observations)
    end
    stayed=issue(agenda,scenes[1],scenes[1],1)
    @test stayed.excluded==["route"]
    @test isempty(offer(agenda,scenes[2],"r2").offers)
    @test isempty(offer(agenda,scenes[3],"r3").offers)
    agenda=T.RelationAgenda()
    for i in 1:2
        answer=issue(agenda,scenes[i],scenes[i+1],i)
        @test answer.value==probes[i].expected && answer.excluded==["persistence"]
        agenda.query_heads=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(agenda.query_heads))))
        @test isempty(offer(agenda,scenes[i],"again").offers)
    end
    advanced=issue(agenda,scenes[3],completed,3)
    @test advanced.status=="separated" && advanced.value && advanced.excluded==["no_progress"]
    @test isempty(agenda.query_heads)
    missed=issue(agenda,scenes[3],scenes[1],4)
    @test !missed.value && missed.excluded==["route"]
    @test isempty(offer(agenda,scenes[1],"r5").offers)
    function reading(after)
        T.read_slot_route(probes[1],scenes[1],after,groups(after),T.receipt_query_boundary(scenes[1],after))
    end
    @test reading(completed).status=="interrupted"
    @test reading(scene([0,0,0,0,0])).status=="unread"
    @test reading(scenes[3]).status=="neither"
end
