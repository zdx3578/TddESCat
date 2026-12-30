module StepObligations
using Test,TddESCat
const T=TddESCat
const G=T.GeneratedReads
const R=T.StepReview
obs(frames,code=1;level=0)=T.PublicObservation("anonymous","episode",frames,"NOT_FINISHED",
    level,1,Dict("id"=>code),[1,2,3,4,5,6,7],false)
event(n,code)=Dict{String,Any}("event_id"=>"e$n","before_ref"=>"e$(n-1)",
    "sequence"=>n,"action"=>Dict("id"=>code),"response_blob"=>"blob$n","completion"=>"confirmed")
function cycle!()
    d=G.History()
    index=T.DependencyIndex()
    front=[UInt8[1 1 1; 0 0 0]]
    back=[UInt8[2 2 3; 0 0 0],UInt8[2 2 1; 0 0 0]]
    before=obs(front)
    G.begin!(d,"e0",last(front))
    for (k,frames) in enumerate((back,front))
        e=event(k,k)
        reply=obs(frames,k)
        issued=G.freeze(d,index,before,e["before_ref"],e["action"])
        G.settle!(index,before,reply,e,issued)
        G.advance!(d,T.AdjacentEffects.action_frame_diff(e["event_id"],e["before_ref"],
            T.action_key(e["action"]),last(before.frames),frames))
        before=reply
    end
    e=event(3,1)
    plan=G.freeze(d,index,before,"e2",e["action"])
    (;d,index,before,after=obs(back),e,plan)
end
function reseal(plan;edits...)
    body=merge(Base.structdiff(plan,(;plan.seal)),(;edits...))
    (;body...,seal=T.semantic_hash(body))
end

@testset "完整移去读者、维持总量与重新签名不能消除原始义务" begin
    (;d,index,before,plan,e)=cycle!()
    @test !isempty(plan.rows)
    hidden=reseal(plan;rows=NamedTuple[],untouched=length(last(before.frames)))
    @test G.permissions(index,before,"e2",e["action"],hidden) # local seal alone
    @test_throws ErrorException R.verify_reader(d,index,before,"e2",e["action"],hidden)
    original=R.verify_reader(d,index,before,"e2",e["action"],plan)
    @test original.rows==length(plan.rows) && original.positions==6
    changed=deepcopy(plan.rows)
    push!(changed[1].sites,first(changed[1].sites))
    @test_throws ErrorException R.inventory(reseal(plan;rows=changed),last(before.frames))
    @test_throws ErrorException R.verify_reader(d,index,before,"e2",e["action"],reseal(plan;phases=NamedTuple[]))
end

@testset "菜单和隔离状态独立决定整项义务，未来版本不能借权" begin
    (;d,index,before,e,plan)=cycle!()
    scope=R.domain(before,"e2",e["action"],3,false)
    methods=(;version=8,before="e2",sequence=3,command=scope.command)
    record=Dict{String,Any}("step_review_version"=>1,"generated_read_version"=>G.VERSION,
        "before_ref"=>"e2","action"=>e["action"],"scoped_use_version"=>6,
        "generated_reads"=>plan,"generated_route"=>(;version=5),
        "generated_methods"=>methods,"capability"=>(;before="e2",at=3,command=scope.command,plan.reads))
    @test R.require_plan(record,scope)
    for k in ("generated_methods","generated_reads","generated_read_version","generated_route","capability","step_review_version")
        @test_throws ErrorException R.require_plan(delete!(copy(record),k),scope)
    end
    broken=delete!(delete!(copy(record),"generated_reads"),"generated_read_version")
    @test_throws ErrorException R.require_plan(broken,scope)
    @test_throws ErrorException R.require_plan(merge(record,Dict("step_review_version"=>true)),scope)
    @test_throws ErrorException R.require_plan(merge(record,Dict("generated_methods"=>merge(methods,(;sequence=4)))),scope)
    @test_throws ErrorException R.require_plan(merge(record,Dict("isolated_probe"=>true)),scope)
    @test_throws ErrorException R.domain(before,"e2",Dict("id"=>true),3,false)
    isolated=Dict{String,Any}("step_review_version"=>1,"before_ref"=>"e2","action"=>e["action"],"isolated_probe"=>true)
    @test R.require_plan(isolated,R.domain(before,"e2",e["action"],3,true))
    seven=R.domain(before,"e2",Dict("id"=>7),3,false)
    @test seven.methods && !seven.read && !seven.route
    @test_throws ErrorException R.domain(before,"e2",Dict("id"=>0),3,false)
end

