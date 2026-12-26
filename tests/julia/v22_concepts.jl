module NativeConceptTests
using Test, TddESCat, Random
const T=TddESCat
const N=T.NativeActionCategory
const Q=Rational{BigInt}
rng=MersenneTwister(5455)
observations=NamedTuple[]
for _ in 1:160
    objects=string.(1:rand(rng,0:10))
    attrs=collect(1:rand(rng,0:9))
    cells=Dict((o,a)=>rand(rng,(T.proven,T.disproven,T.unknown_truth))
        for o in objects for a in attrs if rand(rng,Bool))
    seeds=[objects[findall(rand(rng,Bool,length(objects)))] for _ in 1:rand(rng,0:10)]
    isempty(objects) || append!(seeds,[[first(objects),first(objects)],objects,objects])
    args=(objects,attrs,cells,seeds)
    push!(observations,(;args,expected=T.relational_factors(args...)))
end
cases=Matrix{Q}[Q[0 1 1;1 0 0;1 1 1],Q[0 0;0 0],Q[(big(2)^256+1)//3 -1;0 7//(big(2)^188)]]
for h in 0:6,w in 0:6,_ in 1:3
    a=Q[rand(rng,-3:3)//rand(rng,1:4) for i in 1:h,j in 1:w]
    w>=2 && (a[:,2]=a[:,1])
    push!(cases,a)
end
expected=T.rational_rank_factor.(cases)
legal=Bool[1 0;0 1]
partial=T.rational_cut([2 nothing;nothing 3];legal,zero_extend=true)
N.with_backend(N.contract()) do
    worker=N.CHANNEL[]
    @testset "三值闭包、种子重合、来源与未知" begin
        start=worker.kernel.sequence
        for (;args,expected) in observations
            v=T.relational_factors(args...)
            @test v==expected
            closed=[c.extent for c in v.concepts]
            @test T.relational_factors(args[1:3]...,closed).concepts==v.concepts
            for o in v.objects,a in v.attributes
                @test T.factor_incidence(v,o,a)==get(args[3],(o,a),T.unknown_truth)
            end
        end
        @test worker.kernel.sequence>start
        @test_throws ArgumentError T.relational_factors(["x"],[1],Dict(),[["other"]])
        cells=Dict((1,1)=>T.proven,(3,1)=>T.disproven)
        @test only(T.relational_factors(1:3,[1],cells,[[1]]).concepts)==
            (;extent=[1],intent=[1],possible=[1,2])
    end
    @testset "精确有理分解与独立合法域" begin
        start=worker.kernel.sequence
        for (a,reference) in zip(cases,expected)
            actual=T.rational_rank_factor(a)
            @test actual==reference
            @test actual.left*actual.right==a
        end
        @test worker.kernel.sequence-start==count(!isempty,cases)
        @test T.rational_cut([2 nothing;nothing 3];legal,zero_extend=true)==partial
        @test T.rational_cut([2 nothing;nothing 3];legal).status==:nonrectangular_legal_domain
        @test T.rational_cut([2 nothing;nothing 3]).status==:unknown_legal_cell
        @test T.rational_cut([1 1;2 2]).factor.rank==1
    end
end
end
