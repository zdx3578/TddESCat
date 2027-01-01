include("v22_timed_play.jl")
include("v22_discrimination.jl")
include("v22_effect_completion.jl")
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

@testset "同一前缀按证据复用矛盾，换值和换前缀必须重算" begin
    # No pair of the first three constraints conflicts. Their joint meet is empty.
    columns=Dict((1,4)=>BitSet([0,1]),(2,5)=>BitSet([1,2]),(3,6)=>BitSet([0,2]),
                 (3,7)=>BitSet([1]),(4,5)=>BitSet([0,1,2]))
    receipts=Tuple{Symbol,Vector{Tuple{Int,Int}}}[]
    record=(kind,proof)->push!(receipts,(kind,proof))
    lookup=(sample,value)->get(columns,(sample,value),nothing)
    solve=X.prefix_intersections(lookup;observed=record)
    @test isempty(solve([1,2,3],[4,5,6]))
    @test last(receipts)[1]==:conflict && length(last(receipts)[2])==3
    @test isempty(solve([3,4,2,1],[6,5,5,4]))
    @test last(receipts)[1]==:reuse
    @test solve([1,2,3],[4,5,7])==BitSet([1])
    @test solve([1,3],[4,6])==BitSet([0])
    @test isempty(solve([1,3],[4,9]))
    @test last(receipts)[1]==:missing
    @test_throws ArgumentError solve([1,2],[4])
    @test_throws ArgumentError solve(Int[],Int[])
    for firstmask in 0:7, secondmask in 0:7, thirdmask in 0:7
        rows=[BitSet(i for i in 0:2 if !iszero((mask>>i)&1))
              for mask in (firstmask,secondmask,thirdmask)]
        current=X.prefix_intersections((index,value)->rows[index])
        for chosen in ([1,2],[3,1],[1,2,3],[3,2,1],[2,3],[2,1,3])
            expected=reduce(intersect,rows[chosen])
            @test current(chosen,fill(1,length(chosen)))==expected
        end
    end
end

@testset "实验身份和遮蔽范围不可在续跑时替换" begin
    s=Dict{String,Any}("search_experiment_version"=>1,"step_review_version"=>1,
        "source_route_version"=>1,"search_experiment_mode"=>"full")
    @test X.session(s,false)
    withenv("TDDESCAT_SEARCH_MODE"=>"no_retention") do
        @test T.configured_search_mode((execution=Dict(),))==:full
        for mode in T.SEARCH_MODES
            cfg=(execution=Dict("unified_search_mode"=>String(mode)),)
            @test T.configured_search_mode(cfg)==mode
        end
        @test_throws ArgumentError T.configured_search_mode((execution=Dict("unified_search_mode"=>1),))
        @test_throws ArgumentError T.configured_search_mode((execution=Dict("unified_search_mode"=>"undeclared"),))
        @test_throws ErrorException X.session(s,false;expected=:no_failure)
    end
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
    capture=Ref{Any}(nothing)
    plan=X.prepare(k,d,book,obs,commands,forecasts,route,remaining,roots,"build";mode,readers=capture)
    (;obs,route,plan,readers=capture[])
end

@testset "现有各读法和同令末值、同域末值、保持、原参考同答，无需争用" begin
    d=D.begin!(D.History(),"e0",UInt8[1 2])
    advance!(d,UInt8[2 1],arm)
    advance!(d,UInt8[1 1],other)
    advance!(d,UInt8[1 1],arm)
    book=G.Memory()
    G.align!(book,d.anchor)
    current=prepare((;d,book,roots=Dict("e$i"=>"e$i" for i in 1:3),k=T.OnlineKnowledge()))
    @test isempty(current.plan.offers) && isnothing(current.plan.choice)
    @test current.plan.counts.matched>0 && isempty(current.plan.frontier.discrimination.rows)
end

@testset "同一输入和使用义务的三次求解" begin
    # Revoking aliases individually preserves the image. Revoking their
    # shared prerequisite removes it. A new spelling cannot add a value.
    w=X.reach_outcomes([2,4],[4,5,5],Int[4],Int[2,4],[5,5])
    @test w.kind=="new_result" && w.added==[5] && w.replaceable==2
    @test w.before==[2,4] && w.current==[4,5] && w.without_all==[2,4]
    @test X.reach_outcomes([5],[5,5],[5],[5],[5]).kind=="equivalent"
    @test X.reach_outcomes([2],[5],[5],[2,5],Int[]).kind=="equivalent"
    @test X.reach_outcomes([3,5],[5],[5],[3,5],Int[]).kind=="decidable"
    @test X.reach_outcomes(Int[],[3,3],Int[],Int[],[3,3]).kind=="new_domain"
    @test X.reach_outcomes(Int[],[3],Int[],[3],[3]).kind=="equivalent"
    @test X.trigger_for(true,true,:full)=="failure"
    @test X.trigger_for(true,true,:no_failure)=="opportunity"
    @test X.trigger_for(true,true,:no_opportunity)=="failure"
    @test X.trigger_for(false,false,:no_opportunity)=="exploration"
    @test X.trigger_for(false,true,:no_opportunity)=="opportunity"
    @test X.masked_trigger(:no_opportunity,"opportunity")
    @test !X.masked_trigger(:no_opportunity,"exploration")
end

@testset "由已付后继生成竞争程序，保留整令、实收和学习边界" begin
    x=setup()
    trial(;kw...)=prepare(x;kw...).plan
    req=trial()
    @test req.choice.trigger=="opportunity" && req.choice.command==arm
    @test req.choice.guard.inside==Int[] && req.choice.guard.outside==[3,4]
    @test req.choice.test.pairs==3 && req.choice.test.fresh && !req.choice.test.authority
    @test req.choice.reach.kind=="unknown" && req.choice.legacy_trigger=="opportunity"
    @test req.counts.opportunities>0 && req.counts.explorations==0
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
    (;obs,route,plan,readers)=prepare(x;commands,mode)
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
    order=X.freeze(plan,ar,contracts;readers)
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
        @test q.path=="new" && isnothing(q.previous) && q.ports==prepare(x;mode=:no_retention).plan.choice.ports
        @test q.trigger=="opportunity" && q.reach.kind=="outside" && q.reach.projection=="new_domain"
        @test isempty(trial.order.frontier.transitions)
        @test only(trial.order.frontier.extensions).constant==2 && q.test.outside==[3]
        @test q.reach.alternatives==[(;port=2,value=3,appeared="e4",other=nothing)]
        @test q.reach.previous.before=="e2" && isempty(q.reach.before) && isempty(q.reach.without_all)
        @test q.reach.current==[3] && q.reach.opened==[2] && q.reach.replaceable==0
        @test isnothing(prepare(x;mode=:no_opportunity).plan.choice)
        @test prepare(x;mode=:no_retention).plan.choice.trigger=="opportunity"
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
        @test [p.site for p in mixed.frontier.pending]==[1,2] && mixed.unresolved.conflict==["e1","e3"]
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
        stamp=order.frontier.discrimination
        @test stamp.winner==1 && only(stamp.rows).exploratory && only(stamp.rows).possible==3
        @test stamp.conditional=="separate_complete" && stamp.missing==0
        # A new seal cannot make an invented elimination count legitimate.
        altered=merge(stamp,(;scores=[merge(only(stamp.scores),(;guaranteed=9))]))
        body=merge(Base.structdiff(order,(;seal=nothing)),(;frontier=merge(order.frontier,(;discrimination=altered))))
        forged=(;body...,seal=T.semantic_hash(body))
        fake=merge(ticket,(;decision_record=merge(record,Dict("search_experiment"=>forged))))
        @test_throws ErrorException X.authorize(k,book,d,roots,restore(fake),obs,d.before,ar.choice.action)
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

