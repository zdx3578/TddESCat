using Test, TddESCat

@testset "事前完整命令与对象分母不随读者数量变化" begin
    T=TddESCat
    frame=zeros(UInt8,4,5)
    frame[2,2]=1
    click=Dict("id"=>6,"x"=>1,"y"=>1)
    obs=T.PublicObservation("g","s",[frame],"NOT_FINISHED",0,2,Dict("id"=>2),[1,2,6,7],false)
    choice=(;action=click,question="q",ready=true)
    ar=(;choice,candidates=[choice,choice],served=["q"])
    base=(;choice.action,choice.question,before_ref="before")
    m=(;binding=(point=(1,1),orientation=1),role=T.ColorCell[(0,0,0x01)],orientations=(),scope="scope")
    partition=T.frozen_click_domain(obs,T.click_binding_view(T.frame_regions(frame)),"before",click,nothing)
    frozen(c)=T.freeze_action_opportunities(obs,"before",click,ar,[c],partition)
    raw=frozen(base)
    @test raw.commands==4099 && raw.components==2 && raw.selected_without_motion_reader==2
    @test raw.command_component_pairs==8198 && raw.other_commands==8196
    @test sum(r->r.offered,raw.actions)==1
    @test raw.click_partition==partition.partition && partition.selected.kind==:object
    read=frozen(merge(base,(;spatial_probe=m)))
    @test read.command_component_pairs==raw.command_component_pairs && read.selected_without_motion_reader==1
    @test only(read.motion_readers).supports==[6]
    @test_throws ErrorException frozen(merge(base,(;before_ref="wrong")))
    @test_throws ErrorException T.freeze_action_opportunities(obs,"before",click,ar,[base],
        merge(partition,(;before="wrong")))
end

@testset "严格授权先验、平移复验及其撤回" begin
    T=TddESCat
    role=T.ColorCell[(0,0,0x01)]
    action=Dict("id"=>2)
    function observation(x)
        f=zeros(UInt8,3,6)
        f[2,x+1]=1
        T.PublicObservation("g","s",[f],"NOT_FINISHED",0,1,action,[1,2],false)
    end
    index=T.DependencyIndex()
    function proposal(obs,step=1)
        binding=T.spatial_binding(last(obs.frames),role,())
        target=(;role,orientations=(),binding,destination=binding.point .+ (step,0),
            orientation=nothing,signal=nothing)
        d=(;owner=:spatial,context=T.control_use_context(obs),action,target,ports=())
        T.proposed_control_use(index,d,["training"])
    end
    prior,now=observation(1),observation(2)
    u=proposal(prior)
    live=merge(u,(;question="original",before_ref="b",cutoff=4,ports=NamedTuple[],participation=:dispatch))
    event=Dict{String,Any}("event_id"=>"observed","before_ref"=>"b","action"=>action,
        "completion"=>"confirmed","sequence"=>5,"response_blob"=>"blob")
    groups=Dict("training"=>"A","observed"=>"B")
    issued=T.settle_control_uses!(index,[live],prior,now,event,4,groups;learning_changes=NamedTuple[])["original"]
    @test !isnothing(issued.admitted)
    @test proposal(prior).grant==issued.admitted && isnothing(T.spatial_recheck_source(index,proposal(prior)))
    test=proposal(now)
    @test isnothing(test.grant) && test.scope!=u.scope
    @test T.spatial_recheck_source(index,test).event=="observed"
    @test isnothing(T.spatial_recheck_source(index,proposal(now,2)))
    base=(action=Dict("id"=>1),reason="other")
    site=(id=2,reason="revisit",destination=(3,1),role=(2,1))
    ar=T.task_arbitration(base,site,nothing,nothing,nothing;program=false,continuing_contact=false,
        conditional=false,object_probes=false,qualify_control_uses=true,spatial_use=test,control_index=index,
        control_collection=true,control_routing=true,science_scope=(before_ref="observed",cutoff=5),
        action_comparison=true)
    @test ar.choice.action==action && !ar.choice.control && ar.choice.control_use.mode==:validate
    @test ar.control_routing.mode==:local_recheck && ar.control_rank_reads==["observed"]
    @test ar.control_routing.changed_command==(ar.choice.action!=ar.control_routing.without.action)
    restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(index))))
    @test T.spatial_recheck_source(restored,test)==T.spatial_recheck_source(index,test)
    T.invalidate_dependents!(index,["training"])
    @test isnothing(T.spatial_recheck_source(index,test))
end

@testset "必要端口发前阻断，未来缺读只记未决" begin
    T=TddESCat
    action=Dict("id"=>1)
    port=(;kind=:effect,operand=("role",),value=1)
    d=(;owner=:public_goal,action,target=(;),ports=[port])
    use=T.proposed_control_use(T.DependencyIndex(),d,["read"])
    p=(;question="q",source=:public_goal,action,control=false)
    prefix=(;before_ref="a",cutoff=3)
    precheck(item)=T.control_preflight(use,p,item,nothing,prefix,_->nothing)
    bad=(;action,forecasts=())
    @test precheck(bad)==:missing_required_port
    claim=(;action,operand=port.operand,value=1,guard="proven",holds=true,before_ref="a",query_ref="proof",window=:final)
    good=(;action,forecasts=[(;claims=[claim])])
    @test isnothing(precheck(good))
    @test precheck((;action,forecasts=[(;claims=[claim,merge(claim,(query_ref="ambiguous",))])]))==:missing_required_port
    offer=(;proposal=p,use,participation=:dispatch,origin=nothing)
    @test_throws ErrorException T.freeze_control_uses([offer],bad,"a",3,nothing)
    result=T.freeze_control_uses([merge(offer,(participation=:accompanying_validation,))],bad,"a",3,nothing)
    @test isempty(result.uses) && only(result.gaps).reason==:missing_required_port
    frozen=T.freeze_control_uses([offer],good,"a",3,nothing)
    @test only(T.control_port_results(frozen.uses["q"].ports,(),(),"event")).status==:unread
end

@testset "读到的分歧不会抵消目标损失，整组缺读不兑现收益" begin
    T=TddESCat
    enabled=Dict(1=>Set([1,2]),2=>Set([1,2]),3=>Set{Int}(),4=>Set{Int}())
    scope(dest)=T.SuccessorScope(Set([dest]),T.proven,true,Set{String}())
    edges=Dict((i,j)=>scope(i==j ? 3 : 4) for i in 1:2 for j in 1:2)
    labels=Dict(i=>Set([i<=2 ? 0 : i]) for i in 1:4)
    model=T.PlanningModel(Set(1:4),enabled,edges,labels,Dict{String,String}())
    roots,goal=Set([1,2]),Set([3])
    refinement=T.policy_read_refinement(model,roots,goal,())
    graph=T.solve_policy(model,roots,goal;abstract=false,root_frontier=true)
    front=T.control_distinction_front(model,refinement,goal,T.policy_conflict_probes(model,refinement),graph)
    @test length(front)==2 && all(r->!r.ordinary,front)
    @test all(r->r.conditional==1 && r.guaranteed==0 && r.unread.retained==[1],front)
    @test all(r->last(r.branches).lost==[4] && first(r.branches).rank==0,front)
end
