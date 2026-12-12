using Test
using TddESCat

@testset "有限关系重绑计数拓扑时只使用本次的值、域和证明" begin
    T=TddESCat
    groups,distinct=[0],[1]
    layout=Dict("groups"=>groups,"distinct"=>distinct)
    function operand(label,rows,keys)
        local evaluation,input,domain
        scope=T.RelationScope("algebra",label,"terms","integer","before")
        evaluation=T.RelationEvaluation(scope,Dict(label=>0),1)
        columns=fill(("Integer","before"),length(first(rows)))
        input=T.observe_relation!(evaluation,"values",columns,rows;event_reads=[label],domain_complete=true)
        domain=T.observe_relation!(evaluation,"keys",columns[1:1],[(k,) for k in keys];
            event_reads=[label],domain_complete=true)
        return (;evaluation,input,domain)
    end
    function fit(args,previous=nothing)
        local input,domain,result,search,contract
        (;input,domain)=args
        ordered=sort!(collect(keys(input.rows));by=T.canonical_bytes)
        width=length(input.columns)
        result=T.count_key_search(ordered,width,groups,distinct,Tuple(2:width-1),previous)
        @test result.derivation==T.count_key_derivation(input,groups,distinct,Tuple(2:width-1))
        search=(;ordered,result.derivation,metadata=(;result.status,result.pattern),
            frame=input.scope.frame_ref,topology=isnothing(previous) ? nothing : previous.topology)
        contract=T.count_support_contract(input,domain,groups,distinct,:observation;search)
        return (;search,contract,plan=T.count_support_plan(contract))
    end
    function compare(original,current,indexed)
        local prior,search,contract,plan,input,domain,evaluation,state,result
        old=fit(original)
        @test old.search.metadata.status==:cold && old.contract.derivation.status==:lossless
        previous=T.seal_count_search(old.search,old.contract,old.plan.program.ref,:built)
        prior=(;previous.metadata.pattern,previous.derivation,previous.topology)
        (;search,contract,plan)=fit(current,prior)
        @test search.metadata.status==:reused && plan===old.plan
        @test contract.method.encoding.indexed==indexed
        (;input,domain,evaluation)=current
        @test T.count_rebind_ready(evaluation,input,domain)
        @test !T.count_rebind_ready(evaluation,input,original.domain)
        state=T.rebind_count_support(search,plan,input,domain,contract)
        @test !isnothing(state) && T.count_state_valid(state,input,contract)
        @test T.count_support_digest(state)==T.count_support_digest(plan.init((input,domain)))
        @test Dict(T.count_source_rows(merge(state,(;contract))))==input.rows
        @test isdisjoint(values(original.input.rows),values(input.rows))
        sealed=T.seal_count_search(search,contract,plan.program.ref,:rebound)
        @test sealed.topology===previous.topology
        @test sealed.metadata.rebind==merge(previous.metadata.rebind,(;status=:rebound))
        @test sealed.topology.digest==T.count_key_topology(search.ordered,contract,plan.program.ref).digest
        # Cross-check the independent Python implementation on the same two finite relations.
        expected=indexed ? "683942da2b60eb1b2307c93189e53316346e55a4f96c2b5b468086588bbf283b" :
            "ea87308ebe7c1291cdc8468d371ba14adf2b0401b9dd426248229e71fcb407a1"
        @test sealed.topology.digest==expected
        header=T.distinct_count_columns(input.columns,domain.columns,groups,distinct)
        result=T.materialize_count(evaluation,input,domain,layout,header,state.grouped)
        @test T.same_relation(result,T.exact_count_distinct(evaluation,input,domain,layout))
        @test Set(keys(result.rows))==Set([(5,4),(6,4),(8,0),(9,0)])
        @test all(ref->T.relation_support(evaluation,ref).events==Set([input.scope.frame_ref]),
            Iterators.flatten((values(result.rows),(result.completion_ref,))))
        return (;search,contract,plan,state,prior,result)
    end
    rows=[(g,x,z,g+7) for g in 0:1 for x in 0:3 for z in 0:1]
    renamed=reverse([(g+5,x+4,z+2,y-4) for (g,x,z,y) in rows])
    original=operand("source",rows,[0,1,4])
    current=operand("target",renamed,[5,6,8,9])
    (;search,contract,plan,state,prior,result)=compare(original,current,true)
    compare(operand("constant",[(g,x,1) for g in 0:1 for x in 0:3],[0,1]),
        operand("renamed",[(g,x,9) for x in 7:-1:4 for g in 6:-1:5],[5,6,8,9]),false)
    (;evaluation,input,domain)=current
    @test length(search.topology.entries)==2 && length(search.topology.supports)==8
    @testset "分区破坏、域不全和越界均不可重绑" begin
        bind(topology)=T.rebind_count_support(merge(search,(;topology)),plan,input,domain,contract)
        topology=search.topology
        function modified(supports,entries;program=topology.program)
            return T.CountKeyTopology(program,supports,entries,T.count_topology_digest(program,supports,entries))
        end
        @test isnothing(bind(nothing))
        @test isnothing(bind(modified(topology.supports,topology.entries;program="other")))
        @test isnothing(bind(T.CountKeyTopology(topology.program,topology.supports,topology.entries,"invalid")))
        for field in (:supports,:entries)
            for mode in (:missing,:duplicate,:misplaced,:out_of_range)
                supports,entries=deepcopy(topology.supports),deepcopy(topology.entries)
                a,b=getfield((;supports,entries),field)[1:2]
                mode==:missing && pop!(a)
                mode==:duplicate && (a[end]=b[end])
                mode==:misplaced && ((a[end],b[end])=(b[end],a[end]))
                mode==:out_of_range && (b[end]=length(renamed)+1)
                @test isnothing(bind(modified(supports,entries)))
            end
        end
        open=T.RelationTable(domain.columns,domain.scope,domain.rows,true,false,true,nothing)
        @test !T.count_rebind_ready(evaluation,input,open)
        @test isnothing(T.rebind_count_support(search,plan,input,open,contract))
        @test !T.count_key_bounded(2049,16) && T.count_key_bounded(2048,16)
        @test !T.count_key_bounded(2,17) && !T.count_key_bounded(4097,2)
        @test T.count_rebind_bounded(input,(;rows=1:4080))
        @test !T.count_rebind_bounded(input,(;rows=1:4081))
    end
    @testset "碰撞改变后重求，绑定后按原方法撤至末份支持" begin
        less=operand("one-source",filter(row->row[3]==2,renamed),[5,6,8,9])
        changed=fit(less,prior)
        @test changed.search.metadata.status==:changed
        @test isnothing(T.rebind_count_support(changed.search,changed.plan,less.input,less.domain,changed.contract))
        staged=deepcopy(state)
        remaining=copy(input.rows)
        for z in 2:3
            delete!(remaining,(5,4,z,3))
            reduced=(;rows=remaining)
            delta=plan.advance((staged,reduced,domain))
            @test delta.removed==1 && delta.disappeared==Int(z==3)
            @test T.count_state_valid(staged,reduced,contract)
            @test T.count_support_digest(staged)==T.count_support_digest(plan.init((reduced,domain)))
        end
        @test length(state.grouped[(5,)])==4 && length(staged.grouped[(5,)])==3
        T.withdraw_relation_premises!(evaluation,[input.completion_ref])
        @test !T.count_rebind_ready(evaluation,input,domain)
        @test !T.relation_support(evaluation,result.completion_ref).valid
        @test !T.exact_count_distinct(evaluation,input,domain,layout).domain_complete
    end
end
