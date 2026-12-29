module DirectProjectionTests
using TddESCat, Test
const T=TddESCat
const D=T.GeneratedReads

@testset "签发原成员中间读数、同一实收和独立撤回" begin
    d=D.History()
    initial=UInt8[1 1]
    D.begin!(d,"e0",initial)
    c=(2,-1,-1)
    frames=[UInt8[2 2],UInt8[3 3],initial]
    D.advance!(d,T.AdjacentEffects.action_frame_diff("e1","e0",c,initial,frames))
    command=Dict("id"=>2)
    obs(fs;level=0)=T.PublicObservation("anonymous","episode",fs,"NOT_FINISHED",level,1,command,[2],false)
    before=obs(frames)
    index=T.DependencyIndex()
    issue=T.freeze_generated_reads(d,index,before,"e1",command)
    @test hasproperty(issue,:phase_projection)
    sub=issue.phase_projection
    @test length(sub.rows)==length(issue.phases)==2
    @test !sub.control && sub.version==1
    @test all(r->r.status=="known" && r.active==[1] && r.joint==1,sub.rows)
    @test D.permissions(index,before,"e1",command,issue)
    event=Dict{String,Any}("event_id"=>"e2","before_ref"=>"e1","sequence"=>2,
        "action"=>command,"response_blob"=>"b","completion"=>"confirmed")
    after=obs([UInt8[2 5],UInt8[3 3]])
    crossed=D.settle!(deepcopy(index),before,obs(frames;level=1),event,issue)
    @test crossed.phase_projection.counts["boundary"]==4
    short=D.settle!(deepcopy(index),before,obs(frames[1:1]),event,issue)
    @test short.phase_projection.counts["unavailable"]==2
    wrong=Base.structdiff(issue,(;phase_projection=nothing,seal=nothing))
    @test_throws ErrorException D.permissions(index,before,"e1",command,merge(wrong,(;seal=T.semantic_hash(wrong))))
    pre=deepcopy(index)
    pay=T.settle_generated_reads!(index,before,after,event,issue)
    @test pay.phase_projection.id==sub.id
    @test pay.phase_projection.cells.candidate["right_right"]==3
    @test pay.phase_projection.groups.candidate["wrong_wrong"]==1
    @test T.settle_generated_reads!(index,before,after,event,issue)==pay
    @test haskey(index.owners,sub.id) && !index.owners[sub.id].origin.control
    for (lost,status) in ((first(sub.rows).program,"retired"),(first(issue.phases).id,"withdrawn"))
        other=deepcopy(index)
        T.invalidate_dependents!(other,[lost])
        @test sub.id in other.invalid
        @test_throws ErrorException D.permissions(other,before,"e1",command,issue)
        @test_throws ErrorException T.freeze_generated_reads(d,other,before,"e1",command)
        replay=deepcopy(pre)
        T.invalidate_dependents!(replay,[lost])
        rebound=T.freeze_generated_reads(d,replay,before,"e1",command)
        @test first(rebound.phase_projection.rows).status==status
        @test first(rebound.phase_projection.rows).value===nothing
        @test rebound.phase_projection.id!=sub.id
        @test D.permissions(replay,before,"e1",command,rebound)
    end
    T.invalidate_dependents!(index,["e1"])
    @test sub.id in index.invalid
    @test_throws ErrorException T.freeze_generated_reads(d,index,before,"e1",command)
end
end
