module PhaseRegionTests

using Test, TddESCat
const T=TddESCat
const N=T.NativeActionCategory
const G=T.GeneratedReads
const A=T.AdjacentEffects

const frame=zeros(UInt8,5,6)
click(x,y)=Dict("id"=>6,"x"=>x,"y"=>y)
function path(value=2)
    f=copy(frame)
    f[2,3]=value
    [frame,f,frame]
end
obs(frames,action;level=0)=T.PublicObservation("unknown","unknown",frames,"NOT_FINISHED",level,2,action,[6],false)

function history(arms)
    d=G.begin!(G.History(),"e0",frame)
    for (n,(x,y,windows)) in enumerate(arms)
        G.advance!(d,A.action_frame_diff("e$n",d.before,(6,x,y),d.frame,windows;menu=[6]))
    end
    d
end

function release(d;index=T.DependencyIndex(),cmd=click(2,2),windows=path(),level=0)
    prior=obs([d.frame],click(1,1))
    plan=T.freeze_generated_reads(d,index,prior,d.before,cmd)
    after=obs(windows,cmd;level)
    event=Dict{String,Any}("event_id"=>"next","before_ref"=>d.before,
        "sequence"=>100,"action"=>cmd,"completion"=>"confirmed","response_blob"=>"original")
    result=T.settle_generated_reads!(index,prior,after,event,plan)
    @test T.settle_generated_reads!(index,prior,after,event,plan)==result
    (;index,prior,plan,after,event,result)
end

function exercise()
    original=[(1,1,path()),(3,3,path())]
    d=history(original)
    q=release(d)
    @test hasproperty(q.plan,:region)
    r=q.plan.region
    @test r.version==1 && !r.control && r.status=="issued"
    opt=only(r.options)
    @test opt.kind=="interval" && opt.proof==["e1","e2"]
    @test opt.phases==3 && opt.words==[(9,[(2,0,2),(3,2,0)])]
    @test opt.added>0 && isempty(opt.conflicts)
    @test q.result.region.status=="supported" && only(q.result.region.outcomes).complete
    @test r.id in keys(q.index.owners) && q.index.owners[r.id].origin.kind==:generated_phase_read
    @test q.index.owners[r.id].origin.control==false
    @test !any(z->z.id==r.id,q.result.uses)
    @test !any(row->any(e->e.id==r.id,row.effects),T.discovery_forecasts(d,q.prior,d.before,[(6,2,2)]))
    @test isnothing(T.freeze_generated_reads(d,q.index,q.prior,d.before,click(2,2);isolated=true))
    @test_throws ErrorException G.permissions(q.index,q.prior,d.before,click(2,3),q.plan)
    bad=merge(q.plan,(;region=merge(r,(;control=true))))
    @test_throws ErrorException G.permissions(q.index,q.prior,d.before,click(2,2),
        merge(bad,(;seal=T.semantic_hash(Base.structdiff(bad,(;seal=nothing))))))
    T.invalidate_dependents!(q.index,["e1"])
    @test r.id in q.index.invalid
    @test_throws ErrorException G.permissions(q.index,q.prior,d.before,click(2,2),q.plan)
    case=release(history([(1,2,path()),(2,3,path())]))
    @test only(case.plan.region.options).kind=="product"
    @test case.result.region.status=="supported"
    miss=release(d;windows=[frame,frame,frame])
    @test miss.result.region.status=="refuted"
    @test only(miss.result.region.outcomes).mismatch==(;phase=2,site=9,expected=2,actual=0)
    @test miss.plan==q.plan
    short=release(d;windows=[path();[frame]])
    @test short.result.region.status=="refuted" && only(short.result.region.outcomes).mismatch.site==0
    border=release(d;level=1)
    @test border.result.region.status=="unknown" && isempty(border.result.region.outcomes)
    @test !haskey(border.index.owners,border.plan.region.id)
    # Two incompatible trajectories cross at a fresh command. Neither wins.
    split=history([(2,0,path()),(2,4,path()),(0,2,path(3)),(4,2,path(3))])
    clash=release(split)
    @test clash.plan.region.status=="disputed" && length(clash.plan.region.options)==2
    @test clash.result.region.status=="disputed" && count(o->o.complete,clash.result.region.outcomes)==1
    for skipped in (history(original[1:1]),history([(1,1,path()),(1,1,path())]),
            history([(1,1,[frame]),(3,3,[frame])]), history([(1,1,[frame,frame]),(3,3,[frame,frame])]),
            history([(1,1,path()),(2,2,path())]),history([(3,3,path()),(4,4,path())]),
            history([original;(1,2,path(3))]),history([original;(1,1,path(3))]))
        empty=release(skipped)
        @test !hasproperty(empty.plan,:region) && !hasproperty(empty.result,:region)
    end
    (;r,q.result.region,clash=clash.result.region)
end

@testset "按同画面命令重组完整轨迹，原问题与控制投票隔离" begin
    pure=exercise()
    N.with_backend(N.contract()) do
        @test exercise()==pure
    end
end
end