function reading_tape(button=arm)
    d=D.begin!(D.History(),"e0",UInt8[1 1 1 2 2 3 3])
    advance!(d,UInt8[2 2 3 4 5 4 5],button)
    advance!(d,UInt8[1 1 1 6 6 7 7],other)
    book=G.Memory()
    G.align!(book,d.anchor)
    (;d,book,roots=Dict("e$i"=>"e$i" for i in 1:18),k=T.OnlineKnowledge())
end

function extra_issue(x,c;blocked=nothing,remaining=8,mode=:full,forecast=nothing)
    (;d,k,book,roots)=x
    obs=publicview(d.frame,last(d.samples).command)
    forecasts=D.forecasts(d,obs,d.before,[c])
    route=(;before=d.before,offer=nothing)
    capture=Ref{Any}(nothing)
    plan=X.prepare(k,d,book,obs,[c],forecasts,route,remaining,roots,"build";mode,readers=capture)
    ar=T.task_arbitration((;action=G.action(c),reason="coverage"),nothing,nothing,nothing,nothing;
        program=false,conditional=false,continuing_contact=false,object_probes=false,
        open_questions=plan.offers,compatible_service_votes=true,source_routes=true)
    contracts=T.freeze_question_contracts(ar,(;action=ar.choice.action),d.before,(),nothing)
    order=X.freeze(plan,ar,contracts;readers=capture[],forecast)
    @test order.selected==c && !order.authority && !hasproperty(order,:readers)
    if !isnothing(blocked)
        alt=merge(capture[],(;offer=(;effect=(;members=blocked))))
        isolated=X.freeze(plan,ar,contracts;readers=alt)
        @test !hasproperty(isolated,:predictions)
    end
    if mode==T.search_mode()
        record=Dict{String,Any}("search_experiment"=>order,"generated_route"=>route)
        isnothing(forecast) || (record["adjacent_effect"]=(;forecast))
        ticket=(;decision_record=record,dispatch_scope=(;remaining,),
            decision=(;ranked=[(;action=G.action(c))]),arbitration=(;ar.served,ar.ranking_ready,contracts))
        @test X.authorize(k,book,d,roots,restore(ticket),obs,d.before,G.action(c))
        if hasproperty(order,:recursive)
            body=Base.structdiff(order,(;recursive=nothing,seal=nothing))
            dropped=(;body...,seal=T.semantic_hash(body))
            altered=merge(ticket,(;decision_record=merge(record,Dict("search_experiment"=>dropped))))
            @test_throws ErrorException X.authorize(k,book,d,roots,restore(altered),obs,d.before,G.action(c))
        end
        if hasproperty(order,:predictions)
            body=Base.structdiff(order,(;predictions=nothing,seal=nothing))
            dropped=(;body...,seal=T.semantic_hash(body))
            altered=merge(ticket,(;decision_record=merge(record,Dict("search_experiment"=>dropped))))
            @test_throws ErrorException X.authorize(k,book,d,roots,altered,obs,d.before,G.action(c))
            revoked=first(order.predictions.rows).binding
            push!(k.dependencies.invalid,revoked)
            @test_throws ErrorException X.authorize(k,book,d,roots,restore(ticket),obs,d.before,G.action(c))
            delete!(k.dependencies.invalid,revoked)
        end
    end
    order
end

function extra_paid!(x,c,frame;withdraw=false,mode=:full,forecast=nothing)
    order=extra_issue(x,c;mode,forecast)
    (;d,roots,k,book)=x
    entry=(;event=Dict("event_id"=>d.before),observation=publicview(d.frame,last(d.samples).command))
    after=publicview(frame,c)
    event="e"*string(length(d.samples)+1)
    response=(;event=Dict("event_id"=>event,"before_ref"=>d.before,"action"=>after.action,
                           "completion"=>"confirmed"),observation=after)
    measured=X.measure(order,entry,response,roots)
    book.last=event # the ordinary route has committed this receipt first
    withdraw && push!(k.dependencies.invalid,order.before)
    paid=X.pay!(k,book,order,entry,response,roots,measured)
    @test paid==X.pay!(k,book,order,entry,response,roots,measured)
    advance!(d,frame,c)
    (;order,paid)
end

function secondary_readers()
    @testset "同令未覆盖成员的实收、同值地址保留、分歧、限制和独立重用" begin
        x=reading_tape()
        issue=extra_issue(x,arm;blocked=[(2,0)])
        @test issue.choice.sites==[1,2]
        first=only(issue.predictions.rows)
        @test first.sites==[3] && first.ports==[6] && first.values==[7] && first.aliases==[6,7]
        @test first.trigger=="opportunity" && first.reach.kind=="unknown" && first.reference==3 && first.latest==3
        @test first.test.constant==3 && first.test.outside==[7] && first.guard.inside==Int[]
        @test !issue.predictions.control && isnothing(first.previous)
        @test !hasproperty(extra_issue(x,arm;mode=:no_discovery),:predictions)
        @test !hasproperty(extra_issue(x,arm;mode=:no_opportunity),:predictions)
        @test !hasproperty(extra_issue(x,arm;remaining=1),:predictions)
        @test isempty(x.book.stats)
        p=extra_paid!(x,arm,UInt8[6 6 7 4 5 4 5])
        measured=only(p.paid.predictions)
        split=only(t for t in p.paid.extensions if t.problem==first.problem)
        @test split.verdict=="copy" && split.errors==[1,0] && !split.credit
        @test measured.status=="supported" && measured.comparison.original==1
        @test measured.comparison.cold==0 && measured.comparison.constant==1
        extra_paid!(x,other,UInt8[1 1 1 8 8 8 9])
        q=extra_paid!(x,arm,UInt8[8 8 9 4 5 4 5])
        next=only(q.order.predictions.rows)
        @test next.previous.event=="e3" && next.ports==[6,7] && next.values==[8,9]
        @test next.trigger=="failure" && next.problem==first.problem
        miss=only(q.paid.predictions)
        @test miss.status=="refuted" && miss.withdrawn==next.binding && miss.retained==7
        extra_paid!(x,other,UInt8[1 1 1 8 8 8 9])
        r=extra_paid!(x,arm,UInt8[8 8 9 4 5 4 5])
        repaired=only(r.order.predictions.rows)
        @test repaired.previous.event=="e5" && repaired.previous.retired==next.binding
        @test repaired.ports==[7] && repaired.binding!=next.binding && repaired.values==[9]
        @test only(r.paid.predictions).status=="supported"
        # After one independently confirmed reproof the same input can
        # execute the retained graph. New examples still require payment.
        extra_paid!(x,other,UInt8[1 1 1 8 8 8 9])
        live=extra_issue(x,arm)
        again=only(live.predictions.rows)
        @test again.path=="reuse" && again.ports==[7]
        @test again.verified.prefix==3 && again.verified.executions==3
        @test again.previous.program==again.verified.program
        @test again.previous.support==T.semantic_hash((repaired.sources,repaired.answers))
        @test again.values==repaired.values
        @test !hasproperty(extra_issue(x,arm;mode=:no_retention),:predictions)
        slot=X.prediction_key(again.problem,arm)
        history=x.book.stats[slot]
        for broken in ((;support="detached"),(;checked=1),(;program=(;operation="absent",inputs=(1,2))))
            x.book.stats[slot]=merge(history,broken)
            @test_throws ErrorException extra_issue(x,arm)
            x.book.stats[slot]=history
        end
        @test T.semantic_hash(again)==T.semantic_hash(only(extra_issue(x,arm).predictions.rows))
        click=(6,5,0)
        y=reading_tape(click)
        first_click=only(extra_paid!(y,click,UInt8[6 6 7 4 5 4 5]).order.predictions.rows)
        @test first_click.ports==[0] && first_click.verified.program.projection=="click"
        extra_paid!(y,other,UInt8[1 1 1 8 8 9 9])
        resumed=merge(y,(;book=restore(y.book)))
        live_click=only(extra_issue(resumed,click).predictions.rows)
        @test live_click.path=="reuse" && live_click.ports==[0] && live_click.values==[9]
        @test live_click.verified.prefix==1 && live_click.verified.executions==3
        for revoked in (first_click.binding,live_click.binding)
            push!(resumed.k.dependencies.invalid,revoked)
            @test !hasproperty(extra_issue(resumed,click),:predictions)
            delete!(resumed.k.dependencies.invalid,revoked)
        end
        z=reading_tape()
        confirmed=extra_paid!(z,arm,UInt8[6 6 7 4 5 4 5])
        claim=only(confirmed.order.predictions.rows)
        key=X.prediction_key(claim.problem,arm)
        @test haskey(z.book.stats,key)
        push!(z.k.dependencies.invalid,claim.binding)
        extra_paid!(z,other,UInt8[1 1 1 8 8 9 9])
        @test !haskey(z.book.stats,key)
        fresh=only(extra_issue(z,arm).predictions.rows)
        @test fresh.path=="new" && isnothing(fresh.previous) && fresh.verified.prefix==0
        for cause in (:withdrawn,:overlap,:unknown)
            w=reading_tape()
            cause==:overlap && (w.roots["e3"]="e1")
            cause==:unknown && delete!(w.roots,"e1")
            receipt=extra_paid!(w,arm,UInt8[6 6 7 4 5 4 5];withdraw=cause==:withdrawn)
            u=only(receipt.paid.predictions)
            @test u.status==(cause==:withdrawn ? "withdrawn" : "unknown")
            @test isnothing(u.retained) && isnothing(u.comparison) && u.actual==[7]
        end
    end
