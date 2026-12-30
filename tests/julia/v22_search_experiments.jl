module SearchExperimentTests
using TddESCat, Test
const T=TddESCat
const A=T.AdjacentEffects
const G=T.GeneratedRoutes
const X=T.ExperimentSearch
const D=T.GeneratedReads
const arm=(1,-1,-1)
const other=(2,-1,-1)
restore(x)=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(x))))

@testset "实验身份和遮蔽范围不可在续跑时替换" begin
    s=Dict{String,Any}("search_experiment_version"=>1,"step_review_version"=>1,
        "source_route_version"=>1,"search_experiment_mode"=>"full")
    @test X.session(s,false)
    @test !X.session(Dict(),false)
    @test_throws ErrorException X.session(s,true)
    @test_throws ErrorException X.session(s,false;expected=:shadow)
    @test_throws ErrorException X.session(Dict("search_experiment_mode"=>"full"),false)
    @test_throws ErrorException X.session(merge(s,Dict("search_experiment_version"=>true)),false)
    @test_throws ErrorException X.session(merge(s,Dict("unified_search_mode"=>"no_failure")),false)
    @test !X.session(Dict("search_experiment_version"=>0,"search_experiment_mode"=>"disabled"),true)
end

function advance!(d,frame,c)
    name="e"*string(length(d.samples)+1)
    D.advance!(d,A.action_frame_diff(name,d.before,c,d.frame,[frame]))
end
function publicview(frame,c=other;frames=[frame],level=0)
    T.PublicObservation("opaque","segment",frames,"NOT_FINISHED",level,1,G.action(c),[1,2,6,7],false)
end

@testset "分歧保留独立可执行的双方，不把中断计作分歧" begin
    slots=[A.ReadPort(:frame,:image),A.ReadPort(:a,:site),A.ReadPort(:b,:site)]
    data(frame,s)=Dict(:frame=>A.ReadDatum(frame,:before,s),
        :a=>A.ReadDatum((0,0),:before,s),:b=>A.ReadDatum((1,0),:before,s))
    fit=A.synthesize_read(slots,:colour,[A.ReadExample("e1",data(UInt8[1 1],"e0"),1)])
    now=data(UInt8[2 3],"e1")
    result=A.predict_read(fit,now;witnesses=true)
    @test result.reason===:split && result.complete && !result.known
    @test Set(r.value for r in result.variants)==Set([2,3])
    @test all(r->r.reads==["e1"] && r.support==["e1"] &&
        A.evaluate_read(r.graph,r.root,now).value==r.value,result.variants)
    limited=A.predict_read(fit,now;witnesses=true,budget=1)
    @test !limited.complete && isempty(limited.variants) && limited.reason===:incomplete
end

function setup()
    d=D.begin!(D.History(),"e0",UInt8[1 2 2 2])
    advance!(d,UInt8[2 3 4 3],arm)
    advance!(d,UInt8[1 3 4 3],other)
    book=G.Memory()
    G.align!(book,d.anchor)
    (;d,book,roots=Dict("e$i"=>"e$i" for i in 1:10),k=T.OnlineKnowledge())
end

function prepare(x;mode=:full,commands=[arm],remaining=8)
    (;d,book,roots,k)=x
    obs=publicview(d.frame,last(d.samples).command)
    forecasts=D.forecasts(d,obs,d.before,commands)
    route=G.prepare(book,obs,d.before,commands,forecasts,(),remaining;
        assess_value=true,review_sources=true,observations=d.samples)
    plan=X.prepare(k,d,book,obs,commands,forecasts,route,remaining,roots,"build";mode)
    (;obs,route,plan)
end

@testset "由已付后继生成竞争程序，保留整令、实收和学习边界" begin
    x=setup()
    trial(;kw...)=prepare(x;kw...).plan
    req=trial()
    @test req.choice.trigger=="opportunity" && req.choice.command==arm
    @test req.choice.sites==[1] && req.choice.sources==["e1"]
    @test req.choice.values==[3,4] && length(req.offers)==1
    @test req==trial() && isempty(x.book.stats)
    @test isempty(trial(mode=:shadow).offers)
    @test trial(mode=:shadow).choice.problem==req.choice.problem
    @test isempty(trial(mode=:no_opportunity).offers)
    @test !isempty(trial(mode=:no_failure).offers)
    @test isempty(trial(mode=:no_discovery).offers)
    @test isempty(trial(remaining=1).offers)
    @test isempty(trial(commands=[(7,-1,-1)]).offers)
    push!(x.k.dependencies.invalid,"e1")
    @test isempty(trial().offers)
    delete!(x.k.dependencies.invalid,"e1")
    advance!(x.d,UInt8[3 3 4 3],arm)
    advance!(x.d,UInt8[1 4 4 5],other)
    correction=trial()
    @test correction.choice.trigger=="failure" && correction.choice.conflict==["e1","e3"]
    @test isempty(trial(mode=:no_failure).offers)
    @test length(trial(mode=:no_opportunity).offers)==1
