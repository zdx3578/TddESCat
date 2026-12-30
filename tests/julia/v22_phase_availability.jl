module PhaseAvailabilityTests
using Test, TddESCat
const T=TddESCat
const G=T.GeneratedReads
const N=T.NativeActionCategory
include(joinpath(@__DIR__,"..","bench","v22_observation_probe.jl"))
const A=UInt8[1 1 0]
const B=UInt8[1 1 1]
obs(frames,code=1;state="NOT_FINISHED")=T.PublicObservation("anonymous","episode",frames,state,0,1,
    Dict("id"=>code),[1,2,3],false)
event(n)=Dict{String,Any}("event_id"=>"e$n","before_ref"=>"e$(n-1)","sequence"=>n,
    "action"=>Dict("id"=>1),"completion"=>"confirmed","response_blob"=>"blob$n")
function live!(d,index,n,frames)
    e=event(n)
    before=obs([d.frame])
    after=obs(frames)
    issue=G.freeze(d,index,before,d.before,e["action"])
    result=G.settle!(index,before,after,e,issue)
    @test G.settle!(index,before,after,e,issue)==result
    G.advance!(d,T.AdjacentEffects.action_frame_diff(e["event_id"],d.before,(1,-1,-1),d.frame,frames))
    (;issue,result)
end

function trigger(;constant=false)
    d=G.begin!(G.History(),"e0",A)
    index=T.DependencyIndex()
    endpoint=constant ? A : B
    first=live!(d,index,1,[A,UInt8[5 5 0],endpoint])
    second=live!(d,index,2,[endpoint])
    @test !hasproperty(first.result,:phase_availability)
    @test !hasproperty(second.issue,:phase_availability)
    @test count(t->t.status=="unknown" && t.phase==2,second.result.uses)==2
    request=only(second.result.phase_availability.received)
    @test request.sites==[1,2] && request.source=="e2" && request.origin==second.issue.seal
    @test request.issuer==only(second.issue.phases).id
    @test haskey(index.owners,request.id)
    (;d,index,request)
end

function experiment()
    (;d,index,request)=trigger()
    projected=G.freeze(d,index,obs([B]),"e2",Dict("id"=>1))
    ticket=projected.phase_availability
    @test only(ticket.trials).mode=="defer" && !ticket.control
    @test only(ticket.programs).path==[(0,3,1)]
    @test only(ticket.programs).witnesses==[(1,1)]
    probe=ObservationProbe.issue(d,index,projected)
    @test only(probe.removals).notice==request.id
    @test only(probe.removals).restored==ticket.id
    @test !hasproperty(G.freeze(d,index,obs([B]),"e2",Dict("id"=>2)),:phase_availability)
    @test !hasproperty(G.freeze(d,T.DependencyIndex(),obs([B]),"e2",Dict("id"=>1)),:phase_availability)
    other=deepcopy(index)
    T.invalidate_dependents!(other,[request.issuer])
    @test request.id in other.invalid
    @test_throws ErrorException G.permissions(other,obs([B]),"e2",Dict("id"=>1),projected)
    withdrawn=G.freeze(d,other,obs([B]),"e2",Dict("id"=>1))
    @test only(withdrawn.phase_availability.trials).mode=="withdrawn"
    @test isempty(withdrawn.phase_availability.programs)
    stripped=Base.structdiff(projected,(;phase_availability=nothing,seal=nothing))
    @test_throws ErrorException G.permissions(index,obs([B]),"e2",Dict("id"=>1),
        merge(stripped,(;seal=T.semantic_hash(stripped))))
    boundary=G.settle!(deepcopy(index),obs([B]),obs([B];state="WIN"),event(3),projected)
    @test only(boundary.phase_availability.uses).status=="boundary"
    @test boundary.phase_availability.waiting==0
    bad=live!(d,index,3,[B,B,B])
    @test bad.issue==projected
    paid=bad.result.phase_availability
    revoked=ObservationProbe.settlement(index,bad.issue,bad.result)
    @test only(revoked.rows).lost==true
    @test only(revoked.rows).renewed==only(paid.received).id
    @test only(paid.uses).status=="refuted" && only(paid.uses).missed==2
    @test isnothing(only(paid.uses).colours)
    @test only(paid.retired)==only(ticket.programs).id && only(paid.retired) in index.invalid
    child=only(paid.received)
    @test child.generation==2 && child.parent==request.id && child.failure==only(paid.retired)
    @test child.id ∉ index.invalid && child.issuer ∉ index.invalid
    again=live!(d,index,4,[B,UInt8[5 6 1],B])
    @test only(again.issue.phase_availability.trials).mode=="read"
    @test (1,3,1) in only(again.issue.phase_availability.programs).path
    recovered=only(again.result.phase_availability.uses)
    @test !only(ObservationProbe.settlement(index,again.issue,again.result).rows).lost
    @test recovered.status=="supported" && recovered.colours==[5,6]
    @test recovered.agreed==recovered.disagreed==1 && recovered.missed==0
    @test again.result.phase_availability.waiting==0
    @test haskey(index.owners,recovered.id)
    for ref in ("e1","e2","e3","e4",child.id,request.id,request.origin,request.issuer)
        check=deepcopy(index)
        T.invalidate_dependents!(check,[ref])
        @test recovered.id in check.invalid
    end
    @test recovered.id ∉ index.invalid
    (;ticket,paid,recovered)
end

@testset "缺相位触发实际用途，局部撤证、恢复新读法及再结算" begin
    pure=experiment()
    N.with_backend(N.contract()) do
        @test experiment()==pure
    end
    (;d,index)=trigger(;constant=true)
    ticket=G.freeze(d,index,obs([A]),"e2",Dict("id"=>1)).phase_availability
    @test only(ticket.programs).status=="inseparable" && only(ticket.trials).mode=="unanswered"
end
end
