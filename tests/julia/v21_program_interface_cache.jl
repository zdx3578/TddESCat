using Test, TddESCat

@testset "同一点击数值程序缓存接口摘要，角色读数与命令域变化必须重算" begin
    T=TddESCat
    literal(v)=(;sort="Integer",literal=v,variable=nothing)
    step=Dict("action"=>Dict("id"=>6),"effects"=>[Dict("family"=>"measurement")])
    params=(;action=literal(6),command=nothing,roles=[(;before=nothing,after=nothing)],ports=[[literal(-1)]])
    cursor=(;next_step=1,substitution=Dict{String,NamedTuple}(),
        program=(;definition="measure",steps=[step],parameters=[params]))
    model=(;rule=(effects=[(;family=:measurement,position=nothing,enclosed=false)],),
        condition=(atoms=T.MotionPredicate[],))
    function item(n,domain=2)
        action=Dict("id"=>6,"x"=>11,"y"=>12)
        program_command=(;action,contract=(;denominator=domain,offset=(1,1)))
        part=(;family=:measurement,instance="meter",basis=n,expected=n-1)
        return (;action,chosen=nothing,program_choice=(;model,fragments=[part]),program_command)
    end
    cache=T.program_interface_cache()
    function solve(row)
        applications=NamedTuple[]
        @test T.program_port_maps(cursor,row;applications,interface_cache=cache)==[[1]]
        original=T.program_application(cursor,row,[1])
        @test only(applications)==original && original.interface isa String
        return original.interface
    end
    initial=solve(item(50))
    @test solve(item(50))==initial && length(cache)==1
    @test solve(item(49))!=initial
    @test solve(item(50,3))!=initial && length(cache)==3
    @test isempty(cursor.substitution)
end

@testset "投影首步复用仅限本轮无点击菜单，后继与目标分开求值" begin
    T=TddESCat
    k=T.OnlineKnowledge()
    history=Int[]
    frame=zeros(UInt8,4,5)
    frame[2,2]=3
    view(ids)=T.PublicObservation("game","guid",[frame],"NOT_FINISHED",0,1,Dict("id"=>0),ids,false)
    plain=view([1,2])
    click=view([1,2,6])
    cursor=(;next_step=1,program=(;steps=NamedTuple[]))
    rank(r,obs,h=history)=T.program_ranking(r,k,obs,h,cursor,0,(),nothing,(;),nothing)
    root=T.ProgramRankingRoot()
    rank(root,click)
    @test isnothing(root.decision) && root.reused==0
    first=rank(root,plain)
    @test root.decision===first && root.reused==0
    @test rank(root,plain)===first && root.reused==1
    @test getproperty.(first.ranked,:action)==getproperty.(rank(nothing,plain).ranked,:action)
    @test rank(root,click).public_observation===click && root.reused==1
    @test_throws ErrorException rank(root,plain,Int[1])
    @test_throws ErrorException rank(root,view([1]))
    close(root)
    @test isnothing(root.decision) && isnothing(root.inputs)
    @test_throws ErrorException rank(root,plain)
end

@testset "程序根读取限于生成任务，独立运行与异步任务各自计账" begin
    T=TddESCat
    trace=T.ExecutionTrace("","a",ReentrantLock(),"","",0,0,Dict(),Dict())
    reads=Ref(0)
    Base.ScopedValues.with(T.ACTIVE_EXECUTION=>trace) do
        T.numeric_requests!(3)
        Base.ScopedValues.with(T.PROGRAM_ROOT_READS=>(current_task(),reads)) do
            T.numeric_requests!(5)
            @sync @async T.numeric_requests!(7)
            T.numeric_requests!(11)
        end
        T.numeric_requests!(13)
    end
    @test reads[]==16 && trace.counters["numeric_read_requests"]==39
    @test isnothing(T.PROGRAM_ROOT_READS[])
end

