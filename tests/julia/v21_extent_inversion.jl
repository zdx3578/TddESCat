using Test,TddESCat

@testset "从外延反求可执行条件，多个极小解释保留删除反例与共享读数" begin
    T=TddESCat
    t,f,u=T.proven,T.disproven,T.unknown_truth
    values=[[t,t,t],[t,f,f],[f,t,f],[u,f,t]]
    labels=[t,f,f,u]
    proof=T.inverse_extent(values,labels;dependencies=[["a"],["a","b"],["c"]],costs=Dict("a"=>4,"b"=>1,"c"=>7))
    @test proof.status=="covered" && proof.unlabelled==[4]
    @test [a.selected for a in proof.alternatives]==[[1,2],[3]]
    @test [a.cost for a in proof.alternatives]==[5,7]
    @test first(proof.alternatives).deletion==[(column=1,row=3),(column=2,row=2)]
    @test T.inverse_extent(values,labels;max_work=1).status=="work_limit"
    @test T.inverse_extent([[u],[f]],[t,f]).status=="missing_read"
    @test T.inverse_extent([[t],[t]],[t,f]).status=="missing_distinction"
    @test T.inverse_extent([[t],[t]],[t,f];bindings=["a","a"]).status=="label_conflict"
    @test T.inverse_extent([[f]],[f]).status=="no_positive_support"
    @test isempty(only(T.inverse_extent([[t]],[t]).alternatives).selected)
    # Exhaust all small labelled tables and compare with direct subset enumeration.
    for bits in 0:511
        rows=[[isodd(bits >> (3*i+j)) ? t : f for j in 0:2] for i in 0:2]
        r=T.inverse_extent(rows,[t,f,f])
        feasible=Set(Tuple(j for j in 1:3 if isodd(mask >> (j-1))) for mask in 0:7
            if [all(v==t || !isodd(mask >> (j-1)) for (j,v) in pairs(row)) for row in rows]==[true,false,false])
        @test Set(Tuple(a.selected) for a in r.alternatives)==Set(s for s in feasible if
            !any(d->d!=s && issubset(d,s),feasible))
    end
end

@testset "不增加信息的派生维度经真实关系执行器判定新对象" begin
    T=TddESCat
    function case(id,a,b)
        f=zeros(UInt8,7,9)
        f[4,4]=9
        a && (f[4,3]=2)
        b && (f[4,5]=3)
        shape=T.ColorCell[(3,3,9)]
        T.AssociationExample(T.MotionExample(id,"pre-"*id,1,f,f,[2]),T.MotionBinding(shape,(3,3)),
            xor(a,b) ? T.proven : T.disproven)
    end
    xs=[case("red",true,false),case("both",true,true),case("square",false,true)]
    predicate=T.construct_relation(xs)
    candidates=filter(c->haskey(c,"derived_extent"),predicate.certificate["candidates"])
    if haskey(ENV,"TDDE_EXTENT_CASES")
        T.atomic_json(ENV["TDDE_EXTENT_CASES"],(;predicate.certificate,predicate.signature))
    end
    @test !isempty(candidates)
    @test all(c->c["derived_extent"].op=="exactly_one" && !c["derived_extent"].growth.information,candidates)
    for x in [xs;case("none",false,false)]
        truth=T.relation_predictions(predicate,x.sample.before,x.binding,x.sample.before_id)
        @test all(c->truth[c["entry"]["stable_id"]].verdict==x.verdict,candidates)
    end
end
