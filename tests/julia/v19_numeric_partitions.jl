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
