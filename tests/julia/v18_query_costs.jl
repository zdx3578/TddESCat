using Test
using TddESCat

@testset "查询阶段为不重叠区间，独立安排首次与逐倍复核" begin
    T=TddESCat
    @test isnothing(T.ordinary_query_meter(nothing))
    costs=T.QueryCosts()
    for family in (:count_initial,:count_update,:literal_batch)
        selected=Int[]
        for i in 1:11
            ordinal=T.next_query_trial!(costs,family)
            ispow2(ordinal) && push!(selected,i)
        end
        @test selected==[1,2,4,8]
    end
    meter=T.query_meter()
    T.query_mark!(meter,:start)
    old=(rows=Dict((1,)=>"old"),contains=row->row==(1,))
    current=(rows=Dict((1,)=>"new",(2,)=>"two"),)
    edits=Base.ScopedValues.with(()->T.count_input_edits(old,current),T.COUNT_EDIT_METER=>meter)
    @test edits.inspected==3 && length(edits.inserted)==1
    T.query_mark!(meter,:end)
    sample=T.query_sample(meter)
    @test [p.name for p in sample.phases]==[:start,:acquire_delta,:end]
    @test sample.stop_ns-sample.start_ns==sample.wall_ns==sum(p.ns for p in sample.phases)
    @test sample.allocated==sum(p.allocated for p in sample.phases)
end

@testset "全量计数对照不回写原证明环境" begin
    T=TddESCat
    scope=T.RelationScope("algebra","columns","terms","integer","before")
    evaluation=T.RelationEvaluation(scope,Dict{String,Int}(),1)
    a,b,c=[T.relation_witness!(evaluation,"literal",();detail=i) for i in 1:3]
    columns=fill(("Integer","before"),3)
    layout=Dict("groups"=>[0],"distinct"=>[1])
    domain=T.RelationTable(columns[1:1],scope,Dict((0,)=>a,(1,)=>b),true,true,true,c)
    input=T.RelationTable(columns,scope,Dict((0,1,0)=>a,(0,1,1)=>b),true,true,true,c)
    header=T.distinct_count_columns(columns,domain.columns,[0],[1])
    original=copy(evaluation.witnesses)
    meter=T.query_meter()
    reference=T.count_reference(evaluation,input,domain,layout,header,meter)
    @test evaluation.witnesses==original
    @test [p.name for p in meter.phases]==[:isolation,:reference]
    @test Set(keys(reference.rows))==Set([(0,1),(1,0)])
    actual=T.exact_count_distinct(evaluation,input,domain,layout;purpose=:observation)
    @test T.same_relation(actual,reference)
    @test T.three_join_output_digest(actual)==T.three_join_output_digest(reference)
end

@testset "只封存同一进程中已完成的父提交计时" begin
    T=TddESCat
    epoch=T.CognitiveEpoch()
    @test isnothing(T.parent_checkpoint_timing(epoch,nothing))
    epoch.parent="prior"
    @test isnothing(T.parent_checkpoint_timing(epoch,"prior"))
    epoch.metrics["walk_and_evidence_refs_ns"]=2
    epoch.metrics["total_before_publication_ns"]=5
    @test isnothing(T.parent_checkpoint_timing(epoch,"prior"))
    epoch.metrics["publish_and_sync_ns"]=3
    @test isnothing(T.parent_checkpoint_timing(epoch,"other"))
    timing=T.parent_checkpoint_timing(epoch,"prior")
    empty!(epoch.metrics)
    @test timing==(manifest="prior",total_before_publication_ns=5,
        stages_ns=Dict("walk_and_evidence_refs_ns"=>2),publish_and_sync_ns=3)
end
