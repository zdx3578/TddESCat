using Test
include(joinpath(@__DIR__,"..","..","scripts","v21_relational_goals.jl"))
include(joinpath(@__DIR__,"v21_relational_contact.jl"))
const ProbeCommand = (1,-1,-1)
const Alternative = (2,-1,-1)
const NoWrites = NTuple{5,Int}[]
const Commands = [(command=ProbeCommand,edits=NoWrites),(command=Alternative,edits=NoWrites)]
const Ranking = [(0,0,0,0,0,0,-1),(0,0,0,1,0,0,-2)]
const Ordinary = (plans=[nothing,nothing],selected=2)

function support!(book,step;move=1)
    frame = zeros(UInt8,5,8)
    frame[2,3] = 7
    actual = [(2,1,7,0),(2+move,1,0,7)]
    ContactProbes.remember!(book,ProbeCommand,frame,actual,NoWrites,step)
end

@testset "Previously observed movement, ambiguity and first contact" begin
    frame = zeros(UInt8,5,8)
    frame[2,[3,5]] .= 7
    book = ContactProbes.History()
    choose() = ContactProbes.rank(book,frame,Commands,Ranking,Ordinary)
    @test choose().selected == 2
    @test length(support!(book,1)) == 1
    support!(book,2;move=-1)
    @test choose().selected == 2
    support!(book,3)
    decision = choose()
    @test decision.original == 2 && decision.selected == 1
    plan = first(decision.plans)
    @test plan.kind == :same_value && plan.after == 1 && !plan.predicted
    @test plan.history == [1,3] && plan.total == 3
    contact = copy(frame)
    contact[2,3] = 0
    contact[2,4] = 7
    later = copy(contact)
    later[2,5] = 0
    result = ContactProbes.settle!(book,ProbeCommand,decision,frame,[contact,later],
                                  [(2,1,7,0),(3,1,0,7),(4,1,7,0)],NoWrites,4)
    @test result.observation.first_hit == 1 && !result.observation.endpoint
    @test result.observation.exposed == 1 && result.observation.later
    @test choose().selected == 2
end

@testset "An occluded reference is unobservable" begin
    frame = zeros(UInt8,5,8)
    frame[2,3] = 7
    frame[2,4] = 9
    book = ContactProbes.History()
    support!(book,1)
    decision = ContactProbes.rank(book,frame,Commands,Ranking,Ordinary)
    @test first(decision.plans).kind == :same_shape && first(decision.plans).covered == 1
    covered = copy(frame)
    covered[2,3] = 0
    covered[2,4] = 7
    result = ContactProbes.settle!(book,ProbeCommand,decision,frame,[covered],[(2,1,7,0),(3,1,9,7)],NoWrites,2)
    @test result.observation.first_hit == 1 && result.observation.endpoint
    @test !result.observation.later && iszero(result.observation.exposed)
end

@testset "Clock-only or unbound movement is excluded" begin
    frame = zeros(UInt8,5,8)
    frame[2,3] = 7
    book = ContactProbes.History()
    actual = [(2,1,7,0),(3,1,0,7)]
    @test isempty(ContactProbes.remember!(book,ProbeCommand,frame,actual,[(0,3,1,0,7)],1))
    support!(book,2)
    shifted = copy(frame)
    shifted[2,4] = 9
    command = [(command=(6,1,0),edits=NoWrites),(command=Alternative,edits=NoWrites)]
    @test ContactProbes.rank(book,shifted,command,Ranking,Ordinary).selected == 2
end
