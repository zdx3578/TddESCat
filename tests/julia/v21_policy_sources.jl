using Test,TddESCat

@testset "策略训练与双向留出按全部确认根隔离" begin
    T=TddESCat
    rows=[(;event="r$i",positive=i<=5,steps=["r$i"],at=1,reads=["r$i"]) for i in 1:7]
    append!(rows[1].reads,["a"])
    append!(rows[2].reads,["a","b"])
    append!(rows[3].reads,["b"])
    groups=Dict{String,Union{Nothing,String}}(s=>s for r in rows for s in r.reads)
    groups["r5"]="r4"
    part=T.policy_partition(rows,groups,"r7")
    @test part.status==:separate && part.components==[1,1,1,4,4,6,7]
    @test part.training==[1,2,3,6] && part.held==[5,7,4]
    @test !any(x->x in part.components[part.training],part.components[part.held])
    unknown=T.policy_partition(rows,merge(groups,Dict("b"=>nothing)),"r7")
    @test unknown.status==:missing_sources && unknown.missing==["b"]
    @test isempty(unknown.training) && isempty(unknown.held)
    @test isnothing(T.policy_partition_guard(unknown,nothing,:must_not_run))
    @test T.policy_partition(rows,merge(groups,Dict("a"=>"foreign")),"r7").missing==["a"]
    alias=merge(groups,Dict("r6"=>"r1","r7"=>"r4"))
    @test T.policy_partition(rows,alias,"r7").status==:insufficient_groups
    # Compare chooser with exhaustive search, including mixed-sign components.
    small=[(;positive=i<=3) for i in 1:6]
    for tuple in Iterators.product(ntuple(_->1:4,6)...)
        ids=collect(tuple)
        expected=Int[]
        for i in 3:-1:1, j in 6:-1:4
            ids[i]==ids[j] && continue
            all(k->any(x->x!=ids[i] && x!=ids[j],k),(ids[1:3],ids[4:6])) || continue
            expected=[i,j]
            break
        end
        @test T.policy_reservations(small,ids)==expected
    end
    entries=[(;event=Dict("event_id"=>ref)) for ref in ["a","b",["r$i" for i in 1:7]...]]
    frozen=(;entries,confirmation_groups=T.policy_confirmation_snapshot(entries,groups),snapshot="r7")
    @test T.check_policy_sources(frozen,groups,true)===frozen
    @test T.check_policy_sources(frozen,merge(groups,Dict("later"=>"later")),true)===frozen
    @test_throws ErrorException T.check_policy_sources(frozen,alias,true)
    @test_throws ErrorException T.check_policy_sources(merge(frozen,(snapshot="r6",)),groups,true)
    @test_throws ErrorException T.check_policy_sources((;entries,snapshot="r7"),groups,true)
    @test_throws ErrorException T.check_policy_sources(frozen,groups,false)
    mktempdir() do dir
        store=T.RunStore(dir)
        path=joinpath(dir,"inputs.json")
        T.save_learning_input(store,path,frozen)
        @test T.load_learning_input(store,path)==frozen
    end
    shapes=[Set([r.positive ? "bright" : "dark"]) for r in rows]
    shape=T.policy_partition_guard(part,shapes,nothing)
    @test shape["partition"]["held"]==[5,7,4] && shape["feature"]=="bright"
    shapes[4]=Set(["dark"])
    @test isnothing(T.policy_partition_guard(part,shapes,nothing))
    scene(id,c)=let atom=(kind="color_present",value=c)
        (;event=id,bindings=(),atoms=Dict(T.semantic_hash(atom)=>atom))
    end
    scenes=[scene(r.event,Int(r.positive)+1) for r in rows]
    worker=T.ComputeWorker(T.native_compute_worker_command())
    try
        layout=T.policy_partition_guard(part,scenes,worker)
        @test !isnothing(layout)
        proof=layout["determinacy"]
        @test proof["version"]==4 && proof["partition"]["status"]=="separate"
        @test [x["event"] for x in proof["held_out"]]==["r5","r7","r4"]
        @test [x["event"] for x in layout["incidence"]["operands"]]==["r1","r2","r3","r6"]
        @test_throws ErrorException T.policy_partition_guard(part,reverse(scenes),worker)
        @test all(i->T.policy_guard_value(layout,scenes[i])===rows[i].positive,part.held)
        tree=T.policy_expr("RelationBranch",T.policy_expr("RelationTest";layout),
            T.policy_expr("RelationTask";layout=Dict("id"=>1)),T.policy_expr("RelationTask";layout=Dict("id"=>2)))
        cursor=T.RelationPolicyCursor(T.LearnedPolicy("proof","branch",1,"typed",
            Dict("tree"=>tree),collect(keys(groups)),"r7"))
        frame=fill(0x02,8,8)
        obs=T.PublicObservation("demo","session",[frame],"NOT_FINISHED",0,1,Dict("id"=>1),[1,2],false)
        source=merge(frozen,(entries=[(;e.event,observation=deepcopy(obs)) for e in entries],))
        actual=deepcopy(source.entries)
        @test T.check_policy_sources(source,groups,true;prefix=actual)===source
        @test_throws ErrorException T.check_policy_sources(source,groups,true;prefix=actual[2:end])
        last(actual).observation.frames[1][1,1]=0x07
        @test_throws ErrorException T.check_policy_sources(source,groups,true;prefix=actual)
        @test_throws ErrorException T.check_policy_sources(merge(source,(entries=[source.entries;source.entries],)),groups,true)
        reader(g)=T.peek_relation_instruction(cursor,obs;guard_context=(;event="new",groups=g))
        @test reader(groups).status==:unknown_guard
        @test reader(merge(groups,Dict("new"=>"r4"))).status==:unknown_guard
        @test reader(merge(groups,Dict("new"=>"r6"))).status==:unknown_guard
        fresh=merge(groups,Dict("new"=>"new"))
        chosen=reader(fresh)
        @test chosen.status==:task && chosen.instruction.node["layout"]["id"]==1
        @test only(chosen.branches).source==(event="new",root="new",writer=nothing,support=Any[])
        @test reader(merge(fresh,Dict("a"=>nothing))).status==:unknown_guard
        push!(cursor.observed,"r4")
        push!(cursor.outputs,nothing)
        @test reader(fresh).status==:unknown_guard
        scenes[4]=scene("r4",1)
        @test isnothing(T.policy_partition_guard(part,scenes,worker))
        proof["history"]=Dict("domain"=>[[1,-1,-1]])
        @test isnothing(T.policy_guard_value(layout,scenes[5]))
        report=T.policy_held_assessment(layout,scenes[part.held],Bool[true,false,true])
        @test report.status==:held_out_unreadable && all(==(:unreadable_command),report.outcomes)
        command=(kind="previous_command",value=(2,-1,-1))
        unseen=merge(scenes[5],(;atoms=Dict("p"=>command)))
        @test T.policy_held_assessment(layout,[unseen],[true]).outcomes==[:unseen_command]
    finally
        close(worker)
    end
end
