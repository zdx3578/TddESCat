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


using Random
@testset "one conflict pair filters fields before constructing tables" begin
    rng=MersenneTwister(20261229)
    for trial in 1:1024
        m=rand(rng,2:12)
        width=rand(rng,2:8)
        n=rand(rng,0:14)
        rows=[rand(rng,0:3,width) for _ in 1:m]
        old=[rand(rng,1:width-1)]
        labels=rand(rng,0:2,m)
        raw=[rand(rng,UInt8[0,1,2],n) for _ in 1:m]
        if isodd(trial)
            rows[2][1]=rows[1][1]
            rows[2][1+only(old)]=rows[1][1+only(old)]
            labels[2]=labels[1]+1
        end
        trial%7==0 && (rows[1][rand(rng,2:width)]=-1)
        full=B.refine(rows,labels,old,raw)
        measure=C.FilterWork()
        fast=C.refine_pair(rows,labels,old,raw;work=measure)
        @test isnothing(fast)==isnothing(full)
        @test isnothing(fast) || (fast.fields==full.fields && fast.rows===rows && fast.raw===raw)
        @test measure.tried==measure.skipped+measure.tables
        @test measure.accepted==Int(!isnothing(fast))
    end
    b=[[0,1],[0,1],[0,1]]
    raw=[zeros(UInt8,4096) for _ in b]
    raw[2][4095]=1
    raw[2][4096]=1
    raw[3][4096]=1
    meter=C.FilterWork()
    # The first distinguished pair alone is insufficient. A third row
    # makes the next-to-last field invalid.
    out=C.refine_pair(b,[0,1,1],[1],raw;work=meter)
    @test out.fields==[1,-4096]
    @test (meter.tried,meter.skipped,meter.tables,meter.accepted)==(4096,4094,2,1)
    @test isnothing(C.refine_pair(b,[0,1,1],[0],raw))
    @test isnothing(C.refine_pair(b,[0,1,1],[1,2],raw))
    @test isnothing(C.refine_pair(b,[0,1,1],[1],raw[1:2]))
    @test isnothing(C.refine_pair([[0,1],[0,-1]],[0,1],[1],raw[1:2]))
end
