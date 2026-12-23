using Test,TddESCat

function cardinality_fixture(i,n;episode="visible-frame",d=4)
    T=TddESCat
    frame=UInt8[0 3 0;3 2 3;0 3 0]
    for (index,(x,y)) in enumerate(((1,2),(2,1),(2,3),(3,2)))
        index>n && (frame[x,y]=0x00)
    end
    parts=T.color_components(frame).groups
    role=T.effect_role((;family=:selection,basis=only(filter(s->first(s)[3]==2,parts))))
    observed=T.observed_relation_context(frame,role.binding,"e$i";episode)
    input=T.cardinality_operand(observed,d,3)
    return (;observed,input,n)
end

function cardinality_sources(i,n;d=4)
    T=TddESCat
    ex=cardinality_fixture(i,n;d)
    @test T.observed_neighbor_profile(ex.observed,d).counts[4]===n
    x=T.cardinality_support(ex.observed,ex.input)
    @test T.cardinality_count(x)===n
    return x
end

@testset "只有已调用的两个真值消费者才能约束新的请求" begin
    T=TddESCat
    anchor=cardinality_sources(2,1)
    example=cardinality_sources(3,2)
    pair(x,y=anchor;reader="distinct_count")=T.cardinality_pair(x,y,reader,
        (T.cardinality_count(x)>0,T.cardinality_count(x)==T.cardinality_count(y)))
    @test T.propose_cardinality_request(pair(anchor)).status===:shared_reply
    zero=cardinality_sources(1,0)
    @test T.propose_cardinality_request(pair(zero)).status===:shared_reply
    @test T.propose_cardinality_request(pair(zero,zero)).status===:shared_reply
    @test T.propose_cardinality_request(pair(example);max_work=1).status===:work_limit
    learned=T.propose_cardinality_request(pair(example))
    @test learned.status===:candidate && learned.method.extra==("past",)
    @test learned.binding.operation.arguments==(:name,:range,:natural)
    @test !isempty(learned.method.summary.fields)
    @test !isempty(learned.method.prior) && !isempty(only(learned.method.deletions).rounds)
    @test learned.method.summary.cut!=learned.method.summary.second
    @test !isempty(learned.rejected)
    test=T.check_cardinality_withdrawal(learned.binding,example)
    @test test.restored==2 && test.remaining==1 && test.removed!=test.retained
    recovered=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(learned.method))))
    @test recovered==learned.method
    for n in 0:4
        x=cardinality_sources(7+n,n)
        r=T.verify_cardinality_request(learned.binding,pair(x;reader="count_guard_pattern"))
        @test map(t->t.truth,r)==(n>0,n==1)
        @test map(t->t.seen,r)==(min(n,1),min(n,2))
        @test map(t->t.complete,r)==(n==0,n<2)
        @test first(r).args[1:2]==last(r).args[1:2] && first(r).args[3]!=last(r).args[3]
    end
    @test_throws ErrorException pair(example;reader="table")
    @test_throws ErrorException T.cardinality_pair(example,anchor,"distinct_count",(true,true))
    @test_throws ErrorException T.verify_cardinality_request(learned.binding,pair(zero,zero))
    @test_throws ErrorException T.cardinality_count(merge(example,(;rows=merge(example.rows,(;closed=false)))))
    @test_throws ErrorException T.cardinality_count(merge(example,(;closure=("","id"))))
    @test_throws ErrorException pair(example,cardinality_sources(11,1;d=8))
    @test isnothing(cardinality_fixture(8,2;episode="hypothetical-frame").input)
    ex=cardinality_fixture(8,2)
    alien=cardinality_fixture(9,2)
    @test isnothing(T.cardinality_support(ex.observed,alien.input))
    @test_throws ArgumentError T.cardinality_operand(ex.observed,4,16)
    evidence=T.cardinality_support(ex.observed,ex.input)
    T.withdraw_relation_premises!(ex.observed.context,[first(evidence.rows.proofs).ref])
    @test isnothing(T.cardinality_support(ex.observed,ex.input))
end
