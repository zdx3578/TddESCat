module FiniteDiscoveryTests
using TddESCat, Test
const T=TddESCat
const D=T.FactorUses.FiniteDiscovery

function data(sizes;start=(0,0),change=(1,0),values=(1,3))
    n=0
    rows=Vector{D.Edit}[]
    for size in sizes
        push!(rows,[(start[1]+i*change[1],start[2]+i*change[2],values...) for i in reverse(n:n+size-1)])
        n+=size
    end
    rows
end

function fixtures()
    cases=NamedTuple[]
    function ask(blocks;extent=nothing,frame=nothing,budget=65536)
        result=D.rebuild(blocks;extent,frame,budget)
        @test result.authority===false && result.certificate.charged<=budget
        @test result==D.rebuild(reverse.(blocks);extent,frame,budget)
        rows=isnothing(frame) ? nothing : [collect(r) for r in eachrow(frame)]
        push!(cases,(;blocks,extent,frame=rows,budget,result))
        result
    end
    history=data([1,1,1,2,1,1,2,1,1,1,2])
    trial=ask(history;frame=ones(UInt8,1,24))
    @test trial.state=="solved" && trial.edits==[(14,0,1,3)]
    @test only(trial.certificate.terms).word==["times","times","quotient"]
    shifted=ask(data([1,1,2,1,1,2,1,1,1,2,1,1,2,1]))
    @test only(shifted.certificate.terms).word==["times","plus","quotient"]
    @test only(shifted.certificate.terms).args==[9,2,7] && shifted.edits==[(18,0,1,3)]
    @test only(trial.certificate.guards)==(14,0,1)
    @test ask(history;extent=(1,14)).certificate.reason=="domain"
    @test ask(history;frame=zeros(UInt8,1,24)).certificate.reason=="guard"
    for allowance in (0,1,2,6,16,49,128,trial.certificate.charged-1)
        part=ask(history;budget=allowance)
        @test part.state=="pending" && isempty(part.edits) && part.certificate.charged==allowance
    end
    @test ask(data([0,1,0,1,0,1])).edits==D.Edit[]
    @test ask(data([0,1,0,1,0,1])).state=="solved"
    @test ask(data([0,3])).state=="conflict"
    @test ask(data([1,2,3,1,1])).state=="unknown"
    @test ask(data([0,0,0])).state=="unknown"
    @test ask(data([2])).state=="unknown"
    @test ask(data([1,1,1];start=(0,20),change=(0,-2),values=(4,8))).edits==[(0,14,4,8)]
    @test ask(data([2,2,2];change=(2,2))).edits==[(12,12,1,3),(14,14,1,3)]
    @test ask(data([1,2,1,2,1,2])).edits==[(9,0,1,3)]
    @test ask(reverse(history)).certificate.reason=="domain"
    @test ask([[t] for t in ((0,0,1,3),(0,1,1,3),(1,0,1,3))]).state=="unknown"
    @test ask(data([1,1,1,1];change=(0,0))).state=="unknown"
    for n in 2:5, p in 1:3, q in 1:3, a in 0:q-1
        amounts=diff([(p*i+a)÷q for i in 0:n])
        ask(data(amounts))
    end
    @test_throws ArgumentError D.rebuild([[(0,1,1,3),(0,1,1,3)]])
    @test_throws ArgumentError D.rebuild([[(0,1,1,1)]])
    @test_throws ArgumentError D.rebuild([[(0,1,1,3)]];extent=(1,1))
    @test_throws ArgumentError D.rebuild(history;extent=(3,3),frame=ones(UInt8,1,24))
    @test_throws ArgumentError D.rebuild(history;budget=-1)
    cases
end

@testset "仅用类型投影、离散序、整数原语与折叠合成有限程序" begin
    cases=fixtures()
    if !isempty(ARGS)
        open(only(ARGS),"w") do stream
            for row in cases
                println(stream,T.JSON.json(row))
            end
        end
    end
end
end
