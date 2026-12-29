using Test, TddESCat
include(joinpath(@__DIR__,"..","bench","v22_phase_projection.jl"))
let T=TddESCat, P=PhaseProjection, D=TddESCat.GeneratedReads
    @testset "Same member tuple, fixed phase" begin
        c=(2,-1,-1)
        d=D.begin!(D.History(),"s",UInt8[1 1])
        delta=T.AdjacentEffects.action_frame_diff("t","s",c,d.frame,[UInt8[2 2],UInt8[3 3],UInt8[1 1]])
        D.advance!(d,delta)
        plan=P.prepare(d,"t",c)
        @test plan.reads==["s","t"]
        @test length(plan.rows)==2
        @test all(r->r.old==r.raw==r.candidate==r.joint,plan.rows)
        @test all(r->r.projection.active==r.joint_sources==["t"],plan.rows)
        @test [r.phase for r in plan.rows]==[1,2]
        @test length(unique(r.program for r in plan.rows))==2
        @test_throws ErrorException P.prepare(d,"s",c)
        @test_throws ErrorException P.prepare(d,"t",(6,-1,1))
        @test_throws ErrorException P.reconcile([plan.rows;plan.rows])
        @test P.outcome(d,1,[1,2],1)==[2,2]
        @test P.outcome(d,1,[1,2],4)===nothing
        @test_throws ErrorException P.outcome(d,1,[1,2],0)
        D.advance!(d,T.AdjacentEffects.action_frame_diff("u","t",(1,-1,-1),d.frame,[UInt8[1 1]]))
        missing=P.project(d,(1,-1,-1),[1,2],2)
        @test missing.main.status=="no_frame"
        @test missing.main.value===nothing
        @test missing.main.active==["u"]
        @test missing.latest===nothing
        @test P.project(d,c,[1,2],2).main.value==[3,3]
        @test P.prepare(d,"u",(1,-1,-1)).rows==[]
    end
end
