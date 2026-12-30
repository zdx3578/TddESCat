module StepFollowupTests
using Test, TddESCat
const T=TddESCat
isdefined(T,:StepFollowup) || include(joinpath(@__DIR__,"../../julia/TddESCat/src/StepFollowup.jl"))
const F=isdefined(T,:StepFollowup) ? T.StepFollowup : StepFollowup
const G=T.GeneratedReads

action(id,x=-1,y=-1)=id==6 ? Dict("id"=>6,"x"=>x,"y"=>y) : Dict("id"=>id)
obs(frames,a;level=0)=T.PublicObservation("public","episode",frames,"NOT_FINISHED",level,2,
    a,[1,2,3,4,5,6,7],false)
event(n,a)=Dict{String,Any}("event_id"=>"e$n","before_ref"=>"e$(n-1)","sequence"=>n,
    "action"=>a,"completion"=>"confirmed","response_blob"=>"blob$n")
function step!(b,k,n,before,frames,a,groups;reader=nothing,paid=nothing,pair=nothing,
               level=0,isolated=false)
    e=event(n,a)
    order=Dict{String,Any}("before_ref"=>e["before_ref"],"action"=>a)
    check=Dict{String,Any}()
    if !isnothing(reader)
        order["generated_reads"]=reader
        check["generated_reads"]=paid
    end
    if !isnothing(pair)
        order["generated_methods"],check["generated_methods"]=pair
    end
    isolated && (order["isolated_probe"]=true)
    F.settle!(b,k,order,check,e,groups;before=obs([before],a),after=obs(frames,a;level))
end

@testset "逐步自省从已付事件建窗，重复结算不能推动时钟" begin
    k=T.OnlineKnowledge()
    b=F.book()
    @test F.verify(b)
    f=UInt8[0 0 1]
    groups=Dict("e$i"=>"e$i" for i in 1:12)
    for n in 1:12
        r=step!(b,k,n,f,[f],action(1),groups;isolated=true)
        @test r.ordinal==n
        @test r.window.start==5*fld(n-1,5)+1
        @test r.window.stop==n
        @test r.window.complete==(n%5==0)
        @test r.window.first.member_accuracy===nothing
        @test r.pending.total==0
        @test F.verify(b)
        @test_throws ErrorException step!(b,k,n,f,[f],action(1),groups;isolated=true)
    end
end

function replay_reads(frame,trace;alias=false,suppress=false)
    k=T.OnlineKnowledge()
    b=F.book()
    d=G.begin!(G.History(),"e0",frame)
    groups=Dict("e$i"=>"e$i" for i in eachindex(trace))
    alias && (groups["e9"]="e6")
    progress=NamedTuple[]
    for (n,(code,frames)) in pairs(trace)
        a=action(code)
        e=event(n,a)
        before=obs([d.frame],a)
        reader=G.freeze(d,k.dependencies,before,d.before,a)
        paid=G.settle!(k.dependencies,before,obs(frames,a),e,reader)
        r=step!(b,k,n,d.frame,frames,a,groups;reader,paid)
        @test F.verify(b)
        push!(progress,r)
        if n==6 && suppress
            T.invalidate_dependents!(k.dependencies,[first(paid.feedback.received).id])
        end
        if n==6
            roundtrip=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(b))))
            @test roundtrip==b && F.verify(roundtrip)
            b=roundtrip
        end
        G.advance!(d,T.AdjacentEffects.action_frame_diff(e["event_id"],d.before,T.action_key(a),d.frame,frames))
    end
    progress
end

@testset "实际反例与撤证后，原始读者、新证明和独立复用逐项归因" begin
    trace=[(cmd,[UInt8[x y]]) for (cmd,x,y) in
        [(1,2,1),(2,1,1),(1,1,0),(1,2,1),(2,1,0),(3,1,0),(1,2,1),(2,1,0),(3,1,0)]]
    function chain(;options...)
        rows=replay_reads(UInt8[1 0],trace;options...)
        guard=first(x.item for x in rows[6].changes if x.action=="opened" && x.item.family=="guard")
        @test guard.opened==guard.isolated==6
        rows,guard.id
    end
    rows,id=chain()
    new=only(x for x in rows[7].changes if x.action=="reproved" && x.id==id)
    @test new.action=="reproved" && new.at==7
    paid=only(x for x in rows[9].changes if x.action=="opportunity" && x.id==id)
    @test paid.paired=="frozen_contrast" && paid.readers==[new.program]
    @test paid.closed && paid.first==paid.used==9 && paid.reproved==7 && paid.loss=="e6"
    @test paid.counts.improved==1 && paid.counts.regressed==0
    @test rows[9].window.start==6 && rows[9].window.paid.improved>=1
    alias,_=chain(alias=true)
    old=only(x for x in alias[9].changes if x.action=="opportunity" && x.id==id)
    @test old.root=="same_root" && !old.closed && !old.first_independent
    @test alias[9].window.paid.improved==0
    lost,_=chain(suppress=true)
    @test any(x->x.action=="withdrawn" && x.id==id,lost[7].changes)
    @test all(x->x.action!="opportunity" || x.id!=id,lost[9].changes)
