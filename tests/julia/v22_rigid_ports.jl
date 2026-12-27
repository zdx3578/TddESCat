module RigidPortChecks
using Test, TddESCat, Random
const T=TddESCat
const N=T.NativeActionCategory
const A=T.AdjacentEffects
function sample(rng)
    cells=[(0,0,3),(1,0,2),(0,1,5),(1,1,3)]
    shape=copy(cells)
    append!(shape,[(i,0,rand(rng,2:5)) for i in 2:rand(rng,2:8)])
    sort!(shape)
    frame=zeros(UInt8,11,17)
    x,y=rand(rng,1:6),rand(rng,1:8)
    for (i,j,c) in shape
        frame[1+j+y,1+i+x]=c
    end
    rand(rng,Bool) && (frame[2+y,1+x]=4)
    rand(rng,Bool) && (frame[1+y,x]=2)
    frame,(;background=0,poses=T.response_poses(shape))
end
bind((frame,rule))=T.rigid_bind(frame,T.response_index!(IdDict(),frame),rule)
@testset "同样成员数与像素集不能替代带方向的双向关系" begin
    rng=MersenneTwister(241)
    cases=[sample(rng) for _ in 1:45]
    old=bind.(cases)
    @test 0<count(!isnothing,old)<length(old)
    N.with_backend(N.contract()) do
        memo=N.SectionMemo()
        cells=[(0,0,1),(1,0,2),(2,0,3)]
        left=T.rigid_ports(cells)
        @test T.rigid_correspondence(left,T.rigid_ports(reverse(cells)),memo)
        @test T.rigid_correspondence(left,copy(left),memo)
        first_cost=N.section_cost(memo)
        @test T.rigid_correspondence(left,copy(left),memo)
        @test N.section_cost(memo).queries==first_cost.queries
        # Change a directed endpoint, leaving every member and value intact.
        i=only(findall(r->r.site==(0,0) && r.role==(2,1,0),left))
        r=left[i]
        flipped=copy(left)
        flipped[i]=A.RegisteredReading((2,-1,0),r.site,r.value)
        @test !T.rigid_correspondence(left,flipped,memo)
        @test !T.rigid_correspondence(flipped,left,memo)
        @test !T.rigid_correspondence(left,left[2:end],memo)
        @test !T.rigid_correspondence(left[2:end],left,memo)
        @test !T.rigid_correspondence(left,T.rigid_ports([(0,0,1),(1,0,3),(2,0,2)]),memo)
        @test_throws ArgumentError T.rigid_ports([cells;cells])
        for (x,y) in zip(cases,old)
            @test bind(x)==y
        end
    end
end
end