end

function failed_reader(button=arm)
    d=D.begin!(D.History(),"e0",UInt8[0 8 9 7 8 0])
    for (i,f) in enumerate((UInt8[1 1 4 9 4 0], UInt8[1 1 5 9 5 0],
                            UInt8[1 2 2 6 2 0], UInt8[1 2 8 7 8 0]))
        advance!(d,f,other)
        response=copy(f)
        response[6]=i+3
        advance!(d,response,button)
    end
    advance!(d,UInt8[1 1 4 6 4 0],other)
    book=G.Memory()
    G.align!(book,d.anchor)
    (;d,book,roots=Dict("e$i"=>"e$i" for i in 0:28),k=T.OnlineKnowledge())
end

function projected_competitors()
    @testset "删除来源只缩小终点原色，重开所有同色竞争，保留支撑及空行" begin
        image(n)=permutedims(UInt8[(n>>i)&1 for i in 0:2])
        total=Ref(0)
        for i in 0:7, j in 0:7, k in 0:7
            d=D.begin!(D.History(),"e0",image(i))
            advance!(d,image(j),arm)
            advance!(d,image(k),arm)
            origins=["g","h"]
            basis=X.position_solve(d,arm,[1,2],Ref(65536)).graph
            projection=X.incidence_projection(d,arm,origins,Ref(65536))
            for kept in ([1],[2],[1,2])
                full,left=Ref(65536),Ref(65536)
                a=X.position_solve(d,arm,kept,full;ordered=true,origins)
                b=X.position_solve(d,arm,kept,left;ordered=true,origins,focus=BitSet([0]))
                @test a.graph.active==b.graph.active && a.graph.exact==b.graph.exact &&
                    filter(f->f.prior==0,a.fits)==b.fits && left[]>=full[]
                using_index=X.position_solve(d,arm,kept,Ref(65536);ordered=true,origins,focus=BitSet([0]),basis)
                @test using_index.fits==b.fits && using_index.graph.active==a.graph.active
                if length(kept)==1
                    removed=origins[3-only(kept)]
                    masked=X.position_solve(d,arm,kept,Ref(65536);ordered=true,origins,
                        focus=BitSet([0]),basis,projection,removed)
                    @test masked.fits==b.fits && masked.graph.active==a.graph.active
                end
                total[]+=left[]-full[]
            end
        end
        @test total[]>0
        d=D.begin!(D.History(),"e0",UInt8[0 1 0 1 0 1 0 0 2 0 2 0 2 0])
        advance!(d,UInt8[0 0 1 0 0 0 0 0 0 2 0 0 0 0],arm)
        advance!(d,UInt8[0 1 0 1 0 1 0 0 2 0 2 0 2 0],other)
        q=X.position_solve(d,arm,[1,2],Ref(4096);focus=BitSet([0]))
        @test Set(f.value for f in q.fits)==Set([1,2])
        @test all(f->f.status=="conflict",q.fits)
        @test isnothing(X.position_solve(d,arm,[1,2],Ref(1);focus=BitSet([0])))
    end
end

function timed_disagreement()
    @testset "同令旧作用完全成立，首次可分时只检验两种整项预期" begin
        image(n)=UInt8[i<=n ? 7 : 4 for row in 1:2, i in 1:7]
        function ready()
            d=D.begin!(D.History(),"e0",image(0))
            for (i,n) in enumerate((1,1,2,2))
                advance!(d,image(n),i==3 ? arm : other)
            end
            book=G.Memory()
            G.align!(book,d.anchor)
            x=(;d,book,roots=Dict("e$i"=>"e$i" for i in 1:15),k=T.OnlineKnowledge())
            trial=extra_paid!(x,arm,image(3))
            @test only(trial.paid.placements).status=="supported"
            @test !hasproperty(only(trial.order.placements.programs).context,:timing)
            x
        end
        y=ready()
        prior=extra_issue(y,arm).placements
        @test prior.complete && isnothing(prior.consumer)
        law=only(prior.programs)
        p=only(prior.rows)
        @test p.path=="reuse" && !p.use && p.execution.value==7
        @test law.targets==[4,11] && law.context.state=="consistent"
        @test law.context.timing.hits==[1,3,5] && law.context.timing.age==1
        @test law.program.alternative.value==0 && isempty(law.program.alternative.eligible)
        @test !isnothing(first(law.program.alternative.deletions))
        @test all(m->only(m.contrast).slot==1,prior.masks)
        @test any(m->only(m.contrast).retained===false && only(m.admitted),prior.masks)
        @test !only(extra_issue(y,arm;mode=:no_failure).placements.rows).use
        @test isempty(extra_issue(y,arm;mode=:no_opportunity).placements.rows)
        incomplete=X.position_solve(y.d,arm,1:5,Ref(65536);
            ordered=true,origins=["a","b","c",nothing,"e"])
        @test !hasproperty(only(incomplete.fits).context,:timing)
        stayed=only(extra_paid!(y,arm,image(3)).paid.placements)
        @test stayed.alternative===true && stayed.status=="refuted"
        @test !y.book.stats[X.placement_key(p.problem)].authorized
        early=only(extra_paid!(ready(),arm,image(4)).paid.placements)
        @test early.equal && early.alternative===false && early.status=="supported"
        mixed=image(3)
        mixed[1,4]=7
        partial=only(extra_paid!(ready(),arm,mixed).paid.placements)
        @test !partial.equal && partial.alternative===false && partial.status=="refuted"
    end
end

