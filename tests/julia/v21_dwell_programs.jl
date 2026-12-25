using Test, TddESCat
module DwellTests
using Test, TddESCat
const A=TddESCat.AdjacentEffects

@testset "按可见相位的有效停留数恢复时间" begin
    @test A.dwell_cost([4,3,3])==3
    @test A.dwell_cost([4,3,3,4,3])==3
    @test A.dwell_cost([4,3,3,4,3,3])==4
    for sample in ([1,1,1],[0,3,3],[4,2,4],[3,4,3,4])
        @test isnothing(A.dwell_cost(sample))
    end
    for stride in 1:4
        history=NamedTuple[]
        track=A.SweepTrack()
        track.stride=stride
        function observe(family,k,move)
            push!(history,(;segment=1,command=(family,-1,-1),event=string(length(history)+1)))
            push!(track.rows,A.SweepRead(length(history),k*stride,(k+move)*stride))
            track.active+=move
        end
        answer(family,k=6)=A.dwell_forecast(track,history,(family,-1,-1),k*stride)
        for k in 0:5
            for j in 1:(k%3==0 ? 4 : 3)-1
                observe(1,k,0)
            end
            observe(4,k,0)
            observe(1+k%2,k,1)
        end
        @test answer(1)[2]==0
        @test answer(2)[3].cost==4
        for _ in 1:3
            observe(2,6,0)
            observe(4,6,0)
        end
        @test answer(1)[2]==stride
        @test answer(4)[2]==0
        @test answer(1)[3].paid==3
        @test answer(1)[3].active==[1,2]
        @test answer(1)[3].idle==[4]
        observe(1,6,1)
        observe(2,6,1)
        @test isnothing(answer(1))
    end
end
end
