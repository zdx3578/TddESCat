module NotificationTests
using Test, TddESCat
include(joinpath(@__DIR__,"..","bench","v22_finite_feedback.jl"))
const B=FiniteFeedback
const T=TddESCat

function exercise(stream)
    packets=[B.F.packet(Dict("before"=>"e$(i-1)","event"=>"e$i","at"=>i,"command"=>[1,-1,-1],
                    "decision"=>"s$i","rows"=>r)) for (i,r) in pairs(stream)]
    before=deepcopy(packets)
    results=B.trace(packets)
    @test before==packets
    results
end
@testset "缺答的两个通知各走一条重放分支，同时到达不丢旁支" begin
    B.N.with_backend(B.N.contract()) do
        x=[1,1,1,3]
        y=[1,1,4,2]
        z=[4,1,4,5]
        f=[4,1,1,2]
        t=exercise([[x],[x,y,z],[x],[y,f],[z]])
        @test length(t.trials)==3
        a,b,c=t.trials
        @test a.at==b.at==2 && a.positions==2 && b.positions==5
        @test t.calls[2].paid.open==[7,7]
        @test t.calls[3].paid.needed==[0,3] && a.later[1].paid.needed==[3,3]
        @test a.muted!=b.muted && a.muted!=t.calls[2].after && b.muted!=t.calls[2].after
        @test t.calls[4].paid.open==[2,2] && a.later[2].paid.open==[4,4]
        @test a.later[2].after==t.calls[4].after
        @test t.calls[5].paid.closed==[true,true] && last(b.later).paid.closed==[false,false]
        @test last(b.later).after==t.calls[5].after
        @test c.at==4 && length(c.later)==1 && only(c.later).positions==0
        # When the only new row is muted, the original bank is still live.
        t=exercise([[x],[y],[y]])
        @test only(t.trials).muted==t.calls[1].after
        @test last(t.calls).paid.needed==[0,2]
        @test only(only(t.trials).later).paid.needed==[2,2]
        @test isempty(exercise([[x],[x]]).trials)
    end
end
end