end

function scenario(x=setup();base=arm,commands=[arm],mode=:full,frames=[UInt8[4 3 4 3]],carry=false,level=0,companion=false)
    (;k,d,book,roots)=x
    (;obs,route,plan)=prepare(x;commands,mode)
    service=T.ServiceRound()
    if companion
        push!(service.remaining,T.service_question_key(:base,("coverage",base)))
        service.number=2
    elseif carry
        push!(service.remaining,only(plan.offers).search_probe.question)
        service.number=2
    end
    ar=T.task_arbitration((;action=G.action(base),reason="coverage"),nothing,nothing,nothing,nothing;
        program=false,conditional=false,continuing_contact=false,object_probes=false,
        generated_offers=route.offers,open_questions=plan.offers,compatible_service_votes=true,source_routes=true,service)
    contracts=T.freeze_question_contracts(ar,(;action=ar.choice.action),d.before,(),nothing)
    order=X.freeze(plan,ar,contracts)
    record=Dict{String,Any}("search_experiment"=>order,"generated_route"=>G.freeze(route,ar;
        lookup=extra->D.forecasts(d,obs,d.before,extra)))
    ticket=(;decision_record=record,dispatch_scope=(;remaining=8),
        decision=(;ranked=[(;action=G.action(c)) for c in commands]),arbitration=(;ar.served,ar.ranking_ready,contracts))
    entry=(;observation=obs,event=Dict("event_id"=>d.before))
    after=publicview(last(frames),order.selected;frames,level)
    event="e"*string(length(d.samples)+1)
    result=(;observation=after,event=Dict("before_ref"=>d.before,"event_id"=>event,
        "action"=>after.action,"completion"=>"confirmed"))
    (;k,d,book,roots,obs,ar,order,record,ticket,entry,result)
end

function settle!(x)
    (;k,book,order,entry,result,roots)=x
    G.settle!(book,x.record["generated_route"],entry,result)
    paid=X.measure(order,entry,result,roots)
    X.pay!(k,book,order,entry,result,roots,paid)
end

function waiting_prefix(;mode=:full,activate=true)
    x=setup()
    d=D.begin!(x.d,"e0",UInt8[1 2])
    advance!(d,UInt8[2 2],arm)
    advance!(d,UInt8[1 2],other)
    first=scenario(x;mode,frames=[UInt8[2 2]])
    @test first.order.status=="waiting" && first.order.counts.waiting==1
    @test !first.order.served && isnothing(first.order.choice) && isempty(x.book.stats)
    @test settle!(first).status=="not_issued"
    advance!(d,last(first.result.observation.frames),arm)
    after=activate ? UInt8[1 3] : UInt8[1 2]
    step=scenario(x;mode,commands=[other],base=other,frames=[after])
    settle!(step)
    advance!(d,after,other)
    (;x=merge(x,(;book=restore(x.book))),first=first.order)
end

