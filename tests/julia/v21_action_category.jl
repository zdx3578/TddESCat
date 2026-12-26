using Test,TddESCat
module NativeActionTests
using Test,TddESCat,Random
const A=TddESCat.AdjacentEffects
const N=TddESCat.NativeActionCategory
function exercise()
    rng=MersenneTwister(439)
    cases=A.Revision[]
    for n in 1:35
        x=A.Revision()
        # Draw both polarities, including identical inputs, missing
        # dimensions, shared columns, negatives and large coordinates.
        rows=[ntuple(j->j==7 ? rand(rng,0:1)*257^4 : rand(rng,-2:1),7) for _ in 1:n]
        union!(x.accepted,rows[1:2:end])
        union!(x.rejected,n==1 ? rows : rows[2:2:end])
        if n%3==0
            push!(x.rejected,first(rows))
        end
        push!(cases,x)
    end
    xor=A.Revision()
    for x in (0,1),y in (0,1)
        push!(x==y ? xor.accepted : xor.rejected,(x,y,1,1,1,1,1))
    end
    push!(cases,xor)
    expected=A.julia_cover(cases)
    @test last(expected)[1]==3
    @test N.contract(true)===nothing
    @test N.certificate()===nothing
    @test N.solve(cases)==expected
    input=[(-7,8),(9,9),(1,1),(257,9),(1,1)]
    @test N.equalize(input)==[false,true,true,false,true]
    @test_throws ErrorException N.with_backend(()->nothing,Dict())
    N.with_backend(N.contract()) do
        N.begin_dispatch!()
        @test N.solve(cases)==expected
        @test N.solve(reverse(cases))==reverse(expected)
        @test N.equalize(input)==A.local_equalizer(input)
        @test N.equalize(reverse(input))==A.local_equalizer(reverse(input))
        @test isempty(N.equalize(Tuple{Int,Int}[]))
        initial=N.certificate()
        @test length(initial.covers)==length(cases)
        @test all(r->r.uses==2,initial.covers)
        @test sum(only(initial.equalizers).weights)==10
        @test only(initial.equalizers).uses==2
        N.begin_dispatch!()
        @test isempty(N.certificate().covers) && isempty(N.certificate().equalizers)
        @test N.equalize(input)==A.local_equalizer(input)
        @test only(initial.equalizers).uses==2 && sum(only(initial.equalizers).weights)==10
        @test only(N.certificate().equalizers).uses==1
        @test_throws ErrorException N.solve([A.Revision()])
        if haskey(ENV,"TDDE_CAP_CASE")
            TddESCat.atomic_json(ENV["TDDE_CAP_CASE"],initial)
        end
    end
    @test N.certificate()===nothing
end
@testset "原生范畴作用和穷举分离共同读取" begin
    if isnothing(N.contract())
        @test isnothing(N.certificate())
        @test N.equalize([(7,7),(3,7)])==[true,false]
        @test_throws ErrorException N.with_backend(()->nothing,Dict())
        @test_skip exercise()
    else
        exercise()
    end
end
end