function successor_consumers()
    @testset "由未解到达的次序重建两端作用，删证不缝合时间" begin
        image(n)=UInt8[i<=n ? 7 : 4 for row in 1:2, i in 1:7]
        function sample(;last=other)
            d=D.begin!(D.History(),"e0",image(0))
            for (i,n) in enumerate((1,1,2,2))
                advance!(d,image(n),i==4 ? last : arm)
            end
            book=G.Memory()
            G.align!(book,d.anchor)
            (;d,book,roots=Dict("e$i"=>"e$i" for i in 1:18),k=T.OnlineKnowledge())
        end
        x=sample()
        d=x.d
        solve(rows;origins=nothing)=only(X.position_solve(d,arm,rows,Ref(X.COMMAND_BUDGET);ordered=true,origins).fits)
        base=only(X.position_solve(d,arm,1:4,Ref(X.COMMAND_BUDGET)).fits)
        @test isempty(base.targets) && base.status=="missing"
        @test solve([1,3,4]).continuation.state=="broken_chain"
        @test solve(1:4;origins=["a","b","c",nothing]).continuation.state=="unassigned"
        @test solve(1:4).targets==[3,10]
        @test isempty(extra_issue(x,arm;mode=:no_failure).placements.rows)
        @test only(extra_issue(x,arm;mode=:no_opportunity).placements.rows).sites==[3,10]
        first=extra_issue(x,arm).placements
        @test first.version==11
        law=only(first.programs)
        @test law.context.state=="successor" && law.context.hits==[1,3]
        @test law.context.shape==[(0,0),(0,1)] && law.context.period==2
        @test law.program.condition.body.values==[0,1] && law.program.proof.value==8
        @test law.program.condition.eligible==[2]
        @test all(m->!only(m.admitted),first.masks)
        x.roots["e5"]="e4"
        initial=extra_paid!(x,arm,image(3))
        @test only(initial.paid.placements).status=="unknown"
        key=X.placement_key(law.problem)
        @test !haskey(x.book.stats,key)
        @test only(extra_issue(x,arm).placements.obstacles).continuation.state=="waiting"
        extra_paid!(x,arm,image(3))
        firstpaid=extra_paid!(x,arm,image(4))
        certified=only(firstpaid.order.placements.rows)
        @test certified.path=="trial" && !certified.use
        @test only(firstpaid.paid.placements).status=="supported"
        extra_paid!(x,other,image(4))
        y=merge(x,(;book=restore(x.book)))
        @test only(extra_issue(y,arm;mode=:no_retention).placements.rows).path=="trial"
        old=y.book.stats[key]
        y.book.stats[key]=merge(old,(;test=merge(old.test,(;period=3))))
        @test_throws ErrorException extra_issue(y,arm)
        y.book.stats[key]=old
        applied=extra_paid!(y,arm,image(5))
        p=only(applied.order.placements.rows)
        @test p.use && p.sites==[5,12] && p.ancestor==certified.binding
        @test p.execution.reads==2 && p.execution.value==p.cold==7
        @test only(applied.paid.placements).equal
        @test X.placement_forecast("e8",arm,true,[merge(p,(;final=[4,4]))]).edits==[(5,4,7),(12,4,7)]
        extra_paid!(y,arm,image(5))
        y.roots["e11"]="e4"
        invalid=extra_paid!(y,arm,image(5))
        @test only(invalid.paid.placements).status=="unknown" && !only(invalid.paid.placements).equal
        @test !y.book.stats[key].authorized && y.book.stats[key].retired==certified.binding
        @test only(extra_issue(y,arm).placements.obstacles).continuation.state=="missed"
    end
end

function conditional_placements()
    @testset "伴随输入消失只作试验，实收反例后重新生成条件" begin
        # Two shifted input streams in distinct fibres. Change their
        # separation so only one displacement explains both histories.
        frame(i,j)=permutedims(UInt8[k==i || k==j ? 2 : k<7 ? 0 : 3 for k in 1:12])
        d=D.begin!(D.History(),"e0",frame(1,7))
        advance!(d,frame(2,8),arm)
        advance!(d,frame(2,10),other)
        advance!(d,frame(3,11),arm)
        advance!(d,frame(3,7),other)
        book=G.Memory()
        G.align!(book,d.anchor)
        x=(;d,book,roots=Dict("e$i"=>"e$i" for i in 1:15),k=T.OnlineKnowledge())
        function issued(step)
            order=step.order.placements
            i=only(findall(r->r.prior==0 && r.value==2,order.rows))
            item=order.rows[i]
            item,order.programs[item.slot],step.paid.placements[i]
        end
        firstp,firstlaw,result=issued(extra_paid!(x,arm,frame(4,8)))
        @test result.status=="supported" && firstp.path=="trial" && !firstp.use
        @test firstlaw.context.required==[3] && isempty(firstlaw.context.missing)
        extra_paid!(x,other,frame(4,0))
        adverse=extra_paid!(x,arm,frame(4,0))
        p,law,r=issued(adverse)
        @test p.path=="reuse" && !p.use && p.ancestor==firstp.binding
        @test law.context.missing==[3] && law.context.state=="distinguish"
        @test r.status=="refuted" && r.alternative===true
        @test !book.stats[X.placement_key(p.problem)].authorized
        @test any(o->o.prior==0 && o.status=="excluded",extra_issue(x,arm).placements.obstacles)
        extra_paid!(x,other,frame(4,7))
        @test !any(p->p.prior==0,extra_issue(x,arm;mode=:no_failure).placements.rows)
        @test any(p->p.prior==0,extra_issue(x,arm;mode=:no_opportunity).placements.rows)
        again=extra_paid!(x,arm,frame(5,8))
        q,nextlaw,s=issued(again)
        @test s.status=="supported" && q.path=="trial" && !q.use && q.problem!=p.problem
        @test q.revision.event=="e7" && q.revision.retired==firstp.binding && q.revision.binding==p.binding
        @test nextlaw.context.misses==[7] && nextlaw.context.required==[3]
        @test nextlaw.program.condition.body.domain==[[1],[0]]
        @test nextlaw.program.condition.body.values==[1,0]
        @test !book.stats[X.placement_key(p.problem)].authorized
        extra_paid!(x,other,frame(5,7))
        old=book.stats[X.placement_key(q.problem)]
        @test old.authorized && old.test.required==[3]
        @test !any(r->r.use,extra_issue(x,arm;mode=:no_retention).placements.rows)
        confirmed=extra_paid!(x,arm,frame(6,8))
        nextp,_,payment=issued(confirmed)
        consumer=confirmed.order.placements.consumer
        @test nextp.binding in consumer.refs
        @test consumer.state=="unsigned" && isnothing(nextp.final)
        tied=merge(nextp,(;final=[nextp.value]))
        @test X.placement_forecast("x",arm,true,[tied]).state=="same"
        changed=merge(nextp,(;final=[0]))
        @test X.placement_forecast("x",arm,true,[changed]).edits==[(6,0,2)]
        @test_throws ErrorException X.placement_forecast("x",arm,true,[changed,changed])
        @test nextp.use && nextp.ancestor==q.binding && payment.status=="supported"
        @test nextp.execution.program==T.semantic_hash((nextp.offset,old.body,old.test))
        @test !book.stats[X.placement_key(p.problem)].authorized
    end
end

