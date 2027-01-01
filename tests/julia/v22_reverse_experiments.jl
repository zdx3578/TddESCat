module TestReverseExperiments
using Test,TddESCat
include("../bench/v22_reverse_round.jl")
const T=TddESCat
const M=ReverseRound
const R=M.R
const G=M.D
const N=T.NativeActionCategory
const A=T.AdjacentEffects
const menu=[(1,-1,-1),(2,-1,-1)]

function example(flags)
    history=G.History()
    G.begin!(history,"anchor",zeros(UInt8,1,3))
    service=T.ServiceRound()
    s=R.Session(flags)
    results=NamedTuple[]
    for (i,v) in enumerate((1,1,0,1,0,0,0,1))
        row=M.offer(s,history,menu,menu[mod1(i,2)];service,remaining=9-i)
        h=row.issued.plan.header
        @test h.inputs==G.source_ids(history)
        @test row.issued.order.without==menu[mod1(i,2)]
        @test_throws ArgumentError M.offer(s,history,menu,first(menu))
        event="receipt/"*string(i)
        cmd=row.selected
        img=UInt8[v (i%4) (i%3)]
        if i==2
            wrong=cmd==first(menu) ? last(menu) : first(menu)
            @test_throws ArgumentError M.receive(s,history,row,event,wrong,[img])
            @test_throws ArgumentError R.authorize(s,row.issued,history.before,cmd,row.arb;
                invalid=Set(["anchor"]))
            modified=deepcopy(row.issued)
            reverse!(modified.plan.header.menu)
            @test_throws ArgumentError R.authorize(s,modified,history.before,cmd,row.arb)
            @test_throws ArgumentError R.authorize(s,row.issued,history.before,cmd,
                merge(row.arb,(;contracts=NamedTuple[])))
        end
        old=copy(history.frame)
        delta=A.action_frame_diff(event,history.before,cmd,old,[img])
        result=M.receive(s,history,row,event,cmd,[img])
        @test_throws ArgumentError R.pay!(s,row.issued,delta,row.arb)
        @test event in service.receipts
        @test result.selected==cmd
        if i>1
            @test result.readings==1 && result.unissued>=1
            @test result.measured==(G.token(G.ink(old,h.target.site),G.ink(img,h.target.site))==h.target.token)
            @test result.score.status==(flags.numerical ? :updated : :disabled)
            @test all(r->r.goal=="disabled",h.predictions)==!flags.goal
            @test !isempty(h.certificate)
            @test all(r->r.scope in s.ledger.revoked,filter(r->r.outcome==:refuted,result.facts))
            flags.structural || @test isempty(result.traces) && isempty(result.retry)
        end
        push!(results,(;result,h))
    end
    (;history,s,results)
end

function check()
    @testset "三路独立开关共用原仲裁与结算，关闭各路仍观测效果" begin
        @test_throws ArgumentError R.Switches(true,true,1,12,4)
        for bits in 0:7
            flags=R.Switches(isodd(bits),isodd(bits>>1),isodd(bits>>2),256,12)
            (;history,s,results)=example(flags)
            @test !isempty(s.model.history)==flags.numerical
            @test any(x->x.result.served,results)
            if bits==7
                @test results[2].result.changed
                @test any(x->x.result.served && !x.result.changed,results)
                @test any(x->!x.result.served && x.result.readings>0,results)
                @test any(x->!isempty(x.result.traces),results)
                @test any(x->any(q->q.independent,x.result.retry),results)
                @test any(x->hasproperty(x.h,:predictions) && any(r->r.version>0,x.h.predictions),results)
                @test any(x->hasproperty(x.h,:predictions) && any(r->r.goal!="unknown",x.h.predictions),results)
                @test !isempty(s.repairs)
                event=first(history.samples).event
                withdrawn=R.withdraw!(s,[event])
                @test !isempty(withdrawn.retired) && !isempty(withdrawn.removed)
                @test isempty(s.model.history)
                preview=R.prepare!(s,history,menu,"test",1;invalid=Set([event]))
                @test preview.header.status=="withdrawn" && isnothing(R.ballot(preview))
            end
        end
    end
    @testset "完整点击坐标、不可比边界和独立回执" begin
        d=G.History()
        G.begin!(d,"p",zeros(UInt8,2,2))
        s=R.Session(R.Switches(true,true,true,256,12))
        for i in 1:3
            cmd=(6,i%2,0)
            row=M.offer(s,d,[cmd],cmd)
            @test row.selected==cmd
            q="event-"*string(i)
            img=fill(UInt8(i),2,2)
            @test_throws ArgumentError M.receive(s,d,row,q,(6,1-i%2,0),[img])
            r=M.receive(s,d,row,q,cmd,[img];boundary=i==3 ? :level_boundary : :continuous)
            if i==3
                @test !r.comparable && isnothing(r.measured)
                @test r.score.status==:incomparable
                @test all(x->x.outcome==:incomparable,r.facts)
                @test isempty(d.samples)
            end
        end
        u=(7,-1,-1)
        item=M.offer(s,d,[u],u)
        payment=M.receive(s,d,item,"isolated",u,[copy(d.frame)])
        @test !payment.comparable && isempty(payment.facts) && !payment.served
    end
end

N.with_backend(N.contract()) do
    check()
end
end
