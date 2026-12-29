module ContextTest
using Test
include("../bench/v22_context_regions.jl")
const C=ContextRegions

@testset "事前签发的新问题、反例和共同变化迁移" begin
    before=UInt8[9 9 3 0 1]
    after=UInt8[9 3 3 0 1]
    old=[(1,0,9,3)]
    now=[(0,0,9,3)]
    cls=(;id="letter",endpoint=old,windows=[[(3,0,0,4)],old,[(3,0,4,0)],C.Edit[]])
    next=C.transport(before,after,old,now,cls)
    @test next.endpoint==now
    @test next.windows[2]==now
    @test isempty(last(next.windows))
    @test_throws ErrorException C.transport(before,before,old,now,cls)
    @test_throws ErrorException C.transport(before,after,old,C.Edit[],cls)
    @test_throws ErrorException C.transport(before,after,old,now,(;cls...,windows=[old,old]))
    @test_throws ErrorException C.transport(before,after,old,[(3,0,0,4)],cls)
    C.N.with_backend(C.N.contract()) do
        commands=[(6,0,0),(6,1,0),(6,0,1)]
        for (labels,expected) in (([1,2,2],[[1,2]]),([1,2,1],[[1]]),([1,1,1],[Int[]]))
            proof=C.axis_proof(commands,labels,["e1","e2","e3"])
            @test proof.keys==expected
            @test length(only(proof.deletions))==length(only(expected))
        end
    end
end
end
