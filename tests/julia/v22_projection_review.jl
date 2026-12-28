using Test,Random
include(joinpath(@__DIR__,"../../julia/TddESCat/src/AdjacentEffects.jl"))
const Effects=AdjacentEffects
include(joinpath(@__DIR__,"../bench/v22_test_kernel.jl"))
const A=Effects

with_test_kernel(only(ARGS)) do worker
    @testset "同令同址的不相容输出拒绝全部作者，预测顺序保留首个最大范围" begin
        # A split in the known region is evidence even when the current
        # colour is new. Neither case produces a certified hold.
        index=(;records=[(;prior=fill(UInt8(2),2,2),change=(;command=(6,0,0))) for i in 1:2])
        examples=[A.RoleExample(i,(0,0),(6,0,0),0,[v,1]) for (i,v) in enumerate((1,0))]
        model=(;examples,pattern=[(0,0,1),(0,1,1)])
        proposal=(;role=model,command=(6,0,0),targets=[(0,0,1,0)])
        blocked=Dict{Int,BitSet}()
        readings=A.contact_reviews!(worker,index,fill(UInt8(3),2,2),[proposal],blocked)
        @test only(readings)==(;slot=1,color=3,status=:split_unknown,witness=(1,2))
        @test isempty(blocked)
        rng=MersenneTwister(503)
        for i in 1:250
            jobs=[(;pattern=1:rand(rng,1:6)) for _ in 1:rand(rng,1:7)]
            pending=[(;command=(rand(rng,1:5),-1,-1),
                targets=[(x,0,0,rand(rng,1:3)) for x in rand(rng,0:2):4])
                for _ in 1:rand(rng,0:20)]
            review=A.review_projections(worker,jobs,pending)
            @test review.job==argmax([length(job.pattern) for job in jobs])
            conflicts=findall(pending) do p
                any(q->q.command==p.command && any(a->any(b->a[1:2]==b[1:2] && a[4]!=b[4],q.targets),p.targets),pending)
            end
            @test review.conflicts==conflicts
        end
        role=(;pattern=[(0,0,2),(1,0,2)])
        origins=[(0,0),(2,0)]
        jobs=[(;role.pattern,origins)]
        offer(x,v)=(;command=(6,x,0),origin=(0,0),role,targets=[(0,0,2,v)])
        pending=[offer(2,4),offer(2,4),offer(1,4),offer(2,5)]
        plan=A.RoleOffers()
        work=A.ProjectionWork()
        A.apply_projection_review!(worker,work,plan,jobs,pending)
        @test pending==[offer(1,4)]
        @test work.expected==(role.pattern,(0,0))
        @test length(plan.deferred)==3 && plan.counts[:incompatible]==3
        @test plan.joint.rejected==[1,2,4] && plan.joint.retained==[3]
        @test plan.joint.proofs==[(;anchor=1,selected=[3],unknown=Int[],core=Int[]),
                                  (;anchor=4,selected=Int[],unknown=Int[],core=[1])]
        mixed(a,v)=(;command=(a,-1,-1),origin=(0,0),role,targets=[(0,0,2,1),(1,0,2,v)])
        votes=[mixed(1,2),mixed(1,3),mixed(2,2)]
        plan=A.RoleOffers()
        A.apply_projection_review!(worker,work,plan,jobs,votes)
        @test votes==[mixed(2,2)]
        @test plan.joint.rejected==[1,2]
        @test plan.joint.proofs==[(;anchor=1,selected=[3],unknown=Int[],core=Int[]),
                                  (;anchor=2,selected=Int[],unknown=Int[],core=[2])]
    end
end