function placement_consumers()
    @testset "从真实到达反推相对读数，保留未变化的否证" begin
        shape(k)=permutedims(UInt8[i==k ? 2 : 0 for i in 1:7])
        d=D.begin!(D.History(),"e0",shape(1))
        advance!(d,shape(2),arm)
        book=G.Memory()
        G.align!(book,d.anchor)
        x=(;d,book,roots=Dict("e$i"=>"e$i" for i in 1:12),k=T.OnlineKnowledge())
        function placement(order)
            only(p for p in order.placements.rows if p.prior==0)
        end
        @test isempty(extra_issue(x,arm;mode=:no_opportunity).placements.rows)
        @test !hasproperty(extra_issue(x,arm;mode=:no_discovery),:placements)
        @test !hasproperty(extra_issue(x,arm;remaining=1),:placements)
        @test !hasproperty(extra_issue(x,other),:placements)
        @test placement(extra_issue(x,arm;mode=:no_failure)).sites==[3]
        trial=extra_paid!(x,arm,shape(3))
        t=placement(trial.order)
        @test t.path=="trial" && t.sites==[3] && t.value==2 && t.offset==(1,0)
        @test t.previous===nothing && trial.order.placements.programs[t.slot].program.sources==[2] && isempty(t.role)
        @test first(trial.order.placements.masks).answers==[nothing]
        @test only(trial.paid.placements).status=="supported"
        y=merge(x,(;book=restore(x.book)))
        @test placement(extra_issue(y,arm;mode=:no_retention)).path=="trial"
        @test placement(extra_issue(y,arm)).ancestor==t.binding
        z=merge(y,(;book=restore(y.book),k=T.OnlineKnowledge()))
        push!(z.k.dependencies.invalid,t.binding)
        @test placement(extra_issue(z,arm)).path=="withdrawn"
        wrong=extra_paid!(y,arm,shape(3))
        p=placement(wrong.order)
        @test p.path=="reuse" && p.sites==[4] && p.value==p.cold==2
        @test p.execution.value==2 && p.execution.reads==1
        @test p.execution.program==T.semantic_hash((t.offset,only(trial.order.placements.programs).program.proof.body,nothing))
        @test only(wrong.paid.placements).status=="refuted"
        @test !y.book.stats[X.placement_key(p.problem)].authorized
        @test isempty(extra_issue(y,arm).placements.rows)
        @test any(x->x.status=="conflict",extra_issue(y,arm).placements.obstacles)
        # The exact same endpoint with a different input map may not
        # inherit this permission. Removing that proof also removes reuse.
        for kind in (:overlap,:withdrawn,:missing)
            z=D.begin!(D.History(),"e0",shape(1))
            advance!(z,shape(2),arm)
            b=G.Memory()
            G.align!(b,z.anchor)
            roots=Dict("e1"=>"g1","e2"=>"g2")
            kind==:overlap && (roots["e2"]="g1")
            kind==:missing && delete!(roots,"e1")
            run=(;d=z,book=b,roots,k=T.OnlineKnowledge())
            out=extra_paid!(run,arm,shape(3);withdraw=kind==:withdrawn)
            @test !haskey(b.stats,X.placement_key(t.problem))
            if kind==:missing
                @test out.order.placements.state=="unassigned" && isempty(out.paid.placements)
            else
                @test only(out.paid.placements).status==(kind==:overlap ? "unknown" : "withdrawn")
            end
        end
        @test X.move_site(7,(1,0),2,7)==0 && X.move_site(8,(-1,0),2,7)==0
        @test isnothing(X.position_solve(d,arm,eachindex(d.samples),Ref(0)))
        budget=Ref(65536)
        restored=X.position_solve(d,arm,[1,2],budget)
        @test any(q->q.status=="defined" && q.targets==[4],restored.fits)
        @test all(q->q.status!="defined" || q.prior!=0,
                  X.position_solve(d,arm,eachindex(d.samples),budget).fits)
        aliased=D.begin!(D.History(),"a",UInt8[2 0 2])
        advance!(aliased,UInt8[0 2 0],arm)
        @test only(filter(f->f.prior==0,X.position_solve(aliased,arm,[1],budget).fits)).status=="ambiguous"
    end
end

function transport_consumers()
    @testset "新坐标先独立检验角色映射，再在同一成员上复用" begin
        frame(y)=UInt8[2 2 2 2 5 2 2 y]
        click(i)=(6,i,0)
        function history()
            d=D.begin!(D.History(),"e0",frame(0))
            for (i,v) in ((0,7),(5,6))
                advance!(d,frame(v),click(i))
                advance!(d,frame(0),other)
            end
            book=G.Memory()
            G.align!(book,d.anchor)
            (;d,book,roots=Dict("e$i"=>"e$i" for i in 1:20),k=T.OnlineKnowledge())
        end
        x=history()
        function row(x,i;mode=:full)
            only(extra_issue(x,click(i);mode).recursive.rows)
        end
        @test isnothing(row(x,0).transport)
        @test isnothing(row(x,1;mode=:no_opportunity).transport)
        @test row(x,4).transport.path=="unsupported"
        z=history()
        delete!(z.roots,"e1")
        @test row(z,1).transport.path=="unassigned"
        test=extra_paid!(x,click(1),frame(7))
        p=only(test.order.recursive.rows)
        t=p.transport
        @test t.path=="trial" && t.value==7 && !t.control
        @test t.commands==[click(0),click(5)] && isnothing(p.application.use)
        @test first(t.routes).proof.support==[1] && isempty(first(t.routes).proof.eligible)
        @test first(t.deletions).values==[] && last(t.deletions).values==[7]
        @test only(test.paid.recursive).transport.status=="supported"
        grants=filter(k->startswith(k,X.TRANSPORT),collect(keys(x.book.stats)))
        @test length(grants)==1
        key=only(grants)
        @test x.book.stats[key].binding==p.binding
        extra_paid!(x,other,frame(0))
        x=merge(x,(;book=restore(x.book)))
        @test row(x,2;mode=:no_retention).transport.path=="trial"
        @test first(row(x,2).transport.routes).ancestor==p.binding
        z=merge(x,(;book=restore(x.book),k=T.OnlineKnowledge()))
        push!(z.k.dependencies.invalid,p.binding)
        @test row(z,2).transport.path=="withdrawn"
        live=extra_paid!(x,click(2),frame(7))
        @test only(live.order.recursive.rows).transport.path=="reuse"
        @test only(live.paid.recursive).transport.status=="supported"
        @test x.book.stats[key].binding==p.binding
        extra_paid!(x,other,frame(0))
        x.roots["e9"]="e3"
        wrong=extra_paid!(x,click(3),frame(6))
        bad=only(wrong.paid.recursive).transport
        @test bad.separation=="overlap" && bad.status=="unknown" && bad.misses==1
        @test !x.book.stats[key].authorized && x.book.stats[key].retired==p.binding
        for kind in (:overlap,:unknown,:withdrawn,:refuted)
            z=history()
            kind==:overlap && (z.roots["e5"]="e1")
            kind==:unknown && delete!(z.roots,"e5")
            seen=extra_paid!(z,click(1),frame(kind==:refuted ? 6 : 7);withdraw=kind==:withdrawn)
            @test only(seen.paid.recursive).transport.status==(kind in (:overlap,:unknown) ? "unknown" : string(kind))
            @test !haskey(z.book.stats,key)
        end
    end
end