function prerequisites()
    @testset "同一问题只在新输入实际可见且拟合原证据后恢复" begin
        (;x,first)=waiting_prefix()
        problem=T.semantic_hash(("e0",1,[1],1,0))
        @test first.unresolved==(;problem,conflict=String[],reason="missing_input",wake="new_visible_input")
        @test only(first.frontier.pending)==(;problem,button=1,site=1,members=1,prior=1,source="e1",support=1)
        @test isempty(first.frontier.resumed)
        @test isempty(prepare(x;remaining=1).plan.frontier.resumed)
        push!(x.k.dependencies.invalid,"e1")
        @test isempty(prepare(x).plan.frontier.resumed)
        delete!(x.k.dependencies.invalid,"e1")
        trial=scenario(x;frames=[UInt8[3 3]])
        q=trial.order.choice
        @test q.problem==problem && q.ports==[2] && q.values==[3] && q.sources==["e1","e3"]
        @test q.path=="new" && isnothing(q.previous) && q==prepare(x;mode=:no_retention).plan.choice
        @test isempty(prepare(x;mode=:no_retention).plan.frontier.resumed)
        r=only(trial.order.frontier.resumed)
        @test r.previous==(;before="e2",event="e3",slot=3,seal=first.seal)
        @test r.problem==problem && r.input==2 && r.appeared=="e4" && r.source=="e1" && r.support==2
        @test X.authorize(x.k,x.book,x.d,x.roots,trial.ticket,trial.obs,x.d.before,trial.ar.choice.action)
        forged=merge(trial.order,(;frontier=merge(trial.order.frontier,(;resumed=[merge(r,(;appeared="e3"))]))))
        @test_throws ErrorException X.checked(forged)
        body=Base.structdiff(forged,(;seal=nothing))
        trial.record["search_experiment"]=(;body...,seal=T.semantic_hash(body))
        @test_throws ErrorException X.authorize(x.k,x.book,x.d,x.roots,trial.ticket,trial.obs,x.d.before,trial.ar.choice.action)
        trial.record["search_experiment"]=trial.order
        stale=restore(x.book)
        stale.stats[X.WAIT*problem]=merge(r.previous,(;seal="another"))
        G.settle!(stale,trial.record["generated_route"],trial.entry,trial.result)
        held=deepcopy(stale.stats)
        paid=X.measure(trial.order,trial.entry,trial.result,x.roots)
        @test_throws ErrorException X.pay!(x.k,stale,trial.order,trial.entry,trial.result,x.roots,paid)
        @test stale.stats==held
        @test settle!(trial).status=="supported"
        @test !haskey(x.book.stats,X.WAIT*problem)
        again=waiting_prefix(activate=false).x
        stuck=prepare(again).plan
        @test stuck.status=="waiting" && isempty(stuck.frontier.resumed)
        @test only(stuck.frontier.pending).support==2
        replay=scenario(again;frames=[UInt8[2 2]])
        @test settle!(replay).status=="not_issued"
        @test again.book.stats[X.WAIT*problem].event=="e3"
        G.align!(again.book,"another")
        @test !haskey(again.book.stats,X.WAIT*problem)
        for mode in (:shadow,:no_retention,:no_discovery)
            bypass=waiting_prefix(;mode).x
            @test isempty(prepare(bypass;mode).plan.frontier.resumed)
            @test !haskey(bypass.book.stats,X.WAIT*problem)
        end
    end
    @testset "已存在冲突和可仲裁提案均保持原有优先级" begin
        x=setup()
        d=D.begin!(x.d,"e0",UInt8[1 2])
        for (a,b) in ((UInt8[3 4],arm),(UInt8[1 2],other),(UInt8[3 5],arm),(UInt8[1 2],other))
            advance!(d,a,b)
        end
        mixed=prepare(x).plan
        @test mixed.status=="waiting" && mixed.counts.waiting==2 && mixed.counts.failures==1
        @test only(mixed.frontier.pending).site==1 && mixed.unresolved.conflict==["e1","e3"]
        D.begin!(d,"e0",UInt8[1 2 2 2 0])
        advance!(d,UInt8[2 3 4 3 5],arm)
        advance!(d,UInt8[1 3 4 3 0],other)
        plan=prepare(x).plan
        @test plan.status=="proposal" && plan.choice.sites==[1] && length(plan.offers)==1
        @test only(plan.frontier.pending).site==5 && plan.counts.waiting==1
    end
end

