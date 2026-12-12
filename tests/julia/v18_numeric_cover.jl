using Test, TddESCat

@testset "数值守卫按已知反例生成极小联合条件" begin
    T=TddESCat
    x=Dict("a"=>0,"b"=>0,"c"=>0)
    a=merge(x,Dict("a"=>1))
    b=merge(x,Dict("b"=>1))
    both=merge(a,Dict("b"=>1))
    solve(rows)=T.numeric_guard_distinctions(x,rows,collect(eachindex(rows)))
    alternatives=solve([both])
    @test [only(r.literals) for r in alternatives]==[("a",0),("b",0)]
    @test all(r->r.path=="singleton",alternatives)
    proof=only(solve([a,b,a]))
    @test proof.path=="joint_cover"
    @test proof.literals==[("a",0),("b",0)]
    @test proof.cover.selected==[1,2]
    @test proof.cover.deletion==[(column=1,source=1),(column=2,source=2)]
    @test length(proof.cover.requirements)==3
    @test isempty(solve([a,b,x]))
    @test isempty(solve([a,Dict("a"=>0,"c"=>0)]))
    @test isempty(solve([a,Dict("b"=>1)]))
    @test isempty(solve(Dict{String,Int}[]))
    @test_throws DimensionMismatch T.numeric_guard_distinctions(x,[a,b],[1])
end

@testset "有限整数真值表按新增行重开并保留原枚举队列" begin
    T=TddESCat
    # The labels are the rows of a Boolean cube, with integer outputs.
    # There is no action, observation stream or simulated response.
    function append_point!(f,label,y;instance="cube")
        features=Dict(string(k)=>Int(v=='1') for (k,v) in zip("abc",label))
        state=(;features,slots=Dict{String,Int}())
        T.observe_numeric!(f,label,0,y,state;guard_input=(;instance,meters=()))
    end
    function cube()
        f=T.ScalarFrontier()
        append_point!(f,"000",0)
        append_point!(f,"100",1)
        append_point!(f,"010",1)
        return f
    end
    ordinary=Base.ScopedValues.with(T.NUMERIC_GUARD_COVER=>false) do
        cube()
    end
    Base.ScopedValues.with(T.NUMERIC_GUARD_COVER=>true) do
        f=cube()
        term=T.ScalarProgram(0)
        ab=(term,(("a",0),("b",0)))
        abc=(term,(("a",0),("b",0),("c",0)))
        live(f,k)=any(pair->first(pair)==k,T.numeric_claims(f))
        @test !live(ordinary,ab) && live(f,ab)
        @test f.work==ordinary.work && f.cursor==ordinary.cursor && f.grammar_cursor==ordinary.grammar_cursor
        @test f.claims[ab].cover_only
        @test f.claims[ab].numeric_cover.anchor=="000"
        @test f.claims[ab].numeric_cover.negatives==["100","010"]
        state=f.rows["000"].state
        images(instance)=T.numeric_images(f,state,0;instance)
        expr=f.claims[ab].numeric_cover.expression
        @test any(r->r.expression==expr && r.value==0,images("cube"))
        @test !any(r->r.expression==expr,images("other"))
        original=deepcopy(f.claims)
        T.advanced_numeric_frontier(f,4)
        @test f.claims==original
        append_point!(f,"001",1)
        @test !live(f,ab) && live(f,abc)
        @test isnothing(f.claims[ab].numeric_cover)
        restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(f))))
        @test T.numeric_meaning(restored)==T.numeric_meaning(f)
        @test restored.claims[abc].numeric_cover==f.claims[abc].numeric_cover
        append_point!(restored,"001",nothing)
        @test !live(restored,abc) && !live(restored,ab)
        @test isnothing(restored.claims[abc].numeric_cover)
        append_point!(restored,"001",1;instance="other")
        @test !live(restored,abc)
        append_point!(restored,"001",1)
        @test live(restored,abc) && restored.order==f.order
        @test restored.claims[abc].numeric_cover==f.claims[abc].numeric_cover
    end
end

@testset "旧整数行仅按同一输入输出和来源补回守卫依据" begin
    T=TddESCat
    Base.ScopedValues.with(T.NUMERIC_GUARD_COVER=>true) do
        # Integer table entries only. The first row has no history column.
        f=T.ScalarFrontier()
        input=(instance="table",meters=())
        state(a,b)=(features=Dict("a"=>a,"b"=>b),slots=Dict{String,Int}())
        T.observe_numeric!(f,"00",0,0,state(0,0);reads=["x","00"])
        T.observe_numeric!(f,"10",0,1,state(1,0);guard_input=input)
        T.observe_numeric!(f,"01",0,1,state(0,1);guard_input=input)
        ab=(T.ScalarProgram(0),(("a",0),("b",0)))
        old=f.rows["00"]
        @test !haskey(f.claims,ab)
        reread=merge(old,(guard_input=input,))
        supplement(row;before="x",capacity=nothing)=T.backfill_numeric_guard!(f,"00",before,row,capacity)
        @test !supplement(old)
        @test !supplement(reread;before="unrelated")
        @test !supplement(reread;capacity=1)
        @test !supplement(merge(reread,(before=1,)))
        @test !supplement(merge(reread,(after=1,)))
        @test !supplement(merge(reread,(after=nothing,)))
        @test !supplement(merge(reread,(state=state(0,1),)))
        @test f.rows["00"]==old && !haskey(f.claims,ab)
        queue=copy(f.work)
        @test supplement(reread)
        @test f.rows["00"]==reread && f.rows["00"].reads===old.reads
        @test f.work==queue && f.cursor==f.grammar_cursor==0
        @test f.claims[ab].numeric_cover.anchor=="00"
        @test !supplement(reread)
        T.observe_numeric!(f,"00",0,0,old.state;reads=old.reads)
        @test isnothing(f.claims[ab].numeric_cover)
        @test !any(pair->first(pair)==ab,T.numeric_claims(f))
    end
end