function contact_consumers()
    @testset "同令共现解出相邻分量，原投影冲突、删证、独立复用及撤回" begin
        function scene(n;distractor=true)
            local x=zeros(UInt8,1,11)
            x[n]=7
            x[n+1]=2
            distractor && (x[9]=2)
            x
        end
        function setup_contact()
            d=D.begin!(D.History(),"e0",scene(2;distractor=false))
            advance!(d,scene(2),other)
            advance!(d,scene(3),arm)
            advance!(d,scene(4),arm)
            book=G.Memory()
            G.align!(book,d.anchor)
            (;d,book,roots=Dict("e$i"=>"e$i" for i in 1:12),k=T.OnlineKnowledge())
        end
        target(rows)=only(p for p in rows if p.prior==0 && p.value==2)
        function claim(step)
            issue=step.order.placements
            i=only(findall(p->p.prior==0 && p.value==2,issue.rows))
            local p=issue.rows[i]
            p,issue.programs[p.slot],step.paid.placements[i]
        end
        x=setup_contact()
        rows=eachindex(x.d.samples)
        raw=X.position_solve(x.d,arm,rows,Ref(X.COMMAND_BUDGET))
        @test target(raw.fits).status=="conflict"
        # Exhaust the budget at each step of inverse-image construction.
        # A stopped search must not cache a negative or publish a partial fit.
        let hits=Dict((0,2)=>[2,3],(2,7)=>[2,3]), cache=Dict{Tuple{Int,Int},NamedTuple}()
            par=(;status="defined",context=(;state="consistent"),targets=[4,5],offset=(0,1))
            parents=Dict((2,7)=>par)
            for n in 0:1
                left=Ref(n)
                @test isnothing(X.contact_fit(x.d,raw.graph,target(raw.fits),[7],hits,cache,left,parents))
                @test isempty(cache) && left[]<0
            end
        end
        left=Ref(X.COMMAND_BUDGET)
        full=X.position_solve(x.d,arm,rows,left;ordered=true)
        spent=X.COMMAND_BUDGET-left[]
        @test 0<spent<4096 && target(full.fits).context.state=="contact"
        @test all(n->isnothing(X.position_solve(x.d,arm,rows,Ref(n);ordered=true)),0:spent-1)
        @test X.position_solve(x.d,arm,rows,Ref(spent);ordered=true).fits==full.fits
        @test isnothing(X.position_solve(x.d,arm,rows,Ref(2);ordered=true))
        @test !any(p->p.prior==0 && p.value==2,extra_issue(x,arm;mode=:no_failure).placements.rows)
        @test target(extra_issue(x,arm;mode=:no_opportunity).placements.rows).sites==[6]
        trial=extra_paid!(x,arm,scene(5))
        issued=trial.order.placements
        p,law,r=claim(trial)
        @test p.path=="trial" && !p.use && r.status=="supported"
        @test law.context.state=="contact" && law.context.via==7
        @test law.context.pivots==[4] && law.context.hits==[2,3]
        @test law.program.sources==[5] && law.targets==p.sites==[6]
        @test law.program.condition.value==1 && law.program.proof.value==3
        @test !isnothing(first(law.program.proof.deletions))
        @test issued.complete && length(issued.masks)==3
        ix=findfirst(==(p),issued.rows)
        @test [mask.answers[ix] for mask in issued.masks]==[2,nothing,nothing]
        @test [mask.admitted[ix] for mask in issued.masks]==[true,false,false]
        @test only(first(issued.masks).contacts)==(;slot=p.slot,retained=false,alternative=true)

        @test target(extra_issue(x,arm;mode=:no_retention).placements.rows).path=="trial"
        key=X.placement_key(law.problem)
        z=deepcopy(x)
        push!(z.k.dependencies.invalid,p.binding)
        @test target(extra_issue(z,arm).placements.rows).path=="withdrawn"
        z=deepcopy(x)
        old=z.book.stats[key]
        z.book.stats[key]=merge(old,(;test=merge(old.test,(;via=3))))
        @test_throws ErrorException extra_issue(z,arm)
        current,proved,paid=claim(extra_paid!(x,arm,scene(6)))
        @test current.path=="reuse" && current.use && current.ancestor==p.binding
        @test current.sites==[7] && proved.program.sources==[6] && paid.equal
        @test current.execution.value==2 && current.execution.reads==1
        extra=scene(7)
        extra[11]=2
        last,_,result=claim(extra_paid!(x,arm,extra))
        @test last.use && iszero(result.errors.predicted)
        @test !result.equal && result.status=="refuted"
        @test !x.book.stats[key].authorized && x.book.stats[key].retired==p.binding

        linked=setup_contact()
        linked.roots["e4"]="e2"
        _,_,overlap=claim(extra_paid!(linked,arm,scene(5)))
        @test overlap.status=="unknown" && !haskey(linked.book.stats,key)
        @test X.contact_image(UInt8[0 2 4;2 0 0],0,2,[3],(1,0),Ref(100))==Int[]
    end
end

include("v22_placement_drives.jl")

function endpoint_consumers()
    @testset "原签同答不授予首次改写，整像包含、独立重证、撤证分别检查" begin
        image(n)=UInt8[i<=n ? 7 : 4 for row in 1:2, i in 1:7]
        vote(edits=NTuple{5,Int}[])=(;command=arm,edits,expects_empty=isempty(edits))
        d=D.begin!(D.History(),"e0",image(0))
        for (i,n) in enumerate((1,1,2,2))
            advance!(d,image(n),i==4 ? other : arm)
        end
        book=G.Memory()
        G.align!(book,d.anchor)
        x=(;d,book,roots=Dict("e$i"=>"e$i" for i in 1:14),k=T.OnlineKnowledge())
        initial=extra_paid!(x,arm,image(3);forecast=vote([(0,2,0,4,7),(0,2,1,4,7)]))
        key=X.placement_key(only(initial.order.placements.rows).problem)
        @test only(initial.order.placements.programs).contrast.state=="same"
        @test only(initial.paid.placements).status=="supported"
        @test book.stats[key].authorized && isempty(book.stats[key].rivals)
        extra_paid!(x,other,image(3))
        current(f)=extra_issue(x,arm;forecast=f).placements
        ext=current(vote([(0,3,1,4,7)]))
        @test only(ext.programs).contrast.state=="extension"
        @test ext.consumer.edits==[(4,4,7)]
        outside=current(vote([(0,3,1,4,7),(0,5,0,4,7)]))
        @test isnothing(outside.consumer) && only(outside.programs).contrast.reference==[6,11]
        third=current(vote([(0,3,1,4,7),(0,3,0,4,6)]))
        @test isnothing(third.consumer) && only(third.programs).contrast.foreign==[4]
        old=book.stats[key]
        for cause in (:no_opportunity,:overlap,:withdrawn)
            z=deepcopy(x)
            mode=cause==:no_opportunity ? cause : :full
            cause==:overlap && (z.roots["e7"]="e1")
            attempt=extra_paid!(z,arm,image(4);forecast=vote(),mode,withdraw=cause==:withdrawn)
            @test !only(attempt.order.placements.rows).use
            @test z.book.stats[key]==old
            @test isempty(T.qualified_effects(attempt.order,attempt.paid))
        end
        probe=extra_paid!(x,arm,image(4);forecast=vote())
        issue=probe.order.placements
        p=only(issue.rows)
        @test p.path=="reuse" && !p.use && isnothing(issue.consumer)
        @test only(issue.programs).contrast.unseen==[4]
        @test book.stats[key].rivals==[4] && book.stats[key].event=="e7"
        @test T.qualified_effects(probe.order,probe.paid)==[p.binding]
        unproved=merge(probe.order,(;placements=merge(issue,(;complete=false))))
        @test !X.promote_replacement(unproved,p)
        extra_paid!(x,other,image(4))
        @test isnothing(extra_issue(x,arm;mode=:no_retention,forecast=vote()).placements.consumer)
        retry=current(vote())
        @test only(retry.programs).contrast.state=="proved" && only(retry.rows).ancestor==p.binding
        @test retry.consumer.edits==[(5,4,7),(12,4,7)]
        failed=extra_paid!(x,arm,image(4);forecast=vote())
        @test !only(failed.paid.placements).equal
        @test !book.stats[key].authorized && isempty(book.stats[key].rivals)
    end
end

