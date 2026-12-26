module NativeJointTests
using TddESCat,Test,Random
const T=TddESCat
const N=T.NativeActionCategory

function steps(cols,answers,budget)
    bindings=string.(eachindex(answers))
    rows=NamedTuple[]
    cursor=nothing
    while true
        proof=T.witnessed_joint_refinements(cols,answers;bindings,limit=budget,resume=cursor)
        push!(rows,proof)
        isnothing(proof.cursor) && break
        cursor=proof.cursor
    end
    rows
end

rng=MersenneTwister(5601)
draws=NamedTuple[]
for _ in 1:240
    n=rand(rng,1:9)
    cols=[Union{Nothing,Int}[rand(rng,(nothing,0,-1,1,5)) for _ in 1:n] for _ in 1:rand(rng,0:7)]
    answers=[Set(rand(rng,-2:3,rand(rng,1:4))) for _ in 1:n]
    budget=rand(rng,1:4)
    push!(draws,(;cols,answers,budget,reference=steps(cols,answers,budget)))
end
N.with_backend(N.contract()) do
    @testset "多元冲突、逐删见证及封存续算相同" begin
        worker=N.CHANNEL[]
        start=worker.kernel.sequence
        for (;cols,answers,budget,reference) in draws
            @test steps(cols,answers,budget)==reference
        end
        @test worker.kernel.sequence-start==sum(length(d.reference) for d in draws)
    end
    Base.include(Module(),joinpath(@__DIR__,"v21_joint_refinements.jl"))
end
end
