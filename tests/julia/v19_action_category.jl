using Test, TddESCat

@testset "公开动作范畴只沿实际回执复合" begin
    T=TddESCat
    row(i,a,x,d=x)=(;event="r$i",before="r$(i-1)",command=(a,-1,-1),summary=x,detail=d)
    rows=[row(1,1,"a"),row(2,2,"b"),row(3,1,"a"),row(4,2,"b")]
    a,b,c=T.action_generator.(rows[1:3])
    @test T.compose_actions(a,T.action_identity(a.target))==a
    @test T.compose_actions(T.action_identity(a.source),a)==a
    @test T.compose_actions(T.compose_actions(a,b),c)==T.compose_actions(a,T.compose_actions(b,c))
    @test_throws ArgumentError T.compose_actions(a,c)
    @test_throws ArgumentError T.action_path([rows[1],rows[4]])
    @test_throws ArgumentError T.action_generator(row(1,7,"a"))
    @test T.action_partition(rows[1:1]).status==:initial
    firstuse=T.action_partition(rows[1:2])
    @test firstuse.status==:new_input
    repeated=T.action_partition(rows)
    @test repeated.status==:repeated && repeated.events==["r2","r4"]
    @test firstuse.class_id==repeated.class_id && firstuse.path!=repeated.path
    rows[4]=row(4,2,"b","another")
    unresolved=T.action_partition(rows)
    @test unresolved.status==:fixed_conflict && unresolved.conflict==["r2","r4"]
    @test !hasproperty(unresolved,:class_id)
    @test T.action_partition([rows;row(5,4,"a");row(6,2,"c")]).conflict==["r2","r4"]
    rows[3]=row(3,4,"a")
    split=T.action_partition(rows)
    @test split.status==:refined && split.columns==[(lag=0,field="command")]
    @test split.key==((4,-1,-1),) && split.class_id!=firstuse.class_id
    @test T.action_partition(rows;max_work=1).status==:work_limit
    unit=(;source=(;before="r3",event="r4",action=Dict("id"=>7)),initial=(;unit="u"),boundary="continuous",phases=[1,2])
    @test T.action_category(nothing,unit).status==:isolated
    click=merge(unit,(;source=merge(unit.source,(;action=Dict("id"=>6,"x"=>12,"y"=>27))),boundary="level_boundary"))
    result=T.action_category(nothing,click)
    @test result.command==(6,12,27) && result.phases==2 && result.status==:boundary
end

@testset "五步诊断按哈希引用完整查询表" begin
    T=TddESCat
    check=Dict("event_ref"=>"paid","coverage"=>Dict("domain"=>[1,6],"unexplained_pixels"=>5,
        "queries"=>["unused"]),"effect_query_checks"=>[Dict("status"=>"supported"),Dict("status"=>"refuted")],
        "action_category"=>Dict("status"=>"initial"),"revisions"=>["unused"],"policy"=>nothing)
    raw=T.JSON.json(check)
    seal=T.content_hash(raw)
    compact=T.diagnosis_projection(raw,seal)
    @test compact["effect_query_checks"]==(;version=1,check=seal,field="effect_query_checks",count=2)
    @test compact["coverage"]==Dict("domain"=>[1,6],"unexplained_pixels"=>5)
    @test compact["action_category"]==check["action_category"]
    @test compact["policy"]===nothing && !haskey(compact,"revisions")
    @test_throws ErrorException T.diagnosis_projection("{}",seal)
end
