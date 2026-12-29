module TransferScopeTest
using Test
include("../bench/v22_transfer_scope.jl")
const S=TransferScopeTrials
const SHAPE=[(0,0,7),(1,0,7)]
frame(x,y)=UInt8[0 x 0 0;0 7 7 0;0 0 y 0]
function proof(inputs,outputs)
    rows=[(;panel=k,event="e$k",origin=(1,1),output=v) for (k,v) in pairs(outputs)]
    S.resolve(SHAPE,rows,inputs)
end

@testset "角色迁移只按训练异答增读并保留全部极小替代" begin
    S.N.with_backend(S.N.contract()) do
        p=proof([frame(0,0),frame(1,1)],[[3,2],[3,2]])
        @test p.status=="constant" && isempty(p.ports) && p.keys==[Int[]]
        @test S.apply(p,frame(2,2),(1,1)).after==[3,2]
        p=proof([frame(0,0),frame(1,1)],[[3,2],[3,3]])
        @test p.status=="narrowed" && p.radius==1
        @test p.ports==[(0,-1),(1,1)] && p.keys==[[1],[2]]
        @test p.deletions==[[(1,1,2)],[(2,1,2)]]
        @test S.apply(p,frame(1,0),(1,1)).status=="disagreement"
        @test S.apply(p,frame(2,2),(1,1)).status=="unbound"
        @test S.apply(p,frame(1,1),(1,1);exclude=[1]).after==[3,3]
        @test isnothing(S.apply(p,frame(1,1),(1,1);exclude=[1,2]).after)
        inputs=[frame(x,y) for x in 0:1 for y in 0:1]
        outputs=[fill(x⊻y,2) for x in 0:1 for y in 0:1]
        p=proof(inputs,outputs)
        @test p.keys==[[1,2]]
        @test all(S.apply(p,f,(1,1)).after==v for (f,v) in zip(inputs,outputs))
        @test isnothing(S.apply(p,inputs[1],(1,1);exclude=[2]).after)
        a,b=frame(0,0),frame(0,0)
        p=proof([a,b],[[1,1],[1,2]])
        @test p.status=="inseparable" && isempty(p.keys)
        @test isnothing(S.apply(p,b,(1,1)).after)
        b[1,1]=4
        p=proof([a,b],[[1,1],[1,2]])
        @test p.radius==2 && p.ports==[(-1,-1)]
        @test isnothing(S.apply(p,b,(0,0)).after)
        @test_throws ErrorException S.learn([Dict("frame"=>zeros(2,2),"arms"=>[],"answers"=>[])])
        @test_throws ErrorException S.predict([],[],Dict("frame"=>[],"commands"=>[],"menu"=>[],"answers"=>[]))
    end
end
end