function test_receipt()
    @testset "冻结后失效的实验依据不得交付学习结果" begin
        for answer in (3,4), expired in (:prior,:current)
            x=scenario(;frames=[UInt8[answer 3 4 3]])
            (;k,book,order,entry,result,roots)=x
            @test order.served
            G.settle!(book,x.record["generated_route"],entry,result)
            actual=X.measure(order,entry,result,roots)
            @test actual.status==(answer==3 ? "supported" : "refuted") && !isnothing(actual.retained)
            id=expired===:current ? actual.event : first(order.reads)
            push!(k.dependencies.invalid,id)
            paid=X.pay!(k,book,order,entry,result,roots,actual)
            @test paid.status=="withdrawn" && paid.served && paid.actual==actual.actual && paid.errors==actual.errors
            @test isnothing(paid.retained) && isnothing(paid.withdrawn) && isnothing(paid.net) && isnothing(paid.feedback)
            @test !haskey(book.stats,X.ROLE*order.choice.problem)
            @test X.pay!(k,book,order,entry,result,roots,actual)==paid
            @test X.pay!(k,book,order,entry,result,roots,paid)==paid
            @test X.pay!(k,restore(book),restore(order),entry,result,roots,actual)==paid
            delete!(k.dependencies.invalid,id)
            @test X.pay!(k,book,order,entry,result,roots,actual)==paid
            @test !haskey(book.stats,X.ROLE*order.choice.problem)
        end
    end
    @testset "仲裁后的补算不能改写提案时的候选" begin
        a,b,c=(6,1,0),(6,2,0),(6,3,0)
        prefix="e"
        ranking=(;before=prefix,competition=[(;action=q) for q in [a,b]])
        extra=(;work=(;before=prefix,competition=[(;action=c)]))
        raw=Dict{String,Any}("scalar_work"=>ranking,"scalar_supplement"=>extra,
            "search_experiment"=>(;before=prefix,selected=c))
        choice=(;action=G.action(c),source=:base,question="q",control=false)
        record=T.receipt_dispatch_inputs(raw,"content",prefix,nothing,choice).decision_record
        @test record["search_supplement"]==(;before=prefix,selected=c)
        @test !haskey(record,"scalar_work") && !haskey(record,"scalar_supplement")
        @test_throws ErrorException X.supplement_proof(merge(raw,Dict("search_experiment"=>(;before=prefix,selected=b))))
        late=X.competition_stamp([a,b],c)
        @test X.proposal_commands([a,c,b],c,prefix,late,record)==[a,b]
        @test X.proposal_commands([a,c,b],c,prefix,X.competition_stamp([c,a,b],c),record)==[c,a,b]
        @test_throws ErrorException X.proposal_commands([b,c,a],c,prefix,late,record)
        @test_throws ErrorException X.proposal_commands([a,c,b],c,prefix,merge(late,(;slot=1)),record)
        @test_throws ErrorException X.proposal_commands([a,c,b],c,"moved",late,record)
        @test_throws ErrorException X.proposal_commands([a,c,b],c,prefix,late,Dict())
        @test_throws ErrorException X.proposal_commands([a,c,c,b],c,prefix,late,record)
        @test X.proposal_commands([a,c,b],c,prefix,X.competition_stamp([a,c,b],c),Dict())==[a,c,b]
    end
    @testset "唯一仲裁、完整屏蔽和实际服务" begin
        x=scenario()
        (;k,d,book,roots,obs,ar,order,record,ticket,entry,result)=x
        @test order.selected==arm && order.served && order.without==arm && !order.changed
        @test X.authorize(k,book,d,roots,ticket,obs,d.before,ar.choice.action)
        @test_throws ErrorException X.authorize(k,book,d,roots,ticket,obs,d.before,G.action(other))
        @test_throws ErrorException X.checked(merge(order,(;authority=true)))
        @test_throws ErrorException X.checked(merge(order,(;choice=merge(order.choice,(;values=[4,3])))))
        @test_throws ErrorException X.measure(order,entry,merge(result,
            (;event=merge(result.event,Dict("action"=>G.action(other))))),roots)
        receipt=settle!(x)
        @test receipt.status=="refuted" && receipt.withdrawn==order.choice.binding
        @test receipt.errors==[1,0] && receipt.retained==3 && iszero(receipt.net)
        kept=deepcopy(book.stats)
        @test X.pay!(k,book,order,entry,result,roots,receipt)==receipt && kept==book.stats
        @test_throws ErrorException X.pay!(k,book,order,entry,result,roots,merge(receipt,(;net=3)))
        @test X.measure(order,entry,result,merge(roots,Dict("e3"=>"e2"))).status=="unknown"
        @test X.measure(order,entry,result,Dict("e1"=>"e1","e2"=>"e2")).status=="unknown"
        shadow=scenario(mode=:shadow)
        @test !shadow.order.served && !shadow.order.changed && isnothing(shadow.order.without)
        @test settle!(shadow).status=="not_issued" && !haskey(shadow.book.stats,X.HEAD)
        lost=scenario(base=other)
        @test !lost.order.served && !lost.order.changed && lost.order.without==other
        @test settle!(lost).status=="not_issued"
        due=scenario(base=other,carry=true)
        @test due.order.served && due.order.changed && due.order.without==other
        passive=scenario(companion=true)
        @test !passive.order.ranked && passive.order.served && passive.order.companion
        @test !passive.order.authority && passive.order.selected==arm==passive.order.without
        @test passive.order.question ∉ passive.ar.ranking_ready && passive.ar.choice.question!=passive.order.question
        @test passive.order.question in passive.ar.served && passive.order.question in passive.ar.ready
        @test passive.ar.choice.question in passive.ar.ranking_ready
        @test X.authorize(passive.k,passive.book,passive.d,passive.roots,restore(passive.ticket),
            passive.obs,passive.d.before,passive.ar.choice.action)
        vote=merge(passive.ticket.arbitration,(;ranking_ready=[passive.ar.ranking_ready;passive.order.question]))
        @test_throws ErrorException X.authorize(passive.k,passive.book,passive.d,passive.roots,
            merge(passive.ticket,(;arbitration=vote)),passive.obs,passive.d.before,passive.ar.choice.action)
        @test settle!(passive).status in ("supported","refuted")
        @test !hasproperty(due.order,:companion)
        @test !hasproperty(lost.order,:companion)
        @test !scenario(base=other,companion=true).order.served
        @test scenario(mode=:no_retention).order.choice.previous===nothing
        cut=scenario(level=1)
        @test settle!(cut).status=="unknown" && isempty(cut.book.stats)
    end
