module MenuWithdrawalTests
using Test
include("../bench/v22_phase_menu_withdrawal.jl")
const M=PhaseMenuWithdrawal
const T=M.T
const D=M.D

@testset "实际改答者撤证，保留原承诺，重建不能越过失效来源" begin
    initial=fill(UInt8(0),1,2)
    d=D.begin!(D.History(),"e0",initial)
    deltas=T.AdjacentEffects.ActionFrameDiff[]
    index=T.DependencyIndex()
    command=Dict("id"=>1)
    obs(frames)=T.PublicObservation("anonymous","episode",frames,"NOT_FINISHED",0,2,command,[1,2],false)
    before=obs([initial])
    for (i,(a,x,y)) in enumerate([(2,1,2),(1,2,3),(2,3,1),(1,3,3),(1,1,1)])
        frames=[fill(UInt8(x),1,2),fill(UInt8(y),1,2),initial]
        delta=T.AdjacentEffects.action_frame_diff("e$i",d.before,(a,-1,-1),d.frame,frames;menu=[1,2])
        push!(deltas,delta)
        D.advance!(d,delta)
    end
    plan=D.freeze(d,index,before,d.before,command)
    trial=M.prepare(d,index,before,deltas,plan,command)
    @test !isnothing(trial)
    @test trial.issue.changed==findall(i->plan.phase_projection.rows[i].value!=
        fill(plan.phases[i].value,length(plan.phases[i].members)),eachindex(plan.phases))
    @test trial.issue.restored==plan.seal
    @test !isempty(trial.issue.programs)
    @test any(a->a.source=="e5" && isnothing(a.plan),trial.issue.sources)
    @test all(a->a.seal!=plan.seal,trial.issue.programs)
    @test isempty(index.invalid)
    @test D.permissions(index,before,d.before,command,plan)
    event=Dict{String,Any}("event_id"=>"e6","before_ref"=>"e5","sequence"=>6,
        "action"=>command,"response_blob"=>"public","completion"=>"confirmed")
    after=obs([fill(UInt8(1),1,2),fill(UInt8(1),1,2),initial])
    result=D.settle!(index,before,after,event,plan)
    challenge=M.settle(trial,index,before,after,event,plan,result)
    @test challenge.restored==T.semantic_hash(result)
    @test get(result.phase_projection.cells.candidate,"wrong_right",0)>=2
    @test get(last(challenge.programs).payment.cells.candidate,"wrong_right",0)==0
    @test plan.phase_projection.id ∉ index.invalid
    @test D.settle!(index,before,after,event,plan)==result
    @test_throws ErrorException M.prepare(d,T.DependencyIndex(),before,deltas[2:end],plan,command)
end
end