@testset "私有推演只剔除程序绝不接受的指令，共享首步、同域多解与坐标歧义分别处理" begin
    T=TddESCat
    obs(f,ids)=T.PublicObservation("game","guid",[f],"NOT_FINISHED",0,1,Dict("id"=>0),ids,false)
    frame=zeros(UInt8,5,8)
    frame[2,2]=3
    observation=obs(frame,[4,1,2,6,3])
    k=T.OnlineKnowledge()
    action=Dict("id"=>6,"x"=>1,"y"=>1)
    support=T.ColorCell[(1,1,3)]
    create(v)=isnothing(v) ? (;sort="Integer",literal=nothing,variable="command") :
        (;sort="Integer",literal=v,variable=nothing)
    function draft(v)
        step=v===6 ? Dict("action"=>action,"before_ref"=>"event","effects"=>[],
            "command_role"=>Dict("before_ref"=>"event","support"=>support)) :
            Dict("action"=>Dict("id"=>2),"effects"=>[])
        params=(;action=create(v),command=nothing)
        program=(;steps=[step],parameters=[params])
        return (;program,next_step=1,binding_gap=nothing,substitution=Dict{String,NamedTuple}())
    end
    rank(c;root=nothing,step_demand=true,o=observation)=
        T.program_ranking(root,k,o,Int[],c,0,(),nothing,(;),nothing;step_demand)
    trace=T.ExecutionTrace("","a",ReentrantLock(),"","",0,0,Dict(),Dict())
    Base.ScopedValues.with(T.ACTIVE_EXECUTION=>trace) do
        for v in (2,nothing,6,7)
            c=draft(v)
            ref=rank(c;step_demand=false)
            scoped=rank(c)
            @test scoped.public_observation===observation
            @test [x.action for x in scoped.ranked]==[x.action for x in ref.ranked if T.program_accepts_action(c,x.action["id"])]
            @test isempty(c.substitution)
            @test T.current_program_step(c,ref)===T.current_program_step(c,scoped)===nothing
        end
    end
    @test trace.counters["program_private_rankings"]==4
    @test trace.counters["program_menu_ids"]==20
    @test trace.counters["program_ranked_ids"]==6
    @test trace.counters["program_excluded_ids"]==14
    variable=draft(nothing)
    variable.substitution["command"]=(;sort="Integer",value=3)
    @test only(rank(variable).ranked).action==Dict("id"=>3)
    twin=copy(frame)
    twin[2,6]=3
    @test isempty(rank(draft(6);o=obs(twin,[6])).ranked)
    @test only(rank(draft(6)).ranked).action==action
    r=T.ProgramRankingRoot()
    @test_throws ErrorException rank(draft(2);o=obs(frame,[1,2]),root=r)
    @test length(rank(draft(2);o=obs(frame,[1,2]),root=r,step_demand=false).ranked)==2
    close(r)
    @test_throws ErrorException T.ranked_public_actions(k,observation,Int[],Dict(),10;step_demand=true)
end

@testset "同轮投影共享机制版本及含义，重学、换库、强制复核各自记账" begin
    T=TddESCat
    k=T.OnlineKnowledge()
    rows=[(;before=x,after=x-1,event="e$x") for x in 1:5]
    port=T.EffectModel(:count,T.ColorCell[(0,0,0x03)],nothing,[2,1],T.ColorCell[],false,
        nothing,T.CountDomain(),rows)
    rule=T.JointMechanism("test",1,[port],String[],"e1",T.Pixel[],T.Pixel[],UInt8[],nothing,nothing)
    guard=T.GuardSearch(T.MotionPredicate[],["e1"],String[],String[],true,true,1)
    model=T.ActiveMechanism(rule,guard,String[],String[])
    push!(k.active,model)
    root=T.ProgramRankingRoot()
    table=root.identities
    names=T.mechanism_names!(table,k,model)
    @test names==(T.active_id(model),T.mechanism_digest(model))
    for mode in (:reuse,:observe,:verify)
        @test names==T.mechanism_names!(table,k,model;mode)
    end
    current=T.reuse_summary(table.work)
    @test (current.first,current.reused,current.declined,current.compared,current.executions)==(1,1,1,1,3)
    revised=deepcopy(model)
    push!(revised.meter_scopes,("other",))
    updated=T.mechanism_names!(table,k,revised)
    @test updated!=names && updated==(T.active_id(revised),T.mechanism_digest(revised))
    @test table.work.first==2
    @test T.mechanism_names!(table,T.OnlineKnowledge(),model)==names && table.work.invalidations==1
    @test T.mechanism_names!(table,k,model)==names && table.work.invalidations==2
    # Deliberate mutation of the frozen input must fail an equality control.
    push!(model.meter_scopes,("changed",))
    @test_throws ErrorException T.mechanism_names!(table,k,model;mode=:verify)
    @test isempty(table.values)
    close(root)
    @test isnothing(table.binding) && isnothing(table.owner)
    @test_throws ErrorException T.mechanism_names!(table,k,model)
    @test_throws ErrorException T.ranked_public_actions(k,nothing,Int[],Dict(),0;identities=table,composing=false)
