module GeneratedRouteAuditTests
using Test,TddESCat
const T=TddESCat
const G=T.GeneratedRoutes
const frame=UInt8[1 1 3;4 4 5]
const active=(1,-1,-1)
const other=(2,-1,-1)
const click=(6,2,1)
const pair=[(0,0),(1,0)]
const refs=["origin","u","v","w","before"]
const obs=T.PublicObservation("opaque","session",[frame],"NOT_FINISHED",0,1,G.action(other),[1,2,6,7],false)
const initial=(;event=Dict("event_id"=>"before"),observation=obs)
const index=(;invalid=Set{String}())
function observed(selected;after=UInt8[2 7 3;4 4 5],frames=[after],event="paid",before="before",levels=0,menu=[1,2,6])
    action=G.action(selected)
    receipt=Dict("event_id"=>event,"before_ref"=>before,"completion"=>"confirmed","action"=>action)
    actual=T.PublicObservation("opaque","session",frames,"NOT_FINISHED",levels,1,action,menu,false)
    (;event=receipt,observation=actual)
end
function effect(id,a,b,source;members=pair,guards=G.Clause[],phase=0,rival=nothing)
    evidence=NamedTuple[(;value=b,sources=[source])]
    isnothing(rival) || push!(evidence,(;value=rival,sources=["w"]))
    (;id,prior=a,value=b,members,guards,phase,evidence,rivals=[r.value for r in evidence if r.value!=b],
     sources=sort!([s for r in evidence for s in r.sources]))
end
row(c,e...;before="before",reads=refs)=(;command=c,before,reads,effects=NamedTuple[e...])
function schedule(book=G.Memory();experiment=true,preparation=false,additional=true,base=other,charged=nothing,
                  rival=7,primary=active)
    prediction=effect("p",1,2,"u";rival=experiment ? rival : nothing)
    early=effect("phase",3,4,"v";phase=2,members=[(2,0)])
    consumer=effect("caller",2,1,"v";guards=[(0,0,2),(1,0,2),(2,0,3)])
    inputs=NamedTuple[additional ? row(primary,prediction,early) : row(primary,prediction),row(other)]
    needs=preparation ? [row(other,consumer)] : ()
    route=G.prepare(book,obs,"before",[primary,other],inputs,needs,3)
    arbitrate(b,service=T.ServiceRound())=T.task_arbitration((;action=G.action(b),reason="coverage"),
        nothing,nothing,nothing,nothing;program=false,conditional=false,continuing_contact=false,object_probes=false,
        generated_offers=route.offers,compatible_service_votes=true,source_routes=true,service,
        confirmation=isnothing(charged) ? nothing : (;origin="u",action=G.action(charged)))
    ar=arbitrate(base)
    if !isnothing(charged)
        service=T.ServiceRound()
        push!(service.remaining,only(p.question for p in ar.candidates if p.source==:repeat_confirmation))
        service.number=2
        ar=arbitrate(base,service)
    end
    order=G.freeze(route,ar)
    contracts=T.freeze_question_contracts(ar,(;action=ar.choice.action),"before",(),nothing)
    record=Dict{String,Any}("action"=>ar.choice.action,"generated_route"=>order)
    lookup=extra->[r for r in inputs if r.command in extra]
    (;book,route,ar,order,contracts,record,lookup,needs)
end
function issue(x;order=x.order,reads=refs,contracts=x.contracts,lookup=x.lookup,needs=x.needs)
    G.route_contract(x.route,order,x.ar,contracts,obs,3;reads,lookup,book=x.book,needs)
end
function permission(x,claim;order=x.order,record=merge(x.record,Dict("generated_route"=>order)),
                    allowed=index,remaining=3,reads=refs,contracts=x.contracts)
    ar=(;x.ar.served,contracts,choice=x.ar.choice)
    G.check_route_permission(allowed,record,ar,obs,"before",x.record["action"],claim;required=true,reads,remaining)
end