end

function recovery()
    @testset "断点、修订和后来实际使用" begin
        x=scenario()
        (;k,d,book,roots,order,entry,result)=x
        @test restore(order)==order
        G.settle!(book,x.record["generated_route"],entry,result)
        measured=X.measure(order,entry,result,roots)
        paused=restore(book)
        @test X.pay!(k,paused,restore(order),entry,result,roots,measured)==measured
        @test X.pay!(k,book,order,entry,result,roots,measured)==measured
        @test book.stats==paused.stats
        advance!(d,last(result.observation.frames),arm)
        step=scenario(x;commands=[other],base=other,frames=[UInt8[1 5 6 7]])
        settle!(step)
        advance!(d,last(step.result.observation.frames),other)
        again=scenario(merge(x,(;book=restore(book)));frames=[UInt8[6 5 6 7]])
        paid=settle!(again)
        @test again.order.choice.path=="reuse" && again.order.choice.previous.event=="e3"
        @test again.order.choice.binding!=order.choice.binding && again.order.choice.trigger=="failure"
        @test again.order.served && paid.status=="supported" && paid.net==1
        @test again.order.choice.previous.retired==order.choice.binding
        y=scenario(frames=[UInt8[2 3 4 3]])
        miss=settle!(y)
        @test miss.status=="refuted" && miss.net == -1 && isnothing(miss.retained)
        @test y.book.stats[X.ROLE*y.order.choice.problem].status=="restricted"
        @test_throws ErrorException X.pay!(y.k,book,order,entry,result,roots,measured)
    end
    @testset "同一问题的实收反馈能改变首读，与原参考的增量单独核算" begin
        x=setup()
        d=D.begin!(x.d,"e0",UInt8[0 1 1 1])
        advance!(d,UInt8[1 1 0 0],arm)
        advance!(d,UInt8[0 1 0 1],other)
        old=scenario(x;frames=[UInt8[1 1 0 1]])
        @test old.order.served && old.order.choice.ports==[3,4] && old.order.choice.values==[0,1]
        paid=settle!(old)
        @test paid.withdrawn==old.order.choice.binding && paid.retained==4
        advance!(d,last(old.result.observation.frames),arm)
        step=scenario(x;commands=[other],base=other,frames=[UInt8[0 0 0 1]])
        settle!(step)
        advance!(d,last(step.result.observation.frames),other)
        # 另一动作首次改变位置 2。它现在能拟合既往样本，但与实收支持的 4 分歧。
        target=[UInt8[1 0 0 1]]
        without=scenario(x;mode=:no_retention,frames=target)
        restored=scenario(merge(x,(;book=restore(x.book)));frames=target)
        new=restored.order.choice
        @test old.order.choice.problem==without.order.choice.problem==new.problem
        @test without.order.served && restored.order.served && without.order.selected==restored.order.selected==arm
        @test without.order.choice.ports==[2,4] && without.order.choice.values==[0,1]
        @test new.ports==[4,2] && new.values==[1,0] && new.fallback==first(without.order.choice.values)
        @test new.previous.retired==paid.withdrawn && new.binding!=paid.withdrawn
        @test X.authorize(x.k,restored.book,d,x.roots,restored.ticket,restored.obs,d.before,restored.ar.choice.action)
        receipt=settle!(restored)
        @test receipt.status=="supported" && receipt.feedback==1 && receipt.net==0
    end
    @testset "未见点击用可计算的实参细分，仍保留两轴" begin
        d=D.begin!(D.History(),"e0",UInt8[1 2;2 2])
        advance!(d,UInt8[2 3;4 3],(6,1,0))
        advance!(d,UInt8[1 3;4 3],other)
        obs=publicview(d.frame)
        commands=[(6,0,1),(6,1,1),(6,0,0),(6,1,0)]
        @test X.representatives(d,commands,obs)==commands
        j=G.Memory()
        G.align!(j,d.anchor)
        x=(;d,book=j,k=T.OnlineKnowledge(),roots=Dict())
        plan=prepare(x;commands).plan
        @test plan.choice.verification.projection=="click"
        @test first(plan.choice.ports)==0
        @test first(plan.choice.values)==G.at(d.frame,plan.choice.command[2:3]...)
        @test_throws ErrorException X.representatives(d,[(6,1,2)],obs)
    end