function reciprocal_consumers()
    @testset "失败的原像在实测双射上求逆，额外变化即撤销" begin
        d=D.begin!(D.History(),"e0",UInt8[1 0 0 2])
        advance!(d,UInt8[1 0 0 0],other)
        advance!(d,UInt8[0 1 0 0],arm)
        k=T.OnlineKnowledge()
        book=G.Memory()
        G.align!(book,d.anchor)
        roots=Dict("e$i"=>"e$i" for i in 1:8)
        x=(;d,book,k,roots)
        pick(s)=only(f for f in s.fits if f.prior==1)
        solve(endpoint)=X.position_solve(d,arm,eachindex(d.samples),Ref(X.COMMAND_BUDGET);ordered=true,endpoint)
        raw=X.position_solve(d,arm,1:2,Ref(X.COMMAND_BUDGET))
        @test pick(raw).status=="ambiguous"
        @test pick(solve(Dict{Int,Int}())).inverse.reason=="incompatible_endpoint"
        @test pick(solve(Dict(3=>1,2=>2))).status=="ambiguous"
        s=solve(Dict(3=>1))
        f=pick(s)
        @test f.targets==[2] && f.offset==(-1,0) && f.context.forward==[3] && 3 ∉ s.graph.active
        @test f.context.state=="reciprocal" && X.placement_supported(f.context)
        @test !X.placement_supported(pick(solve(nothing)).context)
        a=X.position_program(d,s.graph,f)
        @test a.sources==[3] && a.proof.value==1 && a.counts==[(0,1)]
        nofail=extra_issue(x,arm;mode=:no_failure).placements
        @test !any(r->r.prior==1,nofail.rows)
        @test any(f->f.prior==1 && f.trigger=="failure" && f.masked,nofail.obstacles)
        @test only(r for r in extra_issue(x,arm;mode=:no_opportunity).placements.rows if r.prior==1).path=="trial"
        trial=extra_paid!(x,arm,UInt8[0 0 1 0])
        row=only(p for p in trial.order.placements.rows if p.prior==1)
        @test !row.use && row.path=="trial"
        @test only(r for r in trial.paid.placements if r.binding==row.binding).status=="supported"
        @test X.invoke_reciprocal(d,solve(Dict(4=>1)).graph,pick(solve(Dict(4=>1))),row,Ref(30))==[4]
        # The local cell is correct but the other image has an extra port.
        counter=extra_paid!(x,arm,UInt8[1 0 0 1])
        reuse=only(p for p in counter.order.placements.rows if p.prior==1)
        receipt=only(r for r in counter.paid.placements if r.binding==reuse.binding)
        @test reuse.path=="reuse" && !reuse.use && reuse.ancestor==row.binding
        @test receipt.errors.predicted==0 && !receipt.equal && receipt.status=="refuted"
        @test !book.stats[X.placement_key(row.problem)].authorized
    end
end

function finite_consumers()
    endpoint_consumers()
    reciprocal_consumers()
    placement_drives()
    contact_consumers()
    placement_consumers()
    conditional_placements()
    projected_competitors()
    timed_disagreement()
    successor_consumers()
    transport_consumers()
    @testset "独立区分的单键程序只能给下一次冷算缺答补位" begin
        function setup(z=3)
            d=D.begin!(D.History(),"e0",UInt8[8 8 8 0])
            advance!(d,copy(d.frame),other)
            for (a,b,c,v) in ((1,2,2,4),(2,1,1,3))
                advance!(d,UInt8[a b c 0],other)
                advance!(d,UInt8[a b c v],arm)
            end
            advance!(d,UInt8[1 1 z 0],other)
            book=G.Memory()
            G.align!(book,d.anchor)
            (;d,book,roots=Dict("e$i"=>"e$i" for i in 2:40),k=T.OnlineKnowledge())
        end
        # Two previously equivalent one-key descriptions disagree on
        # whether this use is in their domain. Never choose by site ID.
        diverged=setup(2)
        ex=extra_paid!(diverged,arm,UInt8[1 1 2 4])
        @test only(ex.order.recursive.rows).domains.guards[2].inputs==[1,3]
        extra_paid!(diverged,other,UInt8[1 2 1 0])
        blocked=only(extra_issue(diverged,arm).recursive.rows).application
        @test isnothing(blocked.use) && only(blocked.probes).state=="diverged"
        x=setup()
        first=extra_paid!(x,arm,UInt8[1 1 3 4])
        p=only(first.order.recursive.rows)
        r=only(first.paid.recursive)
        @test p.scope.values==[3,4] && r.scope.survivor==2
        @test p.application.path=="split" && isnothing(p.application.use)
        @test r.application.status=="unanswered"
        key=X.application_key(p.problem,arm)
        g=only(x.book.stats[key].grants)
        @test g.experiment=="scope" && g.binding==p.binding
        @test g.program.body.domain==[[1]] && g.program.body.values==[4]
        @test g.program.input==[1]
        extra_paid!(x,other,UInt8[1 2 1 0])
        x=merge(x,(;book=restore(x.book)))
        cold=only(extra_issue(x,arm;mode=:no_retention).recursive.rows).application
        @test cold.path=="split" && isnothing(cold.use)
        for (value,kind) in ((3,"refuted"),(4,"supported"))
            y=(;d=deepcopy(x.d),book=restore(x.book),roots=copy(x.roots),k=T.OnlineKnowledge())
            nxt=extra_paid!(y,arm,UInt8[1 2 1 value])
            a=only(nxt.order.recursive.rows).application
            @test a.values==[3,4] && isnothing(a.cold)
            @test a.experiment=="scope" && a.use.value==4 && a.path=="reuse"
            @test a.ancestors==[p.binding] && a.use.program==g.program
            m=only(nxt.paid.recursive)
            @test m.application.status=="unknown" && m.scope.separation=="separate"
            item=y.book.stats[key]
            if kind=="refuted"
                @test item.retired==[p.binding] && isempty(item.grants)
            else
                @test only(item.grants).ancestors==[p.binding] && isempty(item.retired)
            end
        end
        push!(x.k.dependencies.invalid,p.binding)
        @test isnothing(only(extra_issue(x,arm).recursive.rows).application.use)
        for reason in (:same,:missing,:withdraw)
            z=setup()
            reason==:same && (z.roots["e7"]="e2")
            reason==:missing && delete!(z.roots,"e7")
            extra_paid!(z,arm,UInt8[1 1 3 4];withdraw=reason==:withdraw)
            @test !haskey(z.book.stats,key) || isempty(z.book.stats[key].grants)
        end
    end
    @testset "缺少通段来源时另证可见的子问题，旧票不转正" begin
        function prepared(idle=other)
            d=D.begin!(D.History(),"e0",UInt8[4 0])
            advance!(d,copy(d.frame),idle)
            for (a,v) in ((10,0),(0,8))
                advance!(d,UInt8[a 0],other)
                advance!(d,UInt8[a v],arm)
            end
            advance!(d,UInt8[10 0],other)
            book=G.Memory()
            G.align!(book,d.anchor)
            (;d,book,roots=Dict("e$i"=>"e$i" for i in 2:28),k=T.OnlineKnowledge())
        end
        x=prepared()
        start=extra_paid!(x,arm,UInt8[10 0])
        order=start.order.recursive
        sig=only(order.rows)
        paid=only(start.paid.recursive)
        @test order.basis.dropped==[1] && order.basis.status=="reconstructed"
        @test sig.scope.status=="tested" && !sig.scope.control
        @test paid.application.status=="unknown" && paid.application.separation=="unknown"
        @test paid.scope.verdict=="supported" && paid.scope.separation=="separate"
        @test !paid.scope.credit && sig.scope.values[paid.scope.survivor]==0
        @test all(z->z.program.body.restricted && length(z.program.body.domain)==1,sig.scope.programs)
        for reason in (:wrong,:unconfirmed,:different,:shared,:withdrawal)
            y=reason==:wrong ? prepared(arm) : prepared()
            reason==:unconfirmed && delete!(y.roots,"e7")
            reason==:different && delete!(y.roots,"e2")
            reason==:shared && (y.roots["e7"]="e2")
            receipt=extra_paid!(y,arm,UInt8[10 0];withdraw=reason==:withdrawal)
            r=only(receipt.paid.recursive)
            q=only(receipt.order.recursive.rows)
            @test r.application.status!="supported"
            if reason==:different
                @test receipt.order.recursive.basis.status=="unverified"
                @test isnothing(r.scope)
            elseif reason==:wrong
                @test q.scope.status=="missing" && isnothing(r.scope)
            else
                @test r.scope.verdict==(reason==:withdrawal ? "withdrawn" : "unknown")
                @test isnothing(r.scope.survivor)
            end
        end
    end
    @testset "同题部分表的采用、像外等待、反证和恢复" begin
        d=D.begin!(D.History(),"e0",UInt8[4 0])
        book=G.Memory()
        G.align!(book,d.anchor)
        x=(;d,book,roots=Dict("e$i"=>"e$i" for i in 0:40),k=T.OnlineKnowledge())
        for (a,v) in ((10,0),(0,8))
            advance!(d,UInt8[a 0],other)
            advance!(d,UInt8[a v],arm)
        end
        function turn(x,a,v)
            extra_paid!(x,other,UInt8[a 0])
            extra_paid!(x,arm,UInt8[a v])
        end
        q=turn(x,10,0)
        p=only(q.order.recursive.rows)
        s=only(q.paid.recursive)
        @test p.application.path=="new" && !p.application.control
        @test p.application.use.program.kind=="factor" && p.application.use.sources==["e2"]
        @test s.application.status=="supported" && s.application.misses==0
        key=X.application_key(p.problem,arm)
        @test only(x.book.stats[key].grants).binding==p.binding
        linked=(;d=deepcopy(d),roots=copy(x.roots),book=restore(book),k=T.OnlineKnowledge())
        linked.roots["e8"]="e4"
        veto=only(turn(linked,0,3).paid.recursive).application
        @test veto.status=="unknown" && veto.separation=="overlap" && veto.misses==1
        @test isempty(linked.book.stats[key].grants)
        @test linked.book.stats[key].status=="restricted" && linked.book.stats[key].retired==[p.binding]
        normal=merge(x,(;book=restore(book)))
        repeated=turn(normal,0,8)
        current=only(repeated.order.recursive.rows).application
        @test current.path=="reuse" && current.use.value==8 && current.cold==8
        @test current.shared==[2] && current.ancestors==[p.binding]
        @test first(current.families).retained==8
        @test only(repeated.paid.recursive).application.status=="supported"
        turn(normal,10,0)
        loss=turn(normal,0,3)
        lost=only(loss.order.recursive.rows)
        paid=only(loss.paid.recursive).application
        @test lost.application.path=="reuse" && paid.status=="refuted"
        @test paid.withdrawn==lost.binding && paid.misses==paid.cold==1
        @test isempty(normal.book.stats[key].grants)
        # The two gaps of the former vocabulary now have a joint solution.
        new=only(turn(normal,10,0).order.recursive.rows)
        @test new.application.path=="reproof" && new.application.use.program.kind=="product"
        @test new.application.use.program.input==[1,-4] && new.application.use.sources==["e10"]
        @test new.application.use.identity!=p.application.use.identity
        @test all(isempty(f.image) for f in new.application.families[1:3])
        @test isempty(new.application.ancestors)
        next=only(turn(normal,0,3).order.recursive.rows)
        @test next.application.path=="reuse" && next.application.ancestors==[new.binding]
        @test next.application.use.value==3 && next.application.use.sources==["e12"]
        third=only(turn(normal,10,0).order.recursive.rows)
        @test third.application.path=="reuse" && third.application.use.identity==new.application.use.identity
        second=only(turn(normal,0,3).order.recursive.rows)
        @test only(second.application.probes).state=="outside"
        @test second.application.path=="reproof" && second.application.use.program.kind=="relation"
        @test second.application.use.program.input==2 && isempty(second.application.ancestors)
        @test length(normal.book.stats[key].grants)==2
        again=turn(normal,10,0)
        reused=only(again.order.recursive.rows)
        @test reused.application.path=="reuse"
        @test reused.application.ancestors==[new.binding,next.binding,third.binding]
        @test only(again.paid.recursive).application.status=="supported"
        @test length(normal.book.stats[key].grants)==2
        push!(normal.k.dependencies.invalid,new.binding)
        extra_paid!(normal,other,UInt8[10 0])
        @test !haskey(normal.book.stats,key)
        restored=only(extra_issue(normal,arm).recursive.rows)
        @test restored.application.path=="new" && isempty(restored.application.ancestors)
    end
