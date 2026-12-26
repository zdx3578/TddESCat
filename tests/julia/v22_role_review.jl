module RoleReview
using TddESCat, Random, Test
const T=TddESCat
const N=T.NativeActionCategory
@testset "精化父样本只约束，独立组支付，空交集不抹除冲突" begin
    rng=MersenneTwister(4731)
    pool=[(i,i%3) for i in 1:7]
    N.with_backend(N.contract()) do
        for i in 1:360
            trials=NamedTuple[]
            for j in 1:rand(rng,1:7)
                possible=i%4==1 ? pool[1:1] : i%4==2 ? pool[1:0] :
                    shuffle(rng,pool)[1:rand(rng,0:7)]
                push!(trials,(;possible,index=j,group=rand(rng,(nothing,"a","b","c")),
                    status=i%4==1 || rand(rng,Bool) ? :distinguished : :ambiguous,
                    residual_version=rand(rng,1:3)))
            end
            review=T.motion_role_review(trials,pool)
            @test review.state==T.frozen_role_state(trials,pool)
            expected=Int[]
            if review.state.status==:distinguished
                for t in T.motion_role_evidence(trials)
                    if !isnothing(t.group) && all(k->trials[k].group!=t.group,expected)
                        push!(expected,t.index)
                    end
                    length(expected)==2 && break
                end
            end
            @test review.witnesses==expected
            n=rand(rng,1:25)
            options=shuffle(rng,pool)
            sites=Dict(p=>1:(isodd(i) ? n : rand(rng,1:n)) for p in pool)
            stationary=all(p->length(sites[p])==n,options)
            worst(p)=max(length(sites[p]),n+stationary-length(sites[p]))
            point=argmin(p->(worst(p),p),options)
            @test T.role_readout_selection(sites,n,options)==(point,stationary,worst(point))
        end
        @test T.motion_role_state([],pool).status==:unobserved
    end
end
end
