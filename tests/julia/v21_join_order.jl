using Test,TddESCat

@testset "大矩形定向探测按旧主路径枚举，含重复键、任意宽度和空交集" begin
    T=TddESCat
    @test T.join_pair_protocol(Dict())==2
    @test T.exact_join_version()=="exact-row-pairs/v2"
    bad=fill((0,),65)
    @test_throws ArgumentError T.execute_join_backend(bad,bad,"left_index","default")
    for x in (1,2,3.0,true,"3",nothing)
        @test_throws ErrorException T.join_pair_protocol(Dict("join_pair_version"=>x))
    end
    @test T.join_pair_protocol(Dict("join_pair_version"=>3))==3
    prior=T.exact_join_digests("exact-relation-join","0.2.2","default",(),(),bad,bad)
    Base.ScopedValues.with(T.JOIN_PAIR_PROTOCOL=>3) do
        @test T.exact_join_version()=="exact-row-pairs/v3"
        updated=T.exact_join_digests("exact-relation-join","0.2.2","default",(),(),bad,bad)
        @test (prior.left,prior.right)==(updated.left,updated.right) && prior.scope!=updated.scope
        @test T.exact_join_routes(0,typemax(Int))==("empty_input",nothing)
        @test T.exact_join_routes(64,64)==("index","scan")
        @test T.exact_join_routes(4097,1)==("left_index","index")
        @test T.exact_join_routes(typemax(Int),2)==("left_index","index")
        @test_throws ArgumentError T.execute_join_backend(bad,bad,"scan","default")
        @test_throws ArgumentError T.execute_join_backend(bad,bad,"galley","default")
        @test_throws ErrorException T.execute_exact_join(bad,bad;consumer="exact-relation-join",
            request_context=(;pair_version="exact-row-pairs/v2"))
        @test_throws ArgumentError T.execute_join_backend(bad,[(1,)],"left_index","default")
        for (left,right) in (([(1,),(2,),(1,)],[(1,),(1,),(2,)]),
                (fill((),64),fill((),64)),(fill((),65),fill((),64)),
                ([(i%8,"a",i%5) for i in 1:73],[(i%8,"a",i%5) for i in 1:64]),
                ([(1,)],fill((2,),4097)),(bad,Tuple[]))
            expected=Tuple{Int,Int}[(i,j) for (i,l) in enumerate(left) for (j,r) in enumerate(right) if isequal(l,r)]
            max(length(left),length(right))>32 && sort!(expected;by=reverse)
            consumer="exact-relation-join"
            first,other=T.exact_join_routes(length(left),length(right))
            attempt=T.execute_exact_join(left,right;consumer)
            @test attempt.backend==first && attempt.pairs==expected
            @test T.exact_join_pair_certificate(left,right,attempt,attempt)
            if length(expected)>1
                changed=(;pairs=reverse(expected))
                @test !T.exact_join_pair_certificate(left,right,attempt,changed)
                @test !T.exact_join_pair_certificate(left,right,changed,changed)
            end
            mktempdir() do dir
                T.with_compression_run(T.RunStore(dir)) do _
                    for _ in 1:4
                        result=T.execute_exact_join(left,right;consumer)
                        @test result.backend in (first,other) && result.pairs==expected
                    end
                    charges=T.COMPRESSION_RUN[].exact_joins.totals
                    @test all(k->k[2]!="galley" && k[1].pair_version=="exact-row-pairs/v3",keys(charges))
                    if !isnothing(other)
                        @test any(k->k[2:3]==(first,"paired_direct"),keys(charges))
                        @test any(k->k[2:3]==(other,"paired_alternative"),keys(charges))
                    end
                end
            end
        end
    end
    @test T.exact_join_version()=="exact-row-pairs/v2"
end