function audit()
    @testset "内部合约对照完整来源、成员、动作与实际服务" begin
        x=schedule()
        @test x.order.served && x.order.changed && !x.order.companion
        reduced=filter(!=("v"),x.order.reads)
        shrunk=merge(x.order,(;reads=reduced,scope=G.semantic_hash(reduced)))
        # The legacy withdrawal test handles actual revocations. A consistent
        # fault in an obligation and its own digest needs a second root.
        @test isnothing(G.revision((;dependencies=index),initial,merge(x.record,Dict("generated_route"=>shrunk))))
        certificate=issue(x)
        @test certificate.voted && certificate.direct && certificate.kind=="experiment"
        @test certificate.members==3 && certificate.rows==2 && !certificate.authority
        @test permission(x,certificate)
        @test_throws ErrorException issue(x;order=shrunk,reads=reduced)
        @test_throws ErrorException issue(x;reads=reduced)
        @test_throws ErrorException issue(x;contracts=())
        @test_throws ErrorException permission(x,certificate;order=shrunk)
        @test_throws ErrorException permission(x,certificate;reads=reduced)
        @test_throws ErrorException permission(x,certificate;allowed=(;invalid=Set(["v"])))
        @test_throws ErrorException permission(x,certificate;remaining=2)
        @test_throws ErrorException permission(x,certificate;contracts=())
        @test_throws ErrorException permission(x,certificate;record=Dict("action"=>x.ar.choice.action))
        @test_throws ErrorException permission(x,nothing)
        @test_throws ErrorException permission(x,merge(certificate,(;members=2)))
        @test_throws ErrorException permission(x,certificate;order=merge(x.order,(;served=false)))
        @test_throws ErrorException permission(x,certificate;order=merge(x.order,(;predictions=NamedTuple[])))
        without_phase=map(x.order.predictions) do r
            r.command==active ? merge(r,(;effects=r.effects[1:1])) : r
        end
        @test_throws ErrorException issue(x;order=merge(x.order,(;predictions=without_phase)))
        @test_throws ErrorException permission(x,certificate;order=merge(x.order,(;predictions=without_phase)))
        @test_throws ErrorException issue(x;lookup=cs->[row(c) for c in cs])
        trial=x.order.offer.trial
        for broken in ((;answers=[2,9]),(;weights=[2,2]),(;risk=merge(trial.risk,(;gain=10.0))),
                       (;used=1),(;realised=3.0),(;events=["other"]),(;events=["u"]))
            # Candidate and its own frozen copy have the same error.
            p=merge(x.order.offer,(;trial=merge(trial,broken)))
            route=merge(x.route,(;offer=p))
            order=G.freeze(route,x.ar)
            @test_throws ErrorException issue(merge(x,(;route,order)))
        end
        @test_throws ErrorException issue(x;order=merge(x.order,(;version=5)))
        # A full withdrawal has no pending grant, even if it carries
        # a valid before image. Suppressing intact predictions is illegal.
        r=G.prepare(x.book,obs,"before",[active,other],x.lookup([active,other]),(),3;invalid=Set(["v"]))
        clean=schedule(experiment=false)
        frozen=G.freeze(r,clean.ar)
        y=merge(clean,(;route=r,order=frozen))
        certificate=issue(y)
        @test !certificate.served && isempty(frozen.reads)
        @test permission(y,certificate;allowed=(;invalid=Set(["v"])))
        @test_throws ErrorException permission(y,certificate)
    end
    @testset "逐成员错答与缺相位分账，整笔失败不能付作正确" begin
        x=schedule()
        receipt=observed(active)
        c=issue(x)
        verdict=G.settle!(x.book,x.order,initial,receipt)
        pay(;order=x.order,issued=c,result=verdict,actual=receipt,book=x.book)=
            G.route_receipt(order,issued,result,initial,actual;book)
        r=pay()
        @test r.forecast.correct==1 && r.forecast.wrong==1 && r.forecast.unknown==1
        @test r.status=="refuted" && r.feedback.started && r.feedback.pending==1
        @test !r.authority && r.direct
        @test_throws ErrorException pay(result=merge(verdict,(;checks=verdict.checks[1:1])))
        @test_throws ErrorException pay(result=merge(verdict,(;checks=reverse(verdict.checks))))
        @test_throws ErrorException pay(result=merge(verdict,(;pending=0)))
        @test_throws ErrorException pay(book=G.Memory())
        @test_throws ErrorException pay(result=merge(verdict,(;before="elsewhere")))
        @test_throws ErrorException pay(result=merge(verdict,(;closed=["unknown"])))
        @test_throws ErrorException pay(actual=observed(active;after=UInt8[2 2 3;4 4 5]))
        @test_throws ErrorException pay(actual=observed(active;before="stale"))
        @test_throws ErrorException pay(actual=observed(other))
    end
    @testset "边界与未启用机会均不能制造付款" begin
        x=schedule()
        c=issue(x)
        receipt=observed(active;levels=1)
        verdict=G.settle!(x.book,x.order,initial,receipt)
        r=G.route_receipt(x.order,c,verdict,initial,receipt;book=x.book)
        @test r.status=="unknown" && r.forecast.unknown==3 && !r.feedback.started
        no=G.action((7,-1,-1))
        absent=(;contracts=(),served=String[])
        @test G.check_route_permission(index,Dict("action"=>no),absent,obs,"before",no,nothing;required=false)
        @test_throws ErrorException G.check_route_permission(index,x.record,absent,obs,"before",no,c;required=false)
        x=schedule(experiment=false)
        c=issue(x)
        @test !c.voted && !c.direct && !c.served && c.kind=="none"
        @test permission(x,c)
        receipt=observed(other)
        verdict=G.settle!(x.book,x.order,initial,receipt)
        r=G.route_receipt(x.order,c,verdict,initial,receipt;book=x.book)
        @test r.status=="unserved" && !r.feedback.started
    end
    @testset "原命令同意读取，不得认领仲裁获胜" begin
        for cmd in (active,click)
            x=schedule(primary=cmd,charged=cmd,additional=false)
            c=issue(x)
            @test c.served && c.companion && !c.voted && !c.direct && !c.changed
            @test permission(x,c)
            @test_throws ErrorException permission(x,c;order=merge(x.order,(;companion=false)))
            now=observed(cmd)
            result=G.settle!(x.book,x.order,initial,now)
            r=G.route_receipt(x.order,c,result,initial,now;book=x.book)
            @test !r.voted && !r.direct && r.feedback.started && r.status=="refuted"
            y=schedule(primary=cmd,charged=other,additional=false)
            d=issue(y)
            @test !d.served && !d.companion && !d.direct && !d.voted && d.kind=="experiment"
            @test permission(y,d)
            unserved=observed(other)
            receipt=G.settle!(y.book,y.order,initial,unserved)
            quiet=G.route_receipt(y.order,d,receipt,initial,unserved;book=y.book)
            @test quiet.status=="unserved" && !quiet.feedback.started
        end
    end
    @testset "联合逆像付款、暂时破坏、到期与不混用后继" begin
        x=schedule(preparation=true,experiment=false,additional=false)
        c=issue(x)
        @test c.voted && c.kind=="prepare" && c.direct && permission(x,c)
        @test_throws ErrorException issue(x;needs=())
        @test_throws ErrorException issue(x;needs=[row(other,x.order.offer.effect;before="stale")])
        landed=UInt8[2 2 3;4 4 5]
        touched=UInt8[2 2 9;4 4 5]
        for (frames,expected) in (([touched,landed],"refuted"),([landed],"supported"))
            m=G.Memory()
            step=observed(active;frames)
            result=G.settle!(m,x.order,initial,step)
            paid=G.route_receipt(x.order,c,result,initial,step;book=m)
            @test paid.status==expected && paid.violations==length(frames)-1
            @test paid.forecast.wrong==0
            @test_throws ErrorException G.route_receipt(x.order,c,merge(result,(;outside=99)),initial,step;book=m)
            if length(frames)==2
                @test_throws ErrorException G.route_receipt(x.order,c,merge(result,(;damage=[])),initial,step;book=m)
                @test isnothing(m.live)
                continue
            end
            domain=[refs;"paid"]
            e=effect("caller",2,1,"v";guards=[(2,0,3)])
            rows=[row(other,e;before="paid",reads=domain),row(active;before="paid",reads=domain)]
            route=G.prepare(m,step.observation,"paid",[active,other],rows,(),1)
            ar=T.task_arbitration((;action=G.action(active),reason="coverage"),nothing,nothing,nothing,nothing;
                program=false,conditional=false,continuing_contact=false,object_probes=false,
                generated_offers=route.offers,compatible_service_votes=true,source_routes=true)
            order=G.freeze(route,ar)
            contracts=T.freeze_question_contracts(ar,(;action=ar.choice.action),"paid",(),nothing)
            review=G.route_contract(route,order,ar,contracts,step.observation,1;reads=domain,
                lookup=cs->[r for r in rows if r.command in cs],book=m)
            @test review.kind=="continue" && review.voted
            @test_throws ErrorException G.route_contract(route,order,ar,contracts,step.observation,1;
                reads=domain,book=G.Memory())
            @test_throws ErrorException G.route_contract(route,merge(order,(;before="stale")),ar,contracts,
                step.observation,1;reads=domain,book=m)
            returned=observed(other;after=frame,before="paid",event="returned")
            seen=G.settle!(m,order,step,returned)
            checked=G.route_receipt(order,review,seen,step,returned;book=m)
            @test checked.status=="supported" && checked.forecast.correct==2 && !checked.feedback.started
        end
    end
    @testset "未来复用只按实际闭合的原命题一次入账" begin
        b=G.Memory()
        e=effect("p",1,2,"u")
        key=G.decision(active,e)
        b.pending[key]=(;event="u",command=active,value=7)
        b.pending["other"]=(;event="w",command=other,value=4)
        b.pending["click"]=(;event="v",command=click,value=9)
        for menu in ([1,2,6],[1,6],[2])
            x=schedule(deepcopy(b);experiment=false,additional=false,base=active)
            c=issue(x)
            @test length(c.feedback.due)==1
            receipt=observed(active;after=UInt8[2 2 3;4 4 5],menu)
            seen=G.settle!(x.book,x.order,initial,receipt)
            check(;result=seen,book=x.book)=G.route_receipt(x.order,c,result,initial,receipt;book)
            verified=check()
            @test verified.feedback.reused==1 && verified.feedback.avoided==2
            @test verified.feedback.pending==sum(Int(i in menu) for i in (2,6))
            @test verified.feedback.closed==3-verified.feedback.pending
            @test_throws ErrorException check(result=merge(seen,(;reused=[])))
            @test_throws ErrorException check(result=merge(seen,(;closed=String[])))
            altered=deepcopy(x.book)
            preserved=first(keys(altered.pending))
            altered.pending[preserved]=merge(altered.pending[preserved],(;value=11))
            @test_throws ErrorException check(book=altered)
        end
    end
end
audit()
T.NativeActionCategory.with_backend(T.NativeActionCategory.contract()) do
    audit()
end
end