end

@testset "排名版本与含义共用语法，资格、撤证与读取来源逐模型重验" begin
    T=TddESCat
    reader=T.ranking_name_inputs()
    @test isnothing(reader[])
    rows=[(;before=x,after=x-1,event="e$x") for x in 1:5]
    numeric=T.EffectModel(:count,T.ColorCell[(0,0,0x03)],nothing,[2,1],T.ColorCell[],false,
        nothing,T.CountDomain(),rows)
    plain=T.EffectModel(:translation,T.ColorCell[(0,0,0x02)],nothing,[1,2],T.ColorCell[],false)
    guard=T.GuardSearch(T.MotionPredicate[T.CompetingGuards([
        T.MotionPredicate[T.HistorySuffix([1,6])],
        T.MotionPredicate[T.ComponentColor((1,2),[(0,1),(1,1),(2,1)],0x02)]])],
        ["e1"],String[],String[],true,true,1)
    function owner(name,ports)
        rule=T.JointMechanism(name,1,ports,String[],"e1",T.Pixel[],T.Pixel[],UInt8[],nothing,nothing)
        T.ActiveMechanism(rule,deepcopy(guard),String[],String[])
    end
    function names(model)
        actual=T.ranking_names!(reader,model)
        @test actual==(T.active_id(model),T.mechanism_digest(model))
        @test T.ranking_names!(nothing,model)==actual
        actual
    end
    names(owner("ordinary",[plain]))
    @test isnothing(reader[])
    original=owner("owner",[numeric,plain])
    expected=names(original)
    @test reader[].work.columns==1
    @test names(deepcopy(original))==expected
    @test length(reader[].work.groups)==1 && reader[].work.guard_reuses==1
    changed=deepcopy(original)
    push!(first(changed.rule.effects).numeric.rows["e1"].reads,"other-source")
    revised=names(changed)
    @test first(revised)!=first(expected) && last(revised)==last(expected)
    alternative=owner("owner",[deepcopy(numeric),plain])
    f=first(alternative.rule.effects).numeric
    key=(T.ScalarProgram(big(2)^161+7,("role-字","q\"")), (("z",0),("a",1)))
    proof=(;answers=Dict(e=>:positive for e in f.order),cover_only=true,numeric_cover=nothing)
    f.claims[key]=proof
    @test names(alternative)==expected
    f.claims[key]=merge(proof,(numeric_cover=("e2",),))
    accepted=names(alternative)
    @test accepted!=expected
    proof.answers["e3"]=:counterexample
    @test names(alternative)==expected
    proof.answers["e3"]=:positive
    @test names(alternative)==accepted
    delete!(proof.answers,"e3")
    @test names(alternative)==expected
    many=owner("reordered",[deepcopy(numeric),plain,deepcopy(numeric)])
    before=names(many)
    reverse!(only(many.condition.atoms).alternatives)
    @test names(many)!=before
    @test names(original)==expected
    root=T.ProgramRankingRoot()
    k=T.OnlineKnowledge()
    checked=T.ranking_name_inputs()
    @test T.mechanism_names!(root.identities,k,original;reader=checked)==expected
    @test !isnothing(checked[])
    @test T.mechanism_names!(root.identities,k,original;reader=checked,mode=:verify)==expected
    @test checked[].work.columns==1
    push!(original.meter_scopes,("changed",))
    @test_throws ErrorException T.mechanism_names!(root.identities,k,original;reader=checked,mode=:verify)
    @test isempty(root.identities.values)
    close(root)
    @test isnothing(T.ranking_name_inputs()[])
end