end

function protected()
    start=UInt8[1 3]
    ready=UInt8[2 3]
    function row(c,tag,prior,value,source;guards=G.Clause[],hold=false,before="b",reads=["c","u","b","h"])
        effect=(;id=tag,members=[(Int(hold),0)],prior,value,phase=0,guards,rivals=Int[],
            evidence=[(;value,sources=[source])],sources=[source])
        (;command=c,before,reads,effects=NamedTuple[effect])
    end
    n=(;command=arm,frame=start,event="u",words=Dict(1=>1))
    j=G.Memory()
    r=row(arm,"pre",1,2,"u")
    append!(r.effects,row(arm,"hold",3,3,"u";hold=true).effects)
    endgoal=row(other,"finish",2,1,"c";guards=[(0,0,2),(1,0,3)])
    build(s)=G.prepare(j,publicview(start),"b",[arm,other],[r],[endgoal],4;
        observations=s,assess_value=true,review_sources=true)
    @testset "有无覆盖与保护期限分别复算" begin
        uncovered=build([])
        @test only(uncovered.plans).unknown==[arm] && isempty(only(uncovered.plans).universal)
        @test only(uncovered.plans).possible==[arm] && isempty(only(uncovered.plans).covered)
        @test isempty(build([merge(n,(;words=Dict(1=>1,2=>2)))]).offers)
        joined=build([n])
        @test only(joined.plans).covered==only(joined.plans).universal==[arm]
        @test only(joined.plans).protected==[(1,0,3)]
        function freeze(route)
            q=only(route.offers)
            G.freeze(route,(;choice=(;q.action),served=[q.probe.question],ranking_ready=[q.probe.question],
                            compatible_service_votes=true))
        end
        function use(order,id,prior,frames)
            a=publicview(last(frames),order.selected;frames)
            entry=(;event=Dict("event_id"=>order.before),observation=publicview(prior))
            receipt=(;event=Dict("before_ref"=>order.before,"event_id"=>id,"action"=>a.action,
                                "completion"=>"confirmed"),observation=a)
            result=G.settle!(j,order,entry,receipt)
            G.route_deadline(order,result,prior,frames,false)
            result
        end
        @test use(freeze(joined),"a",start,[ready]).handoff.status=="ready"
        terminal=row(other,"finish",2,1,"c";before="a",reads=["c","u","b","h","a"])
        final=G.prepare(j,publicview(ready,arm),"a",[arm,other],[terminal],[],1;
            assess_value=true,review_sources=true)
        received=use(freeze(final),"z",ready,[UInt8[1 4],start])
        @test received.handoff.status=="violated" && received.damage==[(1,1,0,3,4)]
        @test !isnothing(received.withdrawn) && haskey(j.failed,received.withdrawn)
        value=only(received.valuation.completed)
        @test !value.complete && value.hits==1 && value.violations==1
    end
end

prerequisites()
test_receipt()
recovery()
protected()
T.NativeActionCategory.with_backend(T.NativeActionCategory.contract()) do
    T.NativeActionCategory.begin_dispatch!()
    prerequisites()
    test_receipt()
    recovery()
    protected()
end
end
