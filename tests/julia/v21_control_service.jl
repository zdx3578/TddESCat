using Test,TddESCat

@testset "空间验证先独立授权，同一公开作用域才可再提议并撤证" begin
    T=TddESCat
    act(id)=Dict("id"=>id)
    function view(x,id=1;session="s",level=0,menu=[1,2],tone=0x04)
        frame=zeros(UInt8,6,8)
        frame[2,x+1]=0x01
        frame[5,5]=tone
        T.PublicObservation("g",session,[frame],"NOT_FINISHED",level,3,act(id),menu,false)
    end
    model=T.SpatialLearning()
    model.role=T.ColorCell[(0,0,0x01)]
    model.role_reads=["left","move"]
    model.offsets[2]=Dict((1,0)=>["move"])
    model.motion_contexts["move"]=T.MotionContext("left",last(view(0).frames),1)
    visual=T.VisualControl()
    visual.field=T.VisualField(T.Window(4,4,1,1),0x00,1)
    index=T.DependencyIndex()
    before=view(2)
    moved=view(3,2)
    function services(input=before;graph=index,spatial=model,seen=nothing,cutoff=6,read=(r,s)->(view(0),view(1,2)))
        T.spatial_control_services(graph,spatial,visual,input,cutoff,seen,read)
    end
    first_offer=only(services(;cutoff=3))
    @test isnothing(first_offer.use.grant) && first_offer.origin.reason==T.TEST_SPATIAL_CONTROL
    @test first_offer.origin.destination==(3,1) && first_offer.origin.expected.pigment==0x04
    @test isempty(services(;seen=(id=2,)))
    @test isempty(services(view(2,7))) && isempty(services(view(2,0)))
    @test isempty(services(view(2;tone=0x03))) && isempty(services(;read=(r,s)->(view(0),view(1,2;tone=0x02))))
    @test isempty(services(;read=(r,s)->(view(0),view(1,2;level=1))))
    @test isempty(services(;read=(r,s)->nothing))
    @test isempty(services(;read=(r,s)->(view(1),view(1,2))))
    @test isempty(services(;read=(r,s)->(view(0;menu=[1]),view(1,2))))
    @test isempty(services(;read=(r,s)->(view(0;session="other"),view(1,2))))
    stale=deepcopy(model)
    pushfirst!(stale.offsets[2][(1,0)],"old")
    @test only(services(;spatial=stale)).witness=="move"
    malformed=view(1,2)
    pushfirst!(malformed.frames,zeros(UInt8,5,8))
    @test isempty(services(;read=(r,s)->(view(0),malformed)))
    ambiguous=deepcopy(model); ambiguous.offsets[2][(0,1)]=["rival"]
    @test isempty(services(;spatial=ambiguous))
    blocked=deepcopy(model)
    blocked.trials[((2,1),2)]=[T.ObservedMove((2,1),(2,1),"blocked",1,1,true)]
    @test isempty(services(;spatial=blocked))
    field=T.VisualField(T.Window(3,1,1,1),0x00,1)
    visual.targets[(3,1)]=T.VisualSite(field,T.VisualValue(1,1,UInt64(1),0x02),"observed")
    @test isempty(services())
    empty!(visual.targets)
    groups=Dict("left"=>"left","move"=>"training","overlap"=>"training",
        "grant"=>"validation","again"=>"outside","negative"=>"counterexample")
    function ticket(offer,ref,sequence;graph=index)
        baseline=(action=act(1),reason="coverage")
        service=T.ServiceRound()
        start()=T.task_arbitration(baseline,nothing,nothing,nothing,nothing;program=false,continuing_contact=false,
            conditional=false,object_probes=false,service,qualify_control_uses=true,control_collection=true,
            control_routing=true,control_index=graph,spatial_services=[offer],
            science_scope=(before_ref=ref,cutoff=sequence,context="context"))
        q=only(p.question for p in start().candidates if hasproperty(p,:spatial_service))
        push!(service.remaining,q)
        selected=start()
        @test selected.choice.question==q && selected.choice.action==act(2)
        @test selected.choice.control==!isnothing(offer.use.grant)
        @test Set(["left","move",offer.witness])<=Set(selected.control_rank_reads)
        frozen=T.freeze_control_uses(selected.control_offers,(action=act(2),),ref,sequence,nothing)
        return only(values(frozen.uses))
    end
    function settle(graph,use,ref,after)
        event=Dict{String,Any}("event_id"=>ref,"before_ref"=>use.before_ref,"action"=>act(2),
            "sequence"=>use.cutoff+1,"completion"=>"confirmed","response_blob"=>"raw-"*ref)
        return only(values(T.settle_control_uses!(graph,[use],before,after,event,use.cutoff,groups)))
    end
    initial=ticket(first_offer,"start",3)
    same=settle(index,initial,"overlap",moved)
    @test same.status==:supported && !same.source_outside && isnothing(same.admitted)
    @test isempty(index.owners)
    validated=settle(index,ticket(first_offer,"next",5),"grant",moved)
    grant=validated.admitted
    @test !isnothing(grant) && T.active_control_grant(index,grant.scope)==grant
    @test isempty(services(;cutoff=5))
    memory=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(index))))
    resumed=only(services(;graph=memory,read=(r,s)->error("Should use the exact grant")))
    @test resumed.use.grant==grant && resumed.origin.reason==T.REVISIT_SPATIAL_CONTROL
    @test resumed.use.scope==first_offer.use.scope && resumed.witness=="grant"
    for other in (view(3),view(2,2),view(2;session="other"),view(2;level=1),view(2;menu=[1]),view(2;tone=0x05))
        @test !any(p->!isnothing(p.use.grant),services(other;graph=memory))
    end
    damaged=deepcopy(memory)
    delete!(damaged.readers[grant.id],grant.scope)
    @test isempty(services(;graph=damaged))
    @test isnothing(T.proposed_control_use(damaged,resumed.use.definition,resumed.use.training))
    retired=deepcopy(memory)
    T.track_reads!(retired,"policy",[grant.scope])
    T.revalidate_consumers!(retired;withdrawn=[grant.id])
    @test Set([grant.scope,"policy"])<=retired.invalid && isempty(services(;graph=retired))
    paid=ticket(resumed,"encounter",7;graph=memory)
    supported=settle(memory,paid,"again",moved)
    @test supported.grant==grant && supported.source_outside && supported.status==:supported && isnothing(supported.admitted)
    @test T.active_control_grant(memory,grant.scope)==grant
    T.track_reads!(memory,"pending",[grant.scope])
    refuted=settle(memory,ticket(resumed,"retry",9;graph=memory),"negative",view(4,2))
    @test refuted.withdrawal.grant==grant.id && "pending" in memory.invalid
    @test isempty(services(;graph=memory))
    @test_throws ErrorException ticket(resumed,"failed",11;graph=memory)
    @test isnothing(T.active_control_grant(memory,grant.scope))
    @test T.public_preparation_truth((kind=:admissible_contact,),before)==T.unknown_truth
end
