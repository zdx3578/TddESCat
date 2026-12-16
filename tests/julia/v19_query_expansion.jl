using Test, TddESCat

@testset "发前读集保序并统计每条声明的实际输入" begin
    T=TddESCat
    plan=["first"]
    claims=NamedTuple[
        (;channel="translation-x",reads=["a"]),
        (;channel="count-x",reads=["a","b"],expression=(ports=["definition-role/a","definition-role/b"],)),
        (;channel="count:y",reads=["c"],expression=Dict("ports"=>["definition-role/a"])),
        (;channel="count-y",reads=["c"],expression=(ports=["area"],guard=[["definition-role/x",1]])),
        (;channel="count-z",reads=["d"],expression=nothing),
        (;channel="measurement-x",reads=["e"],expression=(ports=["definition-role/a"],))]
    @test T.append_forecast_reads!(plan,claims)==(;queries=6,count_queries=4,role_count_queries=2,translations=1)
    @test plan==["first","a","b","c","d","e"]
    @test claims[2].reads==["a","b"]
    @test T.append_forecast_reads!(plan,claims).queries==length(claims) && length(plan)==6
    @test T.append_forecast_reads!(plan,[])==(;queries=0,count_queries=0,role_count_queries=0,translations=0)
end

@testset "只对仍可能分歧的通道逐定义计算最坏分割" begin
    T=TddESCat
    plain(fs)=T.query_disagreement((q for f in fs for q in f.claims),q->q.definition,String)
    claim(id,holds,value;channel="x")=(;definition=string(id),channel,holds,value)
    forecasts=[(;claims=NamedTuple[claim(1,true,3),claim(2,true,3),claim(3,nothing,7)]),
               (;claims=NamedTuple[claim(4,true,3),claim(1,nothing,7)])]
    @test isempty(T.disputed_ranking_channels(forecasts))
    @test T.ranking_disagreement(forecasts)==plain(forecasts)==0
    push!(forecasts,(;claims=NamedTuple[claim(5,true,2)]))
    @test T.disputed_ranking_channels(forecasts)==Set(["x"])
    @test T.ranking_disagreement(forecasts)==plain(forecasts)==1
    @test T.ranking_disagreement(NamedTuple[])==0
    work=T.ScalarWork("before",2)
    action=Dict("id"=>1)
    compatible=[(;claims=[claim(1,false,5),claim(2,true,4),claim(3,false,7)])]
    @test T.ranking_disagreement(compatible;work,action)==plain(compatible)==0
    @test only(work.competition).deferred==3
    push!(compatible[1].claims,claim(4,false,4))
    @test T.ranking_disagreement(compatible;work,action)==plain(compatible)==1
    @test last(work.competition).expanded==4
    # A late dissenting declaration needs all earlier identities, including
    # abstentions that retract one identity. A second channel is independent.
    outcomes=((nothing,1),(true,1),(true,2),(false,1),(false,2),(true,-0.0),(true,0.0),(true,nothing))
    for a in outcomes, b in outcomes, c in outcomes, id in (1,3)
        fs=[(;claims=NamedTuple[claim(1,a...),claim(2,b...),claim(1,true,3;channel="y")]),
            (;claims=NamedTuple[claim(id,c...),claim(2,true,3;channel="y")])]
        @test T.ranking_disagreement(fs)==plain(fs)
    end
end

@testset "大批覆盖按封存顺序回读，角色或次序漂移不得签发引用" begin
    T=TddESCat
    n=T.EFFECT_DECLARATIONS_CHUNK_ROWS+1
    digest=repeat("a",64)
    role=T.semantic_hash(nothing)
    rows=[(;channel="count",definition="d-$i",definition_version="v",context="c",query_ref="query-$i",
        operand_digest=role,port=1,predicate="g",semantics=:total,reads=["origin"],value=0,holds=true) for i in 1:n]
    forecasts=[(;choice=(;fragments=[nothing]),claims=rows)]
    checks=[(;q.channel,q.definition,q.definition_version,q.context,q.query_ref,status=:supported) for q in rows]
    @test T.coverage_queries(forecasts,checks,digest)==
        (format="sealed-effect-coverage/v1",decision_sha256=digest,count=n)
    @test length(T.coverage_queries(forecasts,checks,nothing))==n
    template=merge(rows[1],(;definition="",qualification="",query_ref=""))
    shared=T.SharedReceiptClaims(NamedTuple[template],ones(Int,n),getproperty.(rows,:definition),
        fill("qualified",n),getproperty.(rows,:query_ref))
    compact=[merge(first(forecasts),(;claims=shared))]
    @test T.coverage_queries(compact,checks,digest)==T.coverage_queries(forecasts,checks,digest)
    shared.definitions[2]="other"
    @test_throws ErrorException T.coverage_queries(compact,checks,digest)
    @test_throws ErrorException T.coverage_queries(forecasts,reverse(checks),digest)
    @test_throws ErrorException T.coverage_queries(forecasts,checks,"unsealed")
    rows[1]=merge(rows[1],(;operand_digest="different"))
    @test_throws ErrorException T.coverage_queries(forecasts,checks,digest)
    rows[1]=rows[2]
    checks[1]=checks[2]
    @test_throws ErrorException T.coverage_queries(forecasts,checks,digest)
end
