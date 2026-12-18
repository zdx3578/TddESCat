using Test, TddESCat, Random

@testset "真实读者的稀疏执行逐行等价并保留删项来源" begin
    T=TddESCat
    function corpus()
        graph=T.DependencyIndex()
        a=(;family="numeric_guard",reads=["p"],receipt=(;phase=1,anchor=1,fields=["x"]),
            pairs=[[(3,1)],[(3,2)]],proof=T.minimal_distinction_cover([[1],[1]];sources=[2,3]))
        b=(;family="count_decoder",reads=["q"],receipt=(;phase=1),
            pairs=[[(3,1),(4,4)],[(1,1),(4,0)]],
            proof=T.minimal_distinction_cover([[1],[2]];sources=[(1,2),(2,3)]))
        T.publish_discovery_traces!(graph,Dict(:numeric_guard=>a),"a")
        T.publish_discovery_traces!(graph,Dict(:count_decoder=>b),"b")
        graph
    end
    event,before="动作","前件"
    groups=Dict(r=>"确认"*r for r in ("a","b","p","q",event,before))
    graph=corpus()
    inputs=T.available_discovery_sources(graph,[event,before];groups,role_inputs=true)
    @test all(T.role_digest(v)==T.response_digest(v) for v in inputs)
    learned=T.derive_role_cover(inputs,groups)
    memo=T.RoleCoverMemory()
    Base.ScopedValues.with(T.ROLE_COVER_MEMORY=>memo) do
        @test T.role_memory()===memo
        @test isnothing(fetch(@async T.role_memory()))
        source=T.receipt_role_method(graph,groups,event,before)
        @test source.definition==learned.definition
        @test source===T.receipt_role_method(graph,groups,event,before)
        rng=MersenneTwister(213)
        decks=[[(0,0,1,2),(0,0,1,2)],[(0,0,1,2),(1,0,1,2)],[(0,0,1,2),(0,1,1,2)],
               [(0,0,1,2),(1,1,1,2),(0,1,1,2),(1,0,1,2)]]
        for n in 2:64
            push!(decks,[(rand(rng,0:4),rand(rng,0:4),rand(rng,0:2),rand(rng,3:4)) for _ in 1:n])
        end
        for rows in decks
            cases=[(;event,before,context=(a,b),inputs=(;x,y),answer=(x,y)) for (x,y,a,b) in rows]
            flat=T.count_key_cover(rows,(2,3),(0,1),(0,1))
            old=T.generate_role_cover(learned,cases,groups)
            result=T.receipt_role_projection(source,rows,groups,event,before)
            @test result.definition==old.definition
            @test result.work==old.work
            @test result.proof==old.material.cover==flat.proof
            @test T.verified_count_projection(rows,result.proof)
            empty!(result.proof.selected)
            foreach(r->empty!(r.columns),result.proof.requirements)
            empty!(result.proof.deletion)
            @test T.receipt_role_projection(source,rows,groups,event,before).proof==flat.proof
        end
        @test haskey(memo.templates,(0x03,0x02,0x01))
        @test length(memo.templates)<=8
        # A real group change must recompute the derivation. A withdrawn
        # confirmation group invalidates it even if its event is unchanged.
        changed=merge(groups,Dict("p"=>"other"))
        updated=T.receipt_role_method(graph,changed,event,before)
        @test updated.definition!=source.definition
        @test updated.definition==T.derive_role_cover(inputs,changed).definition
        for id in ("other",updated.definition,updated.owner,groups[event],event,first(updated.ids))
            push!(graph.invalid,id)
            @test isnothing(T.receipt_role_method(graph,changed,event,before))
            @test isnothing(memo.last)
            delete!(graph.invalid,id)
            @test T.receipt_role_method(graph,changed,event,before).definition==updated.definition
        end
        @test isnothing(T.receipt_role_method(graph,merge(groups,Dict(event=>groups["q"])),event,before))
        T.receipt_role_method(graph,groups,event,before)
        T.invalidate_dependents!(graph,["p"])
        @test isnothing(T.receipt_role_method(graph,groups,event,before))
        @test isnothing(memo.last)
        # A retained source cannot suppress the publication digest check.
        T.receipt_role_method(corpus(),groups,event,before)
        fresh=corpus()
        input=first(T.available_discovery_sources(fresh,[event,before];groups,role_inputs=true))
        input.pairs[1][1]=(3,4)
        @test_throws ErrorException T.receipt_role_method(fresh,groups,event,before)
    end
    @test isnothing(T.role_memory())
end

@testset "新旧来源排序与复核一致，包括较早来源后来才具备资格的情况" begin
    T=TddESCat
    graph=T.DependencyIndex()
    groups=Dict{String,Union{Nothing,String}}("event"=>"t","before"=>"u")
    memo=T.RoleCoverMemory()
    function record(i,family)
        event="step-$i"
        before="prev-$i"
        groups[event]=iszero(i%4) ? nothing : "g$(i%3)"
        groups[before]="g$(i%2)"
        proof=T.minimal_distinction_cover([[1],[2]];sources=[(1,2),(2,3)])
        trace=(;family=String(family),reads=[before],receipt=(;phase=i),
            pairs=[[(1,2),(1,1)],[(2,2),(1,2)]],proof)
        source=only(T.publish_discovery_traces!(graph,Dict(family=>trace),event))
        return T.method_owner(family,source.definition)
    end
    function compare()
        expected=T.available_discovery_sources(graph,["event","before"];groups,role_inputs=true)
        result=T.receipt_source_entries(graph,groups,"event","before")
        if length(expected)<2
            @test isnothing(result)
        else
            @test [t.material for t in result]==expected
            @test [t.definition for t in result]==T.response_digest.(expected)
        end
    end
    Base.ScopedValues.with(T.ROLE_COVER_MEMORY=>memo) do
        for i in 1:24
            T.register_consumer!(graph,"unrelated-$i",(;kind=:other);reads=["r"])
        end
        ids=String[]
        compare()
        for i in 1:16
            push!(ids,record(i,isodd(i) ? :numeric_guard : :count_decoder))
            compare()
        end
        @test length(memo.directory.left)==length(memo.directory.right)==8
        for i in 1:16
            groups["step-$i"]="step-$i"
            groups["prev-$i"]="prev-$i"
            compare()
        end
        for i in 1:12
            groups["event"]="step-$i"
            compare()
            push!(graph.invalid,ids[i])
            compare()
            delete!(graph.invalid,ids[i])
            old=graph.owners[ids[i]]
            T.forget_consumer!(graph,ids[i])
            compare()
            T.register_consumer!(graph,ids[i],merge(old.origin,(;published=graph.generation+1));reads=old.reads)
            compare()
        end
        groups["event"]=nothing
        compare()
        groups["event"]="t"
        compare()
        @test !isnothing(memo.pairing)
        T.withdraw_capability!(memo.pairing.catalog,:pair_by_independent_groups,1)
        @test_throws ErrorException T.receipt_source_entries(graph,groups,"event","before")
    end
    for v in (0,1,9,10,89,123456,typemax(Int),typemin(Int))
        value=(;answer=(v,v),data=[v],event="中文",phase=:tested)
        @test T.role_digest(value)==T.response_digest(value)
    end
end
