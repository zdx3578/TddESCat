using Test,TddESCat

@testset "同一数值前沿的反例分区仅生成一次证明" begin
    T=TddESCat
    state(i)=(;features=Dict("a"=>i,"b"=>i),slots=Dict{String,Int}())
    function learn!(f,event,i,y;instance="g")
        T.observe_numeric!(f,event,0,y,state(i);guard_input=(;instance,meters=()))
    end
    Base.ScopedValues.with(T.NUMERIC_GUARD_COVER=>true) do
        f=T.ScalarFrontier()
        learn!(f,"p",0,0)
        learn!(f,"n",1,1)
        key(i,s)=(T.ScalarProgram(i),((s,0),))
        claims=[f.claims[key(i,s)] for i in (0,1) for s in ("a","b")]
        proofs=[c.numeric_cover for c in claims]
        @test all(p->p.anchor=="p" && p.negatives==["n"],proofs)
        @test all(p->p.cover===first(proofs).cover,proofs)
        @test proofs[1].negatives===proofs[3].negatives
        @test allunique([p.expression for p in proofs])
        @test all(claims[i].answers !== claims[j].answers for i in eachindex(claims) for j in 1:i-1)
        @test all(c->c.answers==Dict("p"=>:positive,"n"=>:outside),claims)
        @test all(p->p.cover.requirements==[(source="n",columns=[1])],proofs)
        restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(f))))
        @test restored.claims==f.claims
        @test restored.claims[key(0,"a")].numeric_cover.cover===restored.claims[key(1,"b")].numeric_cover.cover
        learn!(restored,"n2",2,1)
        @test restored.claims[key(0,"a")].numeric_cover.negatives==["n","n2"]
        @test first(proofs).negatives==["n"]
        learn!(restored,"counter",0,1)
        @test isnothing(restored.claims[key(0,"a")].numeric_cover)
        @test restored.claims[key(0,"a")].answers["counter"]==:counterexample
        @test !haskey(f.claims[key(0,"a")].answers,"counter")
        learn!(f,"different",2,1;instance="other")
        @test isnothing(f.claims[key(0,"a")].numeric_cover)
    end
end

@testset "相同训练判决推导守卫，未来反例仍可拆分" begin
    T=TddESCat
    function prepared()
        f=T.ScalarFrontier()
        for (e,x,y,features) in (("left",0,0,Dict("a"=>0,"b"=>0)),("right",0,1,Dict("a"=>1,"b"=>1)),
                ("missing",0,0,Dict("a"=>0)))
            push!(f.order,e)
            state=(;features,slots=Dict{String,Int}())
            f.rows[e]=(;state,before=x,after=y,phase=:final,guard_input=(instance="g",meters=()))
        end
        push!(f.literals,("a",0),("b",0))
        for code in (0,1,2)
            T.remember_term!(f,T.ScalarProgram(code);immediate=true)
        end
        return f
    end
    Base.ScopedValues.with(T.NUMERIC_GUARD_COVER=>true) do
        f,ref=prepared(),prepared()
        seeds=T.NumericSeedBatch()
        batch=T.numeric_partition_batch()
        for term in f.terms
            T.seed_numeric_guards!(ref,term)
            T.seed_numeric_guards!(f,term;batch,seeds)
        end
        @test f.claims==ref.claims && f.work==ref.work
        @test seeds.reuses==2 && seeds.projected==4
        key(i,k)=(T.ScalarProgram(i),((k,0),))
        @test f.claims[key(0,"b")].answers["missing"]==:unresolved
        @test f.claims[key(0,"a")].answers!==f.claims[key(1,"a")].answers
        T.observe_numeric!(f,"split",1,1,(features=Dict("a"=>0),slots=Dict{String,Int}());
            guard_input=(instance="g",meters=()))
        @test f.claims[key(0,"a")].answers["split"]==:positive
        @test f.claims[key(1,"a")].answers["split"]==:counterexample
        partial=prepared()
        delete!(partial.claims[(first(partial.terms),())].answers,"missing")
        isolated=T.NumericSeedBatch()
        T.seed_numeric_guards!(partial,first(partial.terms);seeds=isolated)
        @test isempty(isolated.patterns)
    end
end
