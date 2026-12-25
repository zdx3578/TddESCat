# Geometry and ranking invariants on small arrays, independent of SDK sessions.
using Test
include(joinpath(@__DIR__,"..","..","scripts","v21_relational_goals.jl"))

const Motion = (1,-1,-1)
const Other = (2,-1,-1)
const Scores = [(0,0,0,0,0,0,-1),(0,0,0,1,0,0,-2)]

function predict(book,before,edits;witness=edits,scores=Scores)
    proposals = [(command=Motion,edits=edits),(command=Other,edits=empty(edits))]
    RelationalGoals.rank(book,before,proposals,[witness,empty(edits)],scores)
end

@testset "Contact, partial self overlap, and repeated evidence" begin
    frame = zeros(UInt8,5,8)
    frame[2,[2,3,5]] .= 4
    edits = [(0,1,1,4,0),(0,3,1,0,4)]
    book = RelationalGoals.Evidence()
    decision = predict(book,frame,edits)
    goal = first(decision.plans)
    @test goal.kind == :same_value && goal.after == 1 && goal.before == 2
    @test goal.shift == (1,0) && goal.area == 2
    @test decision.original == 2 && decision.selected == 1
    @test isempty(book.trials)
    negative = RelationalGoals.settle!(book,Motion,decision,frame,frame)
    @test !negative.arrived && !negative.departed && negative.retained && !negative.hit
    retry = predict(book,frame,edits)
    @test first(retry.plans).errors == 1 && 0 < first(retry.plans).bonus < goal.bonus
    endpoint = copy(frame)
    endpoint[2,2] = 0
    endpoint[2,4] = 4
    @test RelationalGoals.settle!(book,Motion,retry,frame,endpoint).hit
    repeat = predict(book,frame,edits)
    @test first(repeat.plans).errors == 1 && first(repeat.plans).hits == 1
    @test !first(repeat.plans).fresh && first(repeat.plans).bonus == 0
    @test repeat.selected == repeat.original
    @test predict(RelationalGoals.Evidence(),frame,edits).selected == 1
end

@testset "Shape overlap and rare reference" begin
    frame = zeros(UInt8,6,9)
    frame[3,2:3] .= 7
    frame[3,5:6] .= 9
    edits = [(0,1,2,7,0),(0,2,2,7,0),(0,4,2,9,7),(0,5,2,9,7)]
    book = RelationalGoals.Evidence()
    plan = first(predict(book,frame,edits).plans)
    @test plan.kind == :same_shape && plan.after == 0 && plan.shift == (3,0)
    frame[3,6] = 0
    small = [(0,1,2,7,0),(0,3,2,0,7)]
    decision = predict(book,frame,small)
    @test first(decision.plans).kind == :scarce && first(decision.plans).after == 1
    changed = copy(frame)
    changed[3,2] = 0
    changed[3,4] = 7
    changed[3,5] = 0
    failed = RelationalGoals.settle!(book,Motion,decision,frame,changed)
    @test failed.arrived && failed.departed && !failed.retained && !failed.hit
end

@testset "No fabricated motion without a supported translation" begin
    frame = zeros(UInt8,6,9)
    frame[3,2:3] .= 7
    frame[3,5] = 8
    book = RelationalGoals.Evidence()
    edits = [(0,1,2,7,0),(0,3,2,0,7)]
    @test isnothing(first(predict(book,frame,edits;witness=edits[1:1]).plans))
    @test isnothing(first(predict(book,frame,edits[2:2]).plans))
    @test isnothing(first(predict(book,frame,[(0,1,2,7,0),(0,4,2,8,7)]).plans))
    contrary = [(0,1,2,7,0),(0,3,2,0,7),(0,4,2,8,0)]
    @test isnothing(first(predict(book,frame,contrary).plans))
    @test_throws ErrorException predict(book,frame,[(0,1,2,8,0),(0,3,2,0,7)])
    priority = [Scores[1],(1,0,0,1,0,0,-2)]
    @test predict(book,frame,edits;scores=priority).selected == 2
end
