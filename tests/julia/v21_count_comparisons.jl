using TddESCat, Test, JSON

@testset "计数定义的实际读取、冻结同输入对照和撤去比较" begin
    T=TddESCat
    memo=T.EffectDefinitionMemo(plan_version=1,compare_definitions=true)
    Base.ScopedValues.with(T.EFFECT_DEFINITION_MEMO=>memo) do
        encode(x)=JSON.json(Vector{UInt8},x)
        function branch(index,truth)
            bytes=encode(index==1 ? [] : [(color=1,kind="component_color",offsets=[[0,0]],position=[index-2,0])])
            return (;index,truth,bytes,predicate=T.content_hash(bytes))
        end
        encodings=[encode((;code=string(n),ports=String[],guard=[])) for n in 1:3]
        work=Dict("branches"=>2,"postponed"=>20,"restored"=>0,"restore_ns"=>0,
            "definition_reads"=>0,"definition_ns"=>0)
        data=(;work,anchors=[branch(1,T.proven),branch(3,T.unknown_truth)],
            branches=[branch(2,T.proven),branch(4,T.unknown_truth)],encodings,
            definition_head="[\"rule\",\"count-a\",",definitions=Dict{Int,Vector{NTuple{2,String}}}())
        claims=T.ProjectedClaims()
        claims.pending=data
        ids=String["existing"]
        T.append_count_definitions!(ids,claims)
        @test length(ids)==11 && work["definition_reads"]==10
        record=memo.planner.definition_reads[work]
        @test record.output==T.semantic_hash(ids[2:end])
        @test T.append_count_definitions!(String[],claims)==ids[2:end]
        @test record===memo.planner.definition_reads[work]
        @test length(data.definitions)==2
        shape=(1,3,4,2,6,false)
        physical=merge(T.mixed_identity_schedule(shape,(),false),(direct_reads=false,planning_ns=3))
        demand=(;channel="count-a",scope=(absent=true,),forms=3,guards=4,separated=2,generation_ns=10,physical,
            partition=work,forecast=(attempted=24,preparation_ns=2))
        group=(;version="reader",attempted=24,active=24,withdrawn=0,demand)
        vote=(;action=(1,-1,-1),attempts=[group])
        d=Dict{String,Any}("scalar_work"=>(;competition=[vote]),"action"=>Dict("id"=>2),
            "command_id"=>"request","before_ref"=>"input","count_pair_version"=>1,"count_capability_version"=>1)
        stamp=copy(work)
        first=T.settle_computation_plan!(d)
        pair=only(first.ledger.definition_pairs.readers)
        @test pair.eager.generated==24 && pair.sparse.generated==10
        @test pair.comparison.equivalent && isnothing(pair.comparison.net_ns)
        @test pair.comparison.gross_ns==pair.eager.elapsed_ns-pair.sparse.elapsed_ns
        @test pair.observed.output==pair.sparse.output==pair.eager.output
        @test work==stamp && length(data.definitions)==2 && isempty(memo.planner.history)
        @test T.settle_computation_plan!(d)===first
        @test isnothing(first.ledger.comparison.equivalent)
        # Production writes the decision before recording the physical plan.
        # The live typed receipt and its persisted form must seal identically.
        T.record_count_plan!(d)
        @test memo.planner.committed["request"]==T.semantic_hash(T.parse_json(JSON.json(first.ledger)))
        @test length(only(values(memo.planner.history)))==1
        T.record_count_plan!(d)
        @test length(only(values(memo.planner.history)))==1
        schedule=first.ledger.capabilities.schedule
        caps=merge(first.ledger.capabilities,(schedule=merge(schedule,(calls=schedule.calls+1,)),))
        d["count_settlement"]=merge(first,(ledger=merge(first.ledger,(capabilities=caps,)),))
        @test_throws ErrorException T.record_count_plan!(d)
        @test length(only(values(memo.planner.history)))==1
        d["count_settlement"]=first
        if haskey(ENV,"TDDE_COUNT_CASE")
            write(ENV["TDDE_COUNT_CASE"],JSON.json(d))
        end
        swapped=T.compare_count_ids(record,first.ledger.rows[1].reader,group,2,Dict())
        @test !swapped.eager_first && swapped.eager.output==pair.eager.output
        @test_throws ErrorException T.compare_count_ids(merge(record,(output="forged",)),nothing,group,1,Dict())
        @test_throws ErrorException T.compare_count_ids(record,nothing,merge(group,(withdrawn=1,)),1,Dict())
        T.next_effect_definition_prefix!()
        @test isempty(memo.planner.definition_reads)
        delete!(d,"count_settlement")
        @test_throws ErrorException T.settle_computation_plan!(d)
    end
end
