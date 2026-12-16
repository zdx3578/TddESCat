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
    @test plan==["first","a","a","b","c","c","d","e"]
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
    # A late dissenting declaration needs all earlier identities, including
    # abstentions that retract one identity. A second channel is independent.
    outcomes=((nothing,1),(true,1),(true,2),(false,1),(false,2),(true,-0.0),(true,0.0),(true,nothing))
    for a in outcomes, b in outcomes, c in outcomes, id in (1,3)
        fs=[(;claims=NamedTuple[claim(1,a...),claim(2,b...),claim(1,true,3;channel="y")]),
            (;claims=NamedTuple[claim(id,c...),claim(2,true,3;channel="y")])]
        @test T.ranking_disagreement(fs)==plain(fs)
    end
end
