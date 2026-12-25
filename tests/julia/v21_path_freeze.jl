# Run with the ordered-01 source root and a tree containing the compare callback.
using Test
include(joinpath(@__DIR__,"..","bench","v21_path_freeze.jl"))

@testset "hypothetical cursor never learns its own predictions" begin
    memory=Effects.Memory()
    state=Effects.GeneratedEffects()
    source=Effects.FrameFibers()
    source.sequence.steps=4
    source.sequence.forecast[(0,1)]=(3,8)
    memory.fibers[Effects.TemporalKey]=source
    state.rebindings.observed=fill(UInt8(1),2,3)
    state.ordered.previous=3
    push!(state.ordered.clock,(1,0))
    state.sweeps.segment=9
    cursor,branch=path_cursor(memory,state)
    @test isnothing(cursor.previous)
    @test cursor.rules===memory.rules
    @test cursor.fibers!==memory.fibers
    @test isempty(cursor.fibers[Effects.TemporalKey].sequence.forecast)
    @test memory.fibers[Effects.TemporalKey].sequence.steps==4
    @test memory.fibers[Effects.TemporalKey].sequence.forecast[(0,1)]==(3,8)
    @test branch.ordered.previous==0
    @test isempty(branch.rebindings.observed)
    @test !isempty(state.rebindings.observed)
    @test branch.sweeps.history===state.sweeps.history
    @test branch.sweeps.segment!=state.sweeps.segment
    @test branch.rebindings!==state.rebindings
    @test branch.archive===state.archive
    empty!(branch.ordered.clock)
    branch.ordered.previous=4
    branch.blocks.through=3
    cursor.previous=Effects.Change("-1","0",(1,-1,-1),(2,3),Vector{Effects.Edit}[],[(1,0,1,2)])
    @test isnothing(memory.previous)
    @test state.ordered.previous==3
    @test state.ordered.clock==Set([(1,0)])
    @test state.blocks.through==0
    @test isempty(memory.seen)
    @test isempty(state.ordered.cases)
    @test isempty(state.sweeps.history)
end

@testset "explicit net, order and missing projection" begin
    frame=UInt8[1 2 3;4 5 6]
    cmd=(1,-1,-1)
    silent=(;edits=NTuple{5,Int}[],expects_empty=false)
    move=(;edits=[(0,1,1,5,8)],expects_empty=false)
    gap=(;windows=Vector{Effects.Edit}[],count=nothing)
    order=(;windows=[[(1,1,5,8)]],count=1)
    returned=(;windows=[[(1,1,5,8)],[(1,1,8,5)]],count=2)
    @test isnothing(path_image(frame,cmd,silent,gap))
    @test isnothing(path_image(frame,(7,-1,-1),move,order))
    @test path_image(frame,cmd,merge(silent,(;expects_empty=true)),gap)==frame
    @test path_image(frame,cmd,silent,returned)==frame
    @test path_image(frame,cmd,move,order)==UInt8[1 2 3;4 8 6]
    @test path_image(frame,cmd,move,gap)==UInt8[1 2 3;4 8 6]
    @test_throws ErrorException path_image(frame,cmd,move,returned)
    @test_throws ErrorException path_image(frame,cmd,silent,merge(order,(;count=2)))
    @test_throws ErrorException path_image(frame,cmd,silent,merge(order,(;windows=[[(1,1,1,8)]])))
    @test_throws ErrorException path_image(frame,cmd,merge(move,(;edits=repeat(move.edits,2))),gap)
    @test frame==UInt8[1 2 3;4 5 6]
    @test path_next(frame,cmd,[cmd,(7,-1,-1)],1,[1,7])==:next_isolated
    @test path_next(frame,cmd,[cmd,(6,0,0)],1,[1])==:next_menu
    @test path_next(frame,cmd,[cmd,(6,3,0)],1,[1,6])==:next_extent
    @test path_next(frame,cmd,[cmd],1,[1])==:tail
    @test path_next(frame,cmd,fill(cmd,5),5,[1])==:complete
    @test path_next(frame,cmd,fill(cmd,5),2,[1])==:continue
    @test path_next(nothing,cmd,fill(cmd,5),2,[1])==:no_prestate
end
