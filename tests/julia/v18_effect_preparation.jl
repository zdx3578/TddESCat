using Test, TddESCat

@testset "重叠的准备关系保留全部早期对照及同一共用边" begin
    # Finite relation on four integers. Edge ids are graph indices only.
    control(i)=(;origin=i,anchor=i,baseline=nothing)
    link(i)=(;condition=(;origin=i,prepared=i+1,expected=i+2,
                producer=(i,0),consumer=(i+1,0),first=i,second=i+1,baseline=nothing),
              controls=control.(1:i),reads=String[])
    a,b=link(1),link(2)
    valid(second)=TddESCat.effect_chain_consistent([a,second])
    @test valid(b)
    @test !valid(merge(b,(;controls=[control(2)])))
    @test !valid(merge(b,(;controls=reverse(b.controls))))
    for change in ((;producer=(2,1)),(;first=5),(;origin=4),(;expected=1),(;baseline=3))
        @test !valid(merge(b,(;condition=merge(b.condition,change))))
    end
    goal=TddESCat.effect_chain_goal([a,b],String[])
    @test goal.stage==0 && goal.condition==a.condition && isempty(goal.reads)
    # A future comparison needs both earlier public labels. Reading the
    # second one at the first step must fail, even with the same endpoint.
    use_history=(;required=[(;stage=0,receipt=11),(;stage=1,receipt=12)])
    later=merge(b,(;condition=merge(b.condition,(;use_history,))))
    query=Dict("chain"=>[a,later],"stage"=>0)
    @test TddESCat.effect_trace_matches(query,11) && !TddESCat.effect_trace_matches(query,12)
    query["stage"]=1
    @test TddESCat.effect_trace_matches(query,12) && !TddESCat.effect_trace_matches(query,11)
end