end

@testset "原缺帧触发可读性，原颜色没有因此得到支持" begin
    a=UInt8[1 1 0]
    b=UInt8[1 1 1]
    rows=replay_reads(a,[(1,[a,UInt8[5 5 0],b]),(1,[b]),(1,[b,b,b])])
    missing=only(x.item for x in rows[2].changes if x.action=="opened" && x.item.family=="availability")
    @test missing.phase==2 && missing.sites==[1,2]
    verdict=only(x for x in rows[3].changes if x.action=="opportunity" && x.id==missing.id)
    @test verdict.closed && verdict.paired=="unpaired"
    @test verdict.counts.members==verdict.counts.wrong==1
    @test verdict.counts.regressed==0
end

@testset "实收之后的条件修订与角色复用按下一次独立调用核销" begin
    k=T.OnlineKnowledge()
    b=F.book()
    frame=zeros(UInt8,4,8)
    groups=Dict("e$i"=>"e$i" for i in 1:21)
    actions=[1,2,1,1,1,1,2,1,1,1,1,1,1,1,1,2,1,2,7]
    edits=Dict(2=>[(1,1,1)],3=>[(1,1,0)],7=>[(1,4,1)],8=>[(1,4,0)],
        12=>[(4,8,1)],13=>[(3,8,1)],14=>[(4,8,0),(3,8,0)],16=>[(3,8,1)],
        17=>[(3,8,0)],18=>[(3,8,1)])
    due=String[]
    for (n,code) in pairs(actions)
        a=action(code)
        command=T.action_key(a)
        next=copy(frame)
        for (y,x,v) in get(edits,n,())
            next[y,x]=v
        end
        order=T.freeze_generated_methods(k,frame,"e$(n-1)",command,n;version=8)
        check=T.settle_generated_methods!(k,order,frame,next,"e$n",groups["e$n"];
            boundary=code==7 ? :isolated : :continuous)
        step=step!(b,k,n,frame,[next],a,groups;pair=(order,check))
        @test F.verify(b)
        if n==16
            due=[x.item.id for x in step.changes if x.action=="opened" &&
                x.item.family=="method" && x.item.generation>0]
            @test !isempty(due)
            @test all(id->b[id].isolated==16,due)
        elseif n==17
            @test all(id->isnothing(b[id].first),due)
        elseif n==18
            @test any(x->x.action=="opportunity" && x.id in due && x.first==18 &&
                x.first_independent && x.paired=="prior_claim",step.changes)
        elseif n==19
            @test step.boundary=="isolated" && step.pending.total==0
        end
        frame=next
    end
end

function contract!(b,k,groups,n,claims;which=action(6,1,0),actual=UInt8[1 1],relabel=false)
    rows=NamedTuple[]
    uses=NamedTuple[]
    failures=NamedTuple[]
    for (id,sites,v) in claims
        push!(rows,(;id,sites,status="known",value=v,prior=1,causes=String[]))
        for i in sites
            y=Int(actual[i])
            members=[(i-1,0)]
            status=v==y ? "supported" : "refuted"
            push!(uses,(;phase=0,id,expected=v,actual=y+Int(relabel),status,members))
            v==y || push!(failures,(;scope="endpoint",id))
        end
    end
    reader=(;rows,phases=(),version=1,before="e$(n-1)",command=T.action_key(which),seal="seal-$n")
    paid=(;event="e$n",source=reader.seal,status="settled",uses,failures,feedback=(received=(),processed=(),reused=()))
    step!(b,k,n,UInt8[1 1],[actual],which,groups;reader,paid)
end

