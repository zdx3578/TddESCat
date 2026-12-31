using Test
include(joinpath(@__DIR__,"../../julia/TddESCat/src/FibreInvention.jl"))
const F=FibreInvention
function images(words...)
    ntuple(i->UInt8[parse(UInt8,string(word[i])) for word in words],4)
end
@testset "equality of temporal and joint diagrams" begin
    a=F.Graph(images("0110","1001"))
    b=F.Graph(images("0110","2332"))
    c=F.Graph(images("0011","1100"))
    d=F.Graph(images("0011","2233"))
    @test F.shapes(a,1)==F.shapes(b,1)
    @test F.shapes(a,2)!=F.shapes(b,2)
    for k in 1:2
        @test F.shapes(F.Graph(images("4334","3443")),k)==F.shapes(a,k)
    end
    examples=[(a,true),(c,false)]
    base=F.solve(examples)
    @test F.syntax(base)==Any[1,"0011",true,false]
    append!(examples,[(b,false),(d,true)])
    limited=F.solve(examples,base;limit=1)
    @test isnothing(F.interpret(limited,a).value)
    @test isnothing(F.interpret(limited,b).value)
    revised=F.solve(examples,base)
    @test F.syntax(base)==Any[1,"0011",true,false]
    @test [F.interpret(revised,g).value for (g,_) in examples]==[true,false,false,true]
    @test F.syntax(revised)==F.syntax(F.solve(examples,revised))
    @test F.syntax(revised)[3][1]==F.syntax(revised)[4][1]==2
    @test isnothing(F.interpret(F.solve([(a,true),(a,false)]),a).value)
    @test_throws ArgumentError F.solve([(a,nothing)])
    @test_throws ArgumentError F.Graph((UInt8[],UInt8[1],UInt8[2],UInt8[1]))
    @test_throws ArgumentError F.shapes(b,3)
end

using Random
@testset "compile before a future frame is known" begin
    rng=MersenneTwister(20261229)
    for i in 1:160
        frames=ntuple(k->rand(rng,UInt8[0,1,2,3,4],8),4)
        g=F.Graph(frames)
        history=F.profile(frames[1:3])
        @test history==F.scope(g)
        for k in (1,2)
            for key in F.shapes(g,k)
                clause=F.Clause(k,key,false,true)
                lowered=F.lower(clause,history)
                @test F.interpret(lowered,g).value===true
                @test F.interpret(clause,g)==F.interpret(lowered,g)
            end
        end
        @test F.lower(F.Clause(1,"0123",true,false),("000",))===true
    end
    @test_throws ArgumentError F.Clause(1,"00011",false,true)
end

@testset "three observations, compare every nonempty support to unrestricted normalization" begin
    # Use the generic normalizer as the independent specification, including
    # repeated keys, relabelled colours and non-sorted coordinates.
    words=[(a,b,c) for a in UInt8[0,127,255], b in UInt8[0,127,255], c in UInt8[0,127,255]]
    groups=sort!(unique(F.pattern.(vec(words))))
    @test length(groups)==5
    for mask in 1:31
        allowed=[k for (j,k) in enumerate(groups) if !iszero(mask & (1<<(j-1)))]
        xs=filter(w->F.pattern(w) in allowed,vec(words))
        for ys in (xs,reverse(xs),repeat(xs,4))
            frames=ntuple(j->getindex.(ys,j),3)
            @test F.profile(frames)==Tuple(allowed)
            @test F.profile(frames)==Tuple(sort!(unique(F.pattern.(collect(Set(zip(frames...)))))))
        end
    end
    @test_throws ArgumentError F.profile((UInt8[],UInt8[],UInt8[]))
    @test_throws ArgumentError F.profile((UInt8[1],UInt8[2,3],UInt8[4]))
end