@testset "逐成员、整组和多重凭据分开计数，边界不授正证" begin
    (;index,before,after,e,plan)=cycle!()
    receipt=G.settle!(index,before,after,e,plan)
    summary=R.read_verdict(plan,receipt,before,after,e)
    @test summary.endpoint.total==6 && summary.endpoint.unanswered>0
    @test summary.phase.total>0 && summary.phase.accuracy==1
    @test summary.endpoint.correct+summary.endpoint.wrong==summary.endpoint.answered
    @test summary.payments>=summary.endpoint.answered+summary.phase.answered>0
    @test summary.endpoint.coverage*summary.endpoint.accuracy≈summary.endpoint.fulfillment
    for uses in (receipt.uses[2:end],[receipt.uses;receipt.uses[1]],
                 [merge(first(receipt.uses),(;status="unverified"));receipt.uses[2:end]])
        @test_throws ErrorException R.read_verdict(plan,merge(receipt,(;uses,)),before,after,e)
    end
    alt=obs([UInt8[2 5 1; 0 0 0]])
    change=G.settle!(cycle!().index,before,alt,e,plan)
    altered=R.read_verdict(plan,change,before,alt,e)
    @test altered.endpoint.wrong>0 && altered.groups.wrong==1
    @test !isempty(change.failures)
    @test_throws ErrorException R.read_verdict(plan,merge(change,(;failures=NamedTuple[])),before,alt,e)
    terminal=obs(after.frames;level=1)
    closed=G.settle!(cycle!().index,before,terminal,e,plan)
    report=R.read_verdict(plan,closed,before,terminal,e)
    @test report.endpoint.unobserved==6 && isnothing(report.endpoint.accuracy)
    @test_throws ErrorException R.read_verdict(plan,receipt,before,terminal,e)
end

@testset "零分母、未见和缺答均不充作正确率" begin
    @test R.rates(0,0,0).coverage===nothing
    @test R.rates(4,0,0;unanswered=4).accuracy===nothing
    @test R.rates(4,0,0;unanswered=4).fulfillment==0
    @test R.rates(7,2,1;unobserved=3,unanswered=1).coverage==0.75
    for v in ((true,1,0),(1,1,1),(1,-1,2),(2,0,0))
        @test_throws ErrorException R.rates(v...)
    end
end

@testset "独立实收反证有限比较，未学会、边界和精确值各自核对" begin
    T.NativeActionCategory.with_backend(T.NativeActionCategory.contract()) do
        k=T.OnlineKnowledge()
        prior=obs([zeros(UInt8,2,3)])
        next=obs([UInt8[0 1 0; 1 2 0]])
        pair=(plain=[0,0,0,0,0,0],last=[0,0,1,1,1,2])
        for i in 1:3
            e=event(i,1)
            p=T.freeze_portfolio(k,last(prior.frames),e["before_ref"],e["action"],i,pair,["e$j" for j in 0:i-1])
            after=i==3 ? obs(next.frames;level=1) : next
            r=T.settle_portfolio!(k,prior,after,e,p)
            a=R.finite_verdict(p,r,prior,after,e)
            @test a.status==("learning","settled","boundary")[i]
            if i==2
                @test a.first.correct==3 && a.second.correct==2 && a.missed_joint==2
                @test_throws ErrorException R.finite_verdict(p,merge(r,(;uses=reverse(r.uses))),prior,after,e)
                @test_throws ErrorException R.finite_verdict(p,merge(r,(;delta=0)),prior,after,e)
                false_paid=deepcopy(r)
                false_paid.values.totals[1]+=1
                false_paid.uses[1].answer.counts[1]+=1
                @test_throws ErrorException R.finite_verdict(p,false_paid,prior,after,e)
            end
            prior=next
        end
    end
end

@testset "组内错一项即反驳，缺答与先前已查不增加独立分母" begin
    calls=[(;id="a",members=[1,2,3]),(;id="b",members=[1,2]),(;id="c",members=[4])]
    use(id,members,actual,status)=(;id,members,expected=2,actual,status)
    uses=[use("a",[1],2,:supported),use("a",[2],1,:refuted),use("a",[3],nothing,:unknown),
          use("b",[1],2,:supported),use("b",[2],nothing,:unknown),use("c",[4],2,:supported)]
    sample=R.method_counts(calls,uses;unanswered=1)
    @test sample.groups==R.rates(3,1,1;unobserved=1)
    @test sample.members==R.rates(7,3,1;unobserved=2,unanswered=1)
    @test_throws ErrorException R.method_counts(calls,uses[1:end-1])
    @test_throws ErrorException R.method_counts(calls,[uses;uses[end]])
    @test_throws ErrorException R.method_counts(calls,[uses[1:end-1];use("c",[4],1,:supported)])
    family=[(;member=i,call="c$i",answer=i==4 ? nothing : 2) for i in 1:4]
    fibre=(;calls=family,eligible=7,unserved=1,skipped=1,probes=["test"])
    plan=(;version=8,seal="seal",calls,unknown=1,skipped=3,challenges=NamedTuple[],fibre)
    paid=[merge(call,(;actual=actual,status)) for (call,actual,status) in zip(family,(2,1,nothing,nothing),
        (:supported,:refuted,:unknown,:open))]
    result=(;plan.version,plan.seal,plan.unknown,event="reply",uses,challenges=NamedTuple[],fibre=(;uses=paid))
    summary=R.method_verdict(plan,result,"reply")
    @test summary.served==sample && summary.skipped==3 && summary.repeated==1
    @test summary.fibre==R.rates(5,1,1;unobserved=1,unanswered=2)
    @test_throws ErrorException R.method_verdict(plan,result,"old")
    @test_throws ErrorException R.method_verdict(plan,merge(result,(;fibre=(;uses=reverse(paid)))), "reply")
end
end
