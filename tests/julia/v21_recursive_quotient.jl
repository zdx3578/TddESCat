using Test
include(joinpath(@__DIR__,"../../julia/TddESCat/src/AdjacentEffects.jl"))
const Effects=AdjacentEffects
@testset "incomparable read programs" begin
    inputs=[Effects.QuotientInput((6,column,3),(6,4,3),(0,0),1,1,zeros(UInt8,8,8))
        for column in [2,3,5,6]]
    axis=Effects.quotient_axis(inputs,(:displacement,:identity,nothing))
    children=Effects.coarsen_quotient_axis(axis,inputs,Vector{Int}[])
    @test any(item->item.column==[1,1,2,2],children)
    @test any(item->item.column==[1,2,2,1],children)
    @test Effects.quotient_minima([[1,1,2,2],[1,2,2,1]],[1,2,3,4])==[[1,2]]
    @test Effects.quotient_minima([[1,1,2,2],[2,2,1,1]],[1,1,2,2])==[[1],[2]]
    @test Effects.quotient_minima([[1,1,2,2],[2,2,1,1]],[1,1,2,1])==Vector{Int}[]
end

Effects.with_quotient_backend(only(ARGS)) do worker
    @testset "native factor, inverse image and conflict" begin
        proof=Effects.quotient_factor!(worker,[[1,2,1,2],[2,1,2,1]],[2,1,2,1])
        @test proof.table[proof.classes]==[2,1,2,1]
        @test isempty(Effects.quotient_factor!(worker,[[1,1,1]],[1,1,2]).table)
        @test Effects.quotient_factor!(worker,Vector{Int}[],[1,1]).table==[1]
        proof.table[1]=42
        cached=Effects.quotient_factor!(worker,[[1,2,1,2],[2,1,2,1]],[2,1,2,1])
        @test cached.table[cached.classes]==[2,1,2,1]
        @test Effects.quotient_stats(worker).cache_hits>0
        @test_throws ArgumentError Effects.quotient_factor!(worker,[[1,3]],[1,1])
    end
    @testset "discover only necessary before-frame distinctions" begin
        # Finite relation test, not a game or a simulated environment.
        samples=Effects.QuotientSample[]
        for index in 1:4
            image=zeros(UInt8,2,2)
            image[2,2]=index%2
            input=Effects.QuotientInput((2,-1,-1),(1,-1,-1),(0,0),2,1,image)
            output=iseven(index) ? Effects.Edit[] : [(0,0,0,1)]
            push!(samples,Effects.QuotientSample(input,output,string(index),string(index+1)))
        end
        learning=Effects.QuotientLearning(worker)
        rules=Effects.QuotientRule[]
        Effects.fit_quotient!(learning,samples,:screen,rules)
        @test length(rules)==1
        @test only(only(rules).axes).program==(:public_cell,:at,4)
        @test all(Effects.instantiate_quotient(only(rules),sample.input).result==sample.endpoint for sample in samples)
        unknown=deepcopy(samples[1].input)
        unknown.frame[2,2]=2
        @test isnothing(Effects.instantiate_quotient(only(rules),unknown))
        @test learning.counts[:invented_reads]==1
        memory=Effects.Memory(;quotient=worker)
        memory.quotient=learning
        Effects.boundary!(memory)
        @test isempty(memory.quotient.rules) && isempty(memory.quotient.trials)
    end
end
