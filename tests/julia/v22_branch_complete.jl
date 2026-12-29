using Test
include(joinpath(@__DIR__,"../../julia/TddESCat/src/BranchRevisions.jl"))
include(joinpath(@__DIR__,"../../julia/TddESCat/src/BranchClosure.jl"))
const B=BranchRevisions
const C=BranchClosure

@testset "complete two-field semantics and query minimality" begin
    count=0
    for cells in Iterators.product(ntuple(_->(-1,0,1,2),4)...)
        all(==(-1),cells) && continue
        rows=[[3,(i-1)÷2,mod(i-1,2)] for i in 1:4 if cells[i]>=0]
        labels=Int[c for c in cells if c>=0]
        b=B.Basis(rows,labels,[UInt8[] for _ in rows],[1,2])
        c=C.compile_pair(b)
        variants=B.Reader[]
        B.enumerate_programs(2) do p
            push!(variants,B.compile_reader(b,p))
        end
        reference=Dict{Tuple,Any}()
        for x in -1:2,y in -1:2
            direct=Set(B.predict(r,[3,x,y]).value for r in variants)
            delete!(direct,nothing)
            reference[(x,y)]=length(direct)==1 ? only(direct) : nothing
        end
        for (q,y) in reference, first in (1,2)
            result=C.run(c,[3,q...],UInt8[],first)
            remaining=Set(z for (r,z) in reference if r[first]==q[first])
            @test result.value==y
            @test length(result.read)==(length(remaining)==1 ? 1 : 2)
            adapted=C.query(c,[3,q...],UInt8[],first;adaptive=true)
            other=3-first
            choices=Set(z for (r,z) in reference if r[other]==q[other])
            @test adapted.next==(length(remaining)>1 && length(choices)==1 ? other : first)
            @test adapted.value==y && adapted.read==result.read
            count+=1
        end
    end
    @test count==8160
end

@testset "absent sources and partial rows" begin
    b=B.Basis([[9,1],[9,1],[9,2]],[4,6,4],[UInt8[2],UInt8[3],UInt8[3]],[1,-1])
    c=C.compile_pair(b)
    @test C.run(c,[9,0],UInt8[2],2)==(;value=4,read=(-1,))
    @test C.run(c,[9,0],UInt8[],2)==(;value=nothing,read=(-1,1))
    @test C.run(c,[8,0],UInt8[2],1)==(;value=nothing,read=())
    @test_throws ArgumentError C.run(c,[9,0],UInt8[2],3)
    @test_throws ArgumentError C.compile_pair(B.extend(b,2))
    @test_throws ArgumentError C.compile_pair(B.Basis(b.rows,b.labels,[UInt8[2],UInt8[2],UInt8[3]],b.fields))
end
