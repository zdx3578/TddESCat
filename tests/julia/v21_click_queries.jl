using Test,TddESCat
@testset "点击以完整坐标和实测角色重开，既有读者只合并一次" begin
    T=TddESCat
    click(x,y=2)=Dict("id"=>6,"x"=>x,"y"=>y)
    command=click(2)
    frame=zeros(UInt8,6,8)
    frame[3,3:4].=4
    frame[3,6]=7
    scene()=T.PublicObservation("g","s",[copy(frame)],"NOT_FINISHED",0,1,command,[6,7],false)
    obs=scene()
    context=T.relation_context(obs)
    agenda=T.RelationAgenda()
    view=T.click_binding_view(T.frame_regions(frame))
    groups=view.regions.groups
    ranked=[(;action=a) for a in (click(0,0),command,click(3),click(5),Dict("id"=>7))]
    make(before,transfer=false)=(;groups,ranked,query_batch=T.query_batch(before,obs,context,transfer))
    function offer(a)
        variable=T.edge_variable((0,0,1,0),4,3,-1)
        models=[(;definition="d$i",version="v$i",value) for (i,value) in enumerate((0,2))]
        obligation=(;endpoint_variable=variable,predicate=:distinguish,models,context)
        predictions=[(;query_ref="q$i",m...) for (i,m) in enumerate(models)]
        endpoint_observation=(;variable,obligation.predicate,context,predictions,reads=["a"],
            attempt=T.endpoint_question_attempt(obligation))
        transitions=[(;key=m.definition,transfer=nothing,contrast=true) for m in models]
        return (;action=a,intent=:test_endpoint_transform,obligation,transitions,reads=["a"],tests=NamedTuple[],
            separation=1,endpoint_ready=true,endpoint_observation)
    end
    pending=make("a")
    delayed=[(;action=click(x),intent=:test_delayed_effect) for x in 0:7 for _ in 1:3]
    @test isempty(T.query_experiments!(agenda,obs,pending,();click_sites=view,click_offers=delayed))
    @test length(pending.query_batch.attempts)==1
    T.register_click_query!(agenda,obs,pending,(),click(5),view;selected=true)
    @test length(pending.query_batch.attempts)==2
    @test isempty(agenda.query_heads) && isempty(pending.query_batch.readers)
    first=make("a")
    @test isempty(T.query_experiments!(agenda,obs,first,();click_sites=view))
    r=only(values(first.query_batch.attempts))
    @test r.request.site.kind=="object" && r.request.action==command
    @test T.register_click_query!(agenda,obs,first,(),command,view;selected=true)==r
    frozen=(;before="a",context,attempts=[r],proposals=(),readers=())
    event=Dict("event_id"=>"b","before_ref"=>"a","action"=>command,"completion"=>"confirmed")
    T.settle_query_batch!(agenda,frozen,(),obs,obs,event,groups,groups,(history=:continuous,),nothing)
    second=make("b")
    offers=T.query_experiments!(agenda,obs,second,();click_sites=view,
        click_offers=[(;action=click(3)),(;action=click(3))],endpoint=[offer(command),offer(click(3))])
    batch=second.query_batch
    @test length(batch.attempts)==2 && length(batch.readers)==1
    @test only(offers).action==command && only(offers).obligation.reopened==[r.id]
    @test only(x for x in values(batch.attempts) if x.id!=r.id).attempt==1
    @test batch.attempts[r.id].previous=="a"
    @test T.register_click_query!(agenda,obs,second,(),click(0,0),view;selected=true).reason=="click_role_unproved"
    @test isempty(T.query_experiments!(agenda,obs,make("b",true),();click_sites=view,endpoint=[offer(command)]))
    @test isnothing(T.register_click_query!(agenda,obs,second,(),Dict("id"=>7),view;selected=true))
    frame[3,3:4].=3
    other=scene()
    other_view=T.click_binding_view(T.frame_regions(frame))
    changed=(;groups=other_view.regions.groups,ranked,query_batch=T.query_batch("c",other,T.relation_context(other),false))
    new=T.register_click_query!(agenda,other,changed,(),command,other_view;selected=true)
    @test new.id!=r.id && new.attempt==1
    if haskey(ENV,"TDDE_CLICK_QUERY_CASE")
        T.atomic_json(ENV["TDDE_CLICK_QUERY_CASE"],(;action=command,
            frame=[collect(row) for row in eachrow(last(obs.frames))],attempts=collect(values(batch.attempts))))
    end
end