@testset "完整点击、同根、未判、拆组与旧正确损失" begin
    k=T.OnlineKnowledge()
    b=F.book()
    groups=Dict("e$i"=>"e$i" for i in 1:9 if i!=4)
    groups["e3"]="e1"
    initial=contract!(b,k,groups,1,[("old",[1,2],2)])
    id=only(initial.changes).item.id
    @test initial.pending.not_due==1
    @test initial.window.first.groups==0
    other=contract!(b,k,groups,2,[];which=action(6,0,1))
    @test other.pending.no_opportunity==1
    @test other.window.first.groups==0
    @test only(contract!(b,k,groups,3,[]).changes).root=="same_root"
    @test only(contract!(b,k,groups,4,[]).changes).root=="unknown_root"
    r=contract!(b,k,groups,5,[("new-a",[1],1)])
    @test only(r.changes).status=="partial"
    @test r.window.complete && r.window.first.member_accuracy==1
    @test r.window.first.member_coverage==r.window.first.member_fulfilment==0.5
    @test r.window.first.group_coverage==0 && isnothing(r.window.first.group_accuracy)
    @test r.pending.unsettled==1
    missed=deepcopy(b)
    delete!(missed,id)
    @test_throws ErrorException F.verify(missed)
    narrowed=deepcopy(b)
    pop!(narrowed[id].sites)
    @test_throws ErrorException F.verify(narrowed)
    snapshot=deepcopy(b)
    @test_throws ErrorException contract!(b,k,groups,6,[("new-a",[1],1)];relabel=true)
    @test b==snapshot
    r=contract!(b,k,groups,6,[("new-a",[1],1),("new-b",[2],1)];actual=UInt8[1 2])
    use=first(r.changes)
    @test use.id==id && use.readers==["new-a","new-b"]
    @test use.closed && use.changed && use.counts.improved==use.counts.regressed==1
    @test use.elapsed==(to_first=2,to_use=3,to_payment=0)
    @test r.window.start==6 && r.window.first.groups==0 && r.window.paid.members==2
    @test r.window.paid.member_accuracy==0.5 && r.window.paid.group_accuracy==0
    @test r.pending.not_due==1 && F.verify(b)
end

@testset "双位置生成器的反例不计当笔复用，换代和原读者签名均须绑定" begin
    k=T.OnlineKnowledge()
    b=F.book()
    groups=Dict("e1"=>"e1","e2"=>"e2","e3"=>"e3")
    function ticket(n;source=n==1 ? "parent" : "child",actual=1,answer=n==1 ? 2 : 1)
        call=(;call="call$n",purpose=:terminal,head=1,member=1,source,generation=n,scope=(9,),answer)
        plan=(;version=8,before="e$(n-1)",sequence=n,command=(2,-1,-1),seal="m$n",
            calls=(),fibre=(;calls=[call]))
        use=(;call.call,call.source,call.generation,call.member,call.answer,actual,
            status=actual==answer ? :supported : :refuted)
        revisions=n==1 ? [(;id="child",parent=source,call.scope)] : []
        paid=(;event="e$n",group=groups["e$n"],plan.seal,uses=(),fibre=(;uses=[use],revisions))
        plan,paid
    end
    f=UInt8[1 0]
    a=action(2)
    failed=step!(b,k,1,f,[f],a,groups;pair=ticket(1))
    note=only(failed.changes).item
    @test note.reader=="parent" && note.proof=="child" && note.reproved==1
    @test failed.pending.not_due==1 && failed.window.paid.groups==0
    plan,paid=ticket(2)
    detached=merge(paid,(;fibre=(;uses=(),revisions=())))
    @test_throws ErrorException step!(b,k,2,f,[f],a,groups;pair=(plan,detached))
    @test_throws ErrorException step!(b,k,2,f,[f],a,merge(groups,Dict("e1"=>"x"));pair=(plan,paid))
    stripped=deepcopy(b)
    delete!(stripped,note.id)
    @test_throws ErrorException step!(stripped,k,2,f,[f],a,groups;pair=(plan,paid))
    @test F.verify(b)
    later=step!(b,k,2,f,[f],a,groups;pair=(plan,paid))
    changed=only(later.changes)
    @test changed.closed && changed.changed && changed.generation==1 && changed.versions==[2]
    @test changed.paired=="prior_claim" && changed.counts.improved==1 && later.pending.total==0
end
end
