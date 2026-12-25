module CoverOrderTests
using Test,TddESCat
const A=TddESCat.AdjacentEffects

function read_cover(values,above;observed=nothing,swap=false)
    p=(3,3)
    nodes=[A.RebindAnchor(p,[(0,0,UInt8(c))],(0,0,0,0)) for c in values]
    ratios=[(i-1,length(nodes)-1) for i in eachindex(nodes)]
    frame=isnothing(observed) ? nothing : fill(UInt8(observed),6,6)
    A.rebind_nodes(nodes,ratios,(p,p,swap),above;observe=frame)
end

@testset "覆盖次序仅区分决定可见颜色的成员" begin
    p=(3,3)
    for colors in ((4,5,6),(4,6,5),(5,4,6),(5,6,4),(6,4,5),(6,5,4))
        relation=falses(3,3)
        @test p in read_cover(colors,relation).unknown
        seen=read_cover(colors,relation;observed=6)
        top=findfirst(==(6),colors)
        @test count(relation)==2 && count(relation[top,:])==2
        @test seen.dots[p]==6 && seen.owner[p]==top && isempty(seen.unknown)
        replay=read_cover(colors,relation)
        @test isempty(replay.unknown) && replay.dots[p]==6 && replay.owner[p]==top
        @test count(relation)==2
        # A later conflicting observation blocks this order.
        @test p in read_cover(colors,relation;observed=4).unknown
        @test p in read_cover(colors,relation).unknown
    end

    rel=falses(3,3)
    @test p in read_cover((3,5,3),rel;observed=3).unknown
    @test !any(rel)
    @test p in read_cover((3,5,3),rel;observed=8).unknown
    @test !any(rel)
    rel[1,2]=true
    same=read_cover((3,5,3),rel)
    @test same.dots[p]==3 && isempty(same.unknown) && same.owner[p]==0
    @test isnothing(A.rebind_retained(same,p,:move))
    @test p in read_cover((3,5,3),rel;swap=true).unknown
    rel[2,3]=rel[3,1]=true
    @test p in read_cover((3,4,5),rel).unknown
    # A single visible member can cover all participants of a lower cycle.
    large=falses(4,4)
    large[1:3,1:3].=rel
    large[4,1:3].=true
    top=read_cover((3,4,5,7),large)
    @test isempty(top.unknown) && top.owner[p]==4 && top.dots[p]==7
end
end
