using Test,TddESCat

@testset "联合反例的全部极小区别、删项冲突、可读重用与撤证" begin
    T=TddESCat
    frame=fill(UInt8(1),4,4)
    obs=(;game_id="g",levels_completed=0)
    rows=[Dict{String,Any}("state"=>i,"history"=>Int[],"source_actions"=>[1,2],"source_shape"=>[4,4],
        "public_roles"=>Dict(),"reads"=>["r$i"]) for i in 1:4]
    histories=[[1,1,1],[2,2,1],[2,1,2],[1,2,2]]
    flags=["compatible","counterexample","counterexample","compatible"]
    direct=fill(true,4)
    support=(;sources=[[(;event="e$i",before="before$i",history)] for (i,history) in pairs(histories)],
        current_history=[1,1,1],reads=["e1","e2","e3","e4","past"])
    analyze(r,d=direct,s=support)=T.lift_separator(r,flags,d,s)
    packet=analyze(rows)
    @test packet.status=="separated"
    @test [r.key for r in packet.deletions]==[[1,2],[3]]
    @test length(first(packet.deletions).remove)==2
    @test all(r->length(r.core)==2 && length(r.restored)==2,first(packet.deletions).remove)
    @test T.lift_separator(rows,fill("unknown",4),direct,support).status=="unread"
    @test T.lift_separator(rows,fill("counterexample",4),direct,support).status=="all_rejected"
    @test analyze(rows,direct,nothing).status=="missing_dimension"
    @test analyze(rows,fill(false,4)).status=="unread"
    mixed=deepcopy(support)
    push!(mixed.sources[2],only(mixed.sources[1]))
    @test analyze(rows,direct,mixed).status=="missing_dimension"
    k=T.OnlineKnowledge()
    result=T.parse_json(T.JSON.json(packet))
    k.projections.abstraction_trials["seen"]=Dict{String,Any}("game"=>"g","level"=>0,"event"=>"seen",
        "joint_refinement"=>result,"comparisons"=>rows,"separator"=>result["feature"],"status"=>"resolved")
    states=[T.ProjectedState(frame,[1,2],h) for h in histories]
    function learn(;invalid=(),excluded=(),current=states,at=5)
        T.abstraction_queries(k.projections,obs,current;invalid,excluded,sequences=Dict("seen"=>4,"now"=>at),before_ref="now")
    end
    active=learn()
    @test T.goal_history_width(k)==3
    @test length(active.joint)==2 && active.reads==["seen","seen"]
    @test all(q->q==Dict(1=>true,2=>false,3=>false,4=>true),active.queries)
    @test length(learn(excluded=[first(active.joint).key]).joint)==1
    @test isempty(learn(invalid=["r1"]).joint) && isempty(learn(invalid=["past"]).joint)
    @test isempty(learn(at=3).joint)
    newer=[states;T.ProjectedState(frame,[1,2],[3,3,3])]
    @test isempty(learn(current=newer).joint)
    @test isempty(learn(current=[states;T.ProjectedState(frame,[1,2],[1,7,1])]).joint)
    anchors=deepcopy(rows)
    for (i,r) in pairs(anchors)
        r["public_roles"]=Dict("a"=>[(histories[i][1],1)],"b"=>[(2,2)])
    end
    moved=analyze(anchors,direct,nothing)
    @test length(moved.deletions)==2
    @test any(spec->spec["kind"]=="offset",moved.features)
    haskey(ENV,"TDDE_LIFT_DIMENSIONS") && write(ENV["TDDE_LIFT_DIMENSIONS"],T.JSON.json((;rows,anchors,
        flags,direct,support,packet,moved,missing=analyze(rows,direct,nothing))))
end
