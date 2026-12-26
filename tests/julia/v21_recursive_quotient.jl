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
        @test only(only(rules).axes).program==(:relative_cell,:member,(1,1))
        # Same relation under a different coordinate binding.
        shifted=zeros(UInt8,3,3)
        shifted[3,3]=1
        rebound=Effects.QuotientInput((2,-1,-1),(1,-1,-1),(1,1),2,1,shifted)
        @test Effects.quotient_read(rebound,only(only(rules).axes).program)==1
        @test isnothing(Effects.quotient_read(rebound,(:relative_cell,:member,(2,2))))
        @test all(Effects.instantiate_quotient(only(rules),sample.input).result==sample.endpoint for sample in samples)
        unknown=deepcopy(samples[1].input)
        unknown.frame[2,2]=2
        @test isnothing(Effects.instantiate_quotient(only(rules),unknown))
        @test learning.counts[:relative_inventions]==1
        # An earlier, visually inseparable pair must not hide a later split.
        inputs=[samples[1].input,samples[1].input,samples[2].input]
        axes=Effects.primitive_quotient_axes(inputs)
        @test Effects.invent_quotient_axes!(axes,inputs,[1,2,2])==1
        @test last(axes).program==(:public_cell,:at,4)
        @test last(axes).column==[1,1,2]
        # A different, unobserved command cannot inherit confirmation.
        foreign=Effects.QuotientInput((3,-1,-1),(1,-1,-1),(0,0),2,1,samples[1].input.frame)
        @test isnothing(Effects.instantiate_quotient(only(rules),foreign))
        memory=Effects.Memory(;quotient=worker)
        memory.quotient=learning
        Effects.boundary!(memory)
        @test isempty(memory.quotient.rules) && isempty(memory.quotient.trials)
    end
end

@testset "all members or none and no borrowed contrast" begin
    port=(value=4,observed=2,sites=[(0,0),(1,0)],sensitive=true,invented=true)
    report=(members=[port],)
    partial=Effects.integrate_members!(report,Set{Effects.Edit}(),Effects.Edit[],Effects.Edit[],
        falses(1,2),Set([(0,0)]),nothing,false)
    @test isempty(partial.extra)
    group=Effects.integrate_members!(report,Set{Effects.Edit}(),Effects.Edit[],Effects.Edit[],
        falses(1,2),Set{Effects.Address}(),nothing,false)
    @test group.extra==[(0,0,2,4),(1,0,2,4)]
    @test group.invented==group.extra==group.eligible
    @test Effects.member_value(port.sites,2,Dict((0,0)=>4)) == -1
    @test Effects.member_value(port.sites,2,Dict((0,0)=>4,(1,0)=>4)) == 4
    baseline=(expects_empty=false,edits=[(0,1,0,2,5)],)
    option=(quotient=(eligible=group.extra,),)
    choices=[(1,-1,-1),(2,-1,-1)]
    owners=Dict((0,edit...)=>Set([last(choices)]) for edit in group.extra)
    evidence=(previous=(endpoint=[(0,0,4,2)],),)
    result=Effects.quotient_control(evidence,[baseline,option],choices,1,owners)
    @test result.reason==:quotient_experiment
    @test result.targets==[(0,0,0,2,4)]
    opposed=(expects_empty=true,edits=NTuple{5,Int}[],)
    @test Effects.quotient_control(evidence,[opposed,option],choices,1,owners).reason==:quotient_contrast
end