end

function composed_readers()
    @testset "从同令缺答递归计算，独立支付、撤回与重算" begin
        x=failed_reader()
        @test !hasproperty(extra_issue(x,arm;mode=:no_failure),:recursive)
        @test !hasproperty(extra_issue(x,arm;mode=:no_discovery),:recursive)
        @test !hasproperty(extra_issue(x,arm;remaining=1),:recursive)
        paid=extra_paid!(x,arm,UInt8[1 1 4 6 4 4])
        record=paid.order.recursive
        first_row=only(record.rows)
        @test first_row.sites==[6] && first_row.trial.value==4 && first_row.trial.path=="new"
        @test [f for (f,_) in first_row.trial.program.ops]==["equal_colour","select_colour"]
        @test only(record.requests).cold.counts==[(4,"2")]
        @test only(r for r in record.masks if r.excluded==[3]).result.status=="agreed"
        @test last(record.masks).result.status=="no_match"
        @test only(paid.paid.recursive).status=="supported"
        extra_paid!(x,other,UInt8[1 1 5 6 3 0])
        y=merge(x,(;book=restore(x.book)))
        @test isnothing(only(extra_issue(y,arm;mode=:no_retention).recursive.rows).trial)
        again=extra_paid!(y,arm,UInt8[1 1 5 6 3 3])
        p=only(again.order.recursive.rows)
        @test p.previous.binding==first_row.binding && p.trial.path=="reuse" && p.trial.value==5
        @test only(again.paid.recursive).status=="refuted"
        extra_paid!(y,other,UInt8[1 1 5 6 3 0])
        revised=extra_paid!(y,arm,UInt8[1 1 5 6 3 3])
        r=only(revised.order.recursive.rows)
        @test r.trial.path=="reproof" && r.trial.value==3 && r.previous.retired==p.binding
        extra_paid!(y,other,UInt8[1 1 5 6 8 0])
        reuse=extra_paid!(y,arm,UInt8[1 1 5 6 8 8])
        @test only(reuse.order.recursive.rows).trial.path=="reuse"
        @test only(reuse.paid.recursive).status=="supported"
        for cause in (:withdrawn,:overlap,:unknown)
            z=failed_reader()
            cause==:overlap && (z.roots["e10"]="e1")
            cause==:unknown && delete!(z.roots,"e2")
            test=extra_paid!(z,arm,UInt8[1 1 4 6 4 4];withdraw=cause==:withdrawn)
            @test only(test.paid.recursive).status==(cause==:withdrawn ? "withdrawn" : "unknown")
            @test !haskey(z.book.stats,X.recipe_key(first_row.problem,arm))
        end
        click=(6,2,0)
        q=only(extra_issue(failed_reader(click),click).recursive.rows)
        @test 0 in q.trial.program.sites && q.trial.value==4
    end
end

finite_consumers()
composed_readers()
secondary_readers()
prerequisites()
test_receipt()
recovery()
protected()
T.NativeActionCategory.with_backend(T.NativeActionCategory.contract()) do
    T.NativeActionCategory.begin_dispatch!()
    finite_consumers()
    composed_readers()
    secondary_readers()
    prerequisites()
    test_receipt()
    recovery()
    protected()
end
end
