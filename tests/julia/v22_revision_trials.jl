module RevisionTrialTests
using TddESCat, Test
const T=TddESCat
const M=T.MotionRevisions
const D=T.GeneratedReads
const X=T.ExperimentSearch
const G=T.GeneratedRoutes
const R=T.RevisionTrials
const N=T.NativeActionCategory
const up=(1,-1,-1)
const down=(2,-1,-1)
const commands=[up,down]
const groups=Dict{String,Union{String,Nothing}}("e$i"=>"g$i" for i in 1:6)
const records=NamedTuple[]

function scene(y,bottom=false)
    grid=zeros(UInt8,16,16)
    grid[y:y+3,7:10].=2
    grid[y+3Int(bottom),7:10].=1
    grid
end
function setup(;mark=identity)
    d=D.begin!(D.History(),"e0",mark(scene(9)))
    D.advance!(d,T.AdjacentEffects.action_frame_diff("e1",d.before,up,d.frame,[mark(scene(5))]))
    D.advance!(d,T.AdjacentEffects.action_frame_diff("e2",d.before,down,d.frame,[mark(scene(9,true))]))
    book=G.Memory()
    G.align!(book,d.anchor)
    book.last=d.before
    (;book,d,k=T.OnlineKnowledge())
end
obs(frame,command)=T.PublicObservation("public","test",[frame],"NOT_FINISHED",0,1,G.action(command),[1,2,7],false)
restore(x)=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(x))))
function proposal(x;mode="full",remaining=8,offer=nothing,origins=groups,invalid=Set{String}())
    snap=(;permissions=(;mode),protection=(;remaining,))
    R.proposal(x.book,x.d,commands,(;offer),origins,snap,invalid)
end
function arbitration(before,questions,primary,requested;generated=())
    service=T.ServiceRound()
    push!(service.remaining,requested)
    service.number=2
    ar=T.task_arbitration((;action=G.action(primary),reason="coverage"),nothing,nothing,nothing,nothing;
        program=false,conditional=false,continuing_contact=false,object_probes=false,
        generated_offers=generated,open_questions=questions,
        compatible_service_votes=true,source_routes=true,service)
    contracts=T.freeze_question_contracts(ar,(;action=ar.choice.action),before,(),nothing)
    (;ar,contracts)
end

function competition()
    x=setup()
    (;book,d,k)=x
    before=d.before
    preview=proposal(x)
    @test preview.trial.command==up && preview.trial.guaranteed>0 && preview.trial.kind=="assignment"
    @test preview.trial.sources==["e1","e2"] && isempty(preview.trial.forecast)
    @test isnothing(proposal(x;remaining=1)) && isnothing(proposal(x;offer=(;kind="prepare")))
    @test isnothing(proposal(x;offer=(;kind="continue"))) && isnothing(proposal(x;invalid=Set(["e1"])))
    for mode in ("no_retention","no_discovery","shadow")
        @test isnothing(proposal(x;mode))
    end
    for origins in (Dict(),Dict("e1"=>"shared","e2"=>"shared"))
        result=proposal(x;origins)
        @test isnothing(result) || isnothing(result.trial)
    end
    for cause in [preview.trial.id,preview.trial.binding,preview.trial.problem,"g1"]
        result=proposal(x;invalid=Set([cause]))
        @test isnothing(result) || isnothing(result.trial) || result.trial.id!=preview.trial.id
    end
    ballot=R.ballot(before,preview.trial)
    @test_throws ErrorException arbitration(before,(merge(ballot,(;whole_probe=ballot.revision_probe)),),
        down,ballot.revision_probe.question)
    plan=(;before,revision_preview=preview)
    for primary in (up,down)
        question=T.service_question_key(:base,("coverage",primary))
        (;ar,contracts)=arbitration(before,(ballot,),primary,question)
        frozen=R.freeze(plan,ar,contracts)
        @test !frozen.admission.ranked && !frozen.admission.changed && !frozen.admission.changed_question
        @test frozen.admission.served==frozen.admission.companion==(primary==up)
        @test isnothing(frozen.model)==(primary!=up)
        before_obs=obs(d.frame,down)
        order=(;before,selected=primary,reads=D.source_ids(d),authority=false,
            protection=(;image=G.route_image(before_obs)),revision=frozen)
        R.authorize(plan,order,(;ar.ranking_ready,ar.served,contracts))
        payment=R.payment(order,"e3",d.frame,obs(scene(5),primary),groups,"continuous")
        @test payment.trial.status==(primary==up ? "distinguished" : "not_issued")
        @test isnothing(payment.trial.observation)==(primary!=up)
        @test_throws ErrorException R.freeze((;before),ar,contracts)
        push!(records,(;order,payment,ar,contracts))
    end
    @test isempty(book.stats) && isempty(k.dependencies.owners)
end

function full_loop()
    x=setup()
    (;book,d,k)=x
    current=obs(d.frame,down)
    forecasts=D.forecasts(d,current,d.before,commands)
    route=G.prepare(book,current,d.before,commands,forecasts,(),8;
        assess_value=true,review_sources=true,observations=d.samples)
    readers=Ref{Any}(nothing)
    plan=X.prepare(k,d,book,current,commands,forecasts,route,8,groups,"build";mode=:full,readers)
    preview=plan.revision_preview
    @test preview==proposal(x)
    selected=preview.trial.command
    ballot=R.ballot(d.before,preview.trial)
    questions=(plan.offers...,ballot)
    if hasproperty(plan,:whole_trial)
        questions=(questions...,T.RecursiveWholes.ballot(d.before,plan.whole_trial))
    end
    (;ar,contracts)=arbitration(d.before,questions,down,ballot.revision_probe.question;generated=route.offers)
    @test T.action_key(ar.choice.action)==selected
    order=X.freeze(plan,ar,contracts;readers=readers[])
    @test !hasproperty(order,:revision_preview) && !order.authority
    @test order.revision.admission.ranked && order.revision.admission.served && !order.revision.admission.companion
    @test_throws ErrorException R.freeze(plan,ar,())
    @test X.checked(restore(order))
    record=Dict{String,Any}("search_experiment"=>order,"generated_route"=>G.freeze(route,ar;
        lookup=extra->D.forecasts(d,current,d.before,extra)))
    ticket=(;decision_record=record,dispatch_scope=(;remaining=8),
        decision=(;ranked=[(;action=G.action(c)) for c in commands]),arbitration=(;ar.served,ar.ranking_ready,contracts))
    @test X.authorize(k,book,d,groups,ticket,current,d.before,ar.choice.action)
    damaged=deepcopy(order)
    empty!(damaged.revision.trial.sources)
    @test_throws ErrorException X.checked(damaged)
    @test_throws ErrorException R.authorize(plan,damaged,ticket.arbitration)
    entry=(;observation=current,event=Dict("event_id"=>d.before))
    after=obs(scene(5),selected)
    event="e3"
    result=(;observation=after,event=Dict("before_ref"=>d.before,"event_id"=>event,
            "action"=>after.action,"completion"=>"confirmed"))
    G.settle!(book,record["generated_route"],entry,result)
    measured=X.measure(order,entry,result,groups)
    @test measured.revision.trial.status=="distinguished"
    comparison=measured.revision.trial.observation.comparison
    @test comparison.matched==[2,3] && comparison.known==[1,2,3] &&
        comparison.classes==2 && comparison.excluded_classes==comparison.excluded==1
    @test X.measure(restore(order),entry,result,groups)==measured
    for source in ("g1",nothing)
        @test X.measure(order,entry,result,merge(groups,Dict(event=>source))).revision.trial.status=="unknown"
    end
    @test R.payment(order,event,d.frame,after,groups,"isolated").trial.status=="unknown"
    @test R.allowed(order,measured.revision,Set(["g1"])).trial.status=="withdrawn"
    @test R.allowed(order,measured.revision,Set([order.revision.trial.evidence])).trial.status=="withdrawn"
    paid=X.pay!(k,book,order,entry,result,groups,measured)
    @test X.pay!(k,book,order,entry,result,groups,measured)==paid
    @test_throws ErrorException X.pay!(k,book,order,entry,result,groups,merge(measured,(;event="e4")))
    question=only(c for c in contracts if hasproperty(c,:revision_probe))
    @test T.question_result(question,nothing,(;search_experiment=paid);event)==(:resolved,:revision_measured)
    @test_throws ErrorException T.question_result(question,nothing,(;search_experiment=paid);event="e4")
    evidence=book.stats[order.revision.trial.key]
    @test R.live(evidence,k.dependencies.invalid)
    T.invalidate_dependents!(k.dependencies,["g2"])
    @test evidence.grant in k.dependencies.invalid
    push!(records,(;order,payment=paid.revision,ar,contracts))
end

function image_at(t)
    frame=zeros(UInt8,14,16)
    frame[5:6,t+2:t+3].=iseven(t) ? [1 2] : [2 1]
    frame[1,1:div(2t,3)].=3
    frame
end

function image_loop()
    d=D.begin!(D.History(),"e0",image_at(0))
    advance(t)=D.advance!(d,T.AdjacentEffects.action_frame_diff("e$t",d.before,up,d.frame,[image_at(t)]))
    for t in 1:4
        advance(t)
    end
    origins=Dict{String,Union{String,Nothing}}("e$i"=>"g$i" for i in 1:8)
    origins["e2"]=origins["e1"]
    book=G.Memory()
    G.align!(book,d.anchor)
    book.last=d.before
    k=T.OnlineKnowledge()
    x=(;d,book,k)
    before=obs(d.frame,up)
    forecasts=D.forecasts(d,before,d.before,commands)
    route=G.prepare(book,before,d.before,commands,forecasts,(),8;
        assess_value=true,review_sources=true,observations=d.samples)
    readers=Ref{Any}(nothing)
    plan=X.prepare(k,d,book,before,commands,forecasts,route,8,origins,"build";mode=:full,readers)
    @test isnothing(plan.revision_preview.trial)
    @test length(plan.revision_preview.predictions)==1
    questions=plan.offers
    if hasproperty(plan,:whole_trial)
        questions=(questions...,T.RecursiveWholes.ballot(d.before,plan.whole_trial))
    end
    requested=T.service_question_key(:base,("coverage",up))
    (;ar,contracts)=arbitration(d.before,questions,up,requested;generated=route.offers)
    order=X.freeze(plan,ar,contracts;readers=readers[])
    @test X.checked(restore(order)) && isnothing(order.revision.admission)
    prediction=order.revision.prediction
    @test prediction.stage=="new" && length(prediction.forecast)==5 && prediction.command==up
    record=Dict{String,Any}("search_experiment"=>order,"generated_route"=>G.freeze(route,ar;
        lookup=extra->D.forecasts(d,before,d.before,extra)))
    ticket=(;decision_record=record,dispatch_scope=(;remaining=8),
        decision=(;ranked=[(;action=G.action(c)) for c in commands]),arbitration=(;ar.served,ar.ranking_ready,contracts))
    @test X.authorize(k,book,d,origins,ticket,before,d.before,ar.choice.action)
    entry=(;observation=before,event=Dict("event_id"=>d.before))
    after=obs(image_at(5),up)
    event="e5"
    result=(;observation=after,event=Dict("before_ref"=>d.before,"event_id"=>event,
        "action"=>after.action,"completion"=>"confirmed"))
    for ref in ("e1","e4")
        missing=merge(origins,Dict(ref=>nothing))
        preview=proposal(x;origins=missing)
        latent=R.issue((;revision_preview=preview),up,nothing)
        @test latent.prediction.stage=="observation" && isnothing(latent.prediction.parent)
        @test !hasproperty(latent.prediction,:member_checks)
        pending=merge(order,(;revision=latent))
        value=R.payment(pending,event,d.frame,after,missing,"continuous")
        @test value.prediction.correct && value.prediction.status==value.prediction.separation=="unknown"
        R.retain!(k.dependencies,book,pending,(;event,selected=up,revision=value))
        @test !haskey(book.stats,prediction.key)
        forged=merge(value,(;prediction=merge(value.prediction,(;status="supported",separation="separate"))))
        @test_throws ErrorException R.retain!(k.dependencies,book,pending,(;event,selected=up,revision=forged))
    end
    for duplicate in ("g1","g3","g4",nothing)
        group=merge(origins,Dict(event=>duplicate))
        repeated=X.measure(order,entry,result,group).revision
        @test repeated.prediction.correct && repeated.prediction.status=="unknown"
        R.retain!(k.dependencies,book,order,(;event,selected=up,revision=repeated))
        @test !haskey(book.stats,prediction.key)
    end
    G.settle!(book,record["generated_route"],entry,result)
    observed=X.measure(order,entry,result,origins)
    @test observed.revision.prediction.status=="supported" && observed.revision.prediction.roots==3
    check=only(prediction.member_checks)
    score=only(observed.revision.prediction.member_checks)
    @test check.call.refinement.events==["e1","e2","e3","e4"]
    @test score.seal==check.seal && score.refined.positions && !score.refined.authority
    @test isnothing(score.refined.conditional) && score.refined.known
    detached=merge(prediction,(;member_checks=[merge(check,(;seal="lost"))]))
    @test_throws ErrorException R.settle_parts(detached,observed.revision.prediction.diagnosis)
    @test !hasproperty(R.payment(order,event,d.frame,after,origins,"boundary").prediction,:member_checks)
    changed=only(observed.revision.prediction.relations)
    @test changed.same && !changed.authority && changed.join.step==(1,0) && changed.event=="e5"
    @test changed.split.separate==[(1,2)] && only(changed.join.blocks).solutions==[[1]]
    @test !hasproperty(R.payment(order,event,d.frame,after,origins,"boundary").prediction,:relations)
    @test X.measure(restore(order),entry,result,origins)==observed
    paid=X.pay!(k,book,order,entry,result,origins,observed)
    @test X.pay!(k,book,order,entry,result,origins,observed)==paid
    approved=book.stats[prediction.key]
    @test R.live(approved,k.dependencies.invalid)
    for ref in only(prediction.witnesses).refs
        @test R.allowed(order,paid.revision,Set([ref])).prediction.status=="withdrawn"
    end
    push!(records,(;order,payment=paid.revision,ar,contracts))
    for t in 5:7
        advance(t)
    end
    book.last=d.before
    reused=only(proposal(x;origins).predictions)
    @test reused.stage=="reused" && reused.parent==approved.grant
    latent=only(proposal(x;origins=merge(origins,Dict("e6"=>nothing))).predictions)
    @test latent.stage=="observation" && isnothing(latent.parent)
    T.invalidate_dependents!(k.dependencies,[first(only(prediction.witnesses).refs)])
    @test !R.live(approved,k.dependencies.invalid)
end

function alternatives()
    x=setup()
    (;k,d,book)=x
    function model(id,source,edits;ref=id*"/implementation")
        composition=(;status="defined",sources=[source],ref,forecast=edits)
        (;id,predictions=[(;command=up,composition)])
    end
    fixture(edits)=(;version=2,control=false,models=[model("a","e1",edits),model("b","e2",edits)])
    edits=[(0,0,0,0,4)]
    call=M.commitment(fixture(edits),up)
    @test length(call.proof_paths)==length(call.witnesses)==2
    call=merge(call,(;witnesses=[merge(w,(;refs=[w.id*"/members",w.id*"/path"])) for w in call.witnesses]))
    @test isnothing(R.bind(book,d,groups,Set(["a/members","b/path"]),call,up,"prediction","full"))
    @test !isnothing(R.bind(book,d,groups,Set(["a/members","a/path"]),call,up,"prediction","full"))
    @test isnothing(M.commitment((;version=2,control=false,models=[model("a","e1",edits),
        model("b","e2",NTuple{5,Int}[])]),up))
    use=R.bind(book,d,groups,Set(),call,up,"prediction","full")
    revision=(;version=2,seal="signed-plan",prediction=use,trial=nothing,admission=nothing,model=nothing)
    order=(;revision,authority=false,selected=up,before=d.before,seal="signed-order",
        protection=(;image=use.prior),reads=D.source_ids(d))
    after=copy(d.frame)
    after[1,1:2].=[2,5]
    failure=R.payment(order,"e3",d.frame,obs(after,up),groups,"continuous")
    @test failure.prediction.status=="refuted"
    @test failure.prediction.missed==[2] && failure.prediction.wrong==[1]
    extra=R.payment(order,"e3",d.frame,obs(d.frame,up),groups,"continuous")
    @test extra.prediction.extra==[1]
    @test R.allowed(order,failure,Set(["a"])).prediction.status=="refuted"
    @test R.allowed(order,failure,Set(["a","e2"])).prediction.status=="withdrawn"
    @test_throws ErrorException R.endpoints(d.frame,[edits;edits])
    @test_throws ErrorException R.endpoints(d.frame,[(1,0,0,0,4)])
    @test_throws ErrorException R.endpoints(d.frame,[(0,0,0,1,4)])
    paid=(;event="e3",selected=up,revision=extra)
    R.retain!(k.dependencies,book,order,paid)
    @test_throws ErrorException R.retain!(k.dependencies,book,order,paid)
    previous=book.stats[use.key]
    D.advance!(d,T.AdjacentEffects.action_frame_diff("e3","e2",up,d.frame,[d.frame]))
    book.last=d.before
    function predicted(edits;mode="full",ref="rebuilt",id="a")
        support=model(id,"e3",edits;ref)
        c=M.commitment((;version=2,control=false,models=[support]),up)
        R.bind(book,d,groups,k.dependencies.invalid,c,up,"prediction",mode)
    end
    @test isnothing(predicted(edits))
    @test predicted(edits;mode="no_failure").stage=="new"
    @test predicted(NTuple{5,Int}[];id="unrelated").stage=="new"
    T.invalidate_dependents!(k.dependencies,["a/implementation"])
    @test predicted(NTuple{5,Int}[]).stage=="new"
    repaired=predicted(NTuple{5,Int}[];id="b")
    @test repaired.key==use.key && repaired.stage=="revised" && repaired.parent==previous.grant
    empty_order=merge(order,(;before=d.before,revision=merge(revision,(;prediction=repaired)),reads=D.source_ids(d)))
    exact=R.payment(empty_order,"e4",d.frame,obs(d.frame,up),groups,"continuous")
    @test exact.prediction.status=="supported" && exact.prediction.correct
    D.advance!(d,T.AdjacentEffects.action_frame_diff("e4","e3",up,d.frame,[d.frame]))
    book.last=d.before
    @test predicted(edits;id="b").stage=="retested"
    R.retain!(k.dependencies,book,empty_order,(;event="e4",selected=up,revision=exact))
    replacement=book.stats[use.key]
    @test previous.grant in replacement.required
    @test previous.grant ∉ k.dependencies.invalid
    @test replacement.grant ∉ k.dependencies.invalid
    T.invalidate_dependents!(k.dependencies,["b/path"])
    @test previous.grant in k.dependencies.invalid
    @test replacement.grant in k.dependencies.invalid
    @test isnothing(predicted(edits;ref="a/implementation"))
    @test predicted(edits).stage=="new"
end

@testset "未知不排除、越域不结算、已定义异答逐类比较" begin
    trial=(;kind="moves",guaranteed=1)
    guard=(;alternatives=[(;answer=i) for i in (1,2,nothing,2)])
    p=(;purpose="moves",guaranteed=1,guard)
    seen=R.compare_alternatives(trial,p,(;actual=(2,1)))
    @test seen.matched==[2,4] && seen.unknown==1 && seen.known==[1,2,4]
    @test seen.excluded==seen.excluded_classes==1
    @test isnothing(R.compare_alternatives(trial,p,(;actual=nothing)).excluded)
    @test_throws ErrorException R.compare_alternatives(merge(trial,(;guaranteed=2)),p,(;actual=M.ZERO))
    trial=(;kind="displacement",guaranteed=1)
    p=(;purpose=trial.kind,guaranteed=1,motion=merge(guard,(;steps=[(0,2),(0,3)])))
    stop=R.compare_alternatives(trial,p,(;actual=M.ZERO))
    @test stop.domain=="stationary" && isnothing(stop.excluded)
    fresh=R.compare_alternatives(trial,p,(;actual=(2,0)))
    @test isempty(fresh.matched) && fresh.excluded==3 && fresh.excluded_classes==2
    trial=(;kind="assignment",guaranteed=1)
    p=(;purpose=trial.kind,guaranteed=1,nominal=(0,1),assignment=(;permits=["repeat","identity"]))
    moved=R.compare_alternatives(trial,p,(;actual=(2,1)))
    @test moved.domain=="motion_changed" && isnothing(moved.excluded)
end

@testset "主动修订、伴随服务及未选区分" begin
    competition()
end
N.with_backend(N.contract()) do
    @testset "同轮撤票、恢复、冻结与唯一独立结算" begin
        full_loop()
    end
    @testset "同答模型分路登记、撤去末证与整幅误差" begin
        alternatives()
    end
    @testset "整幅合成的来源独立、异源再用与保留观察" begin
        image_loop()
    end
end
@testset "观察只归入已服务的同一订单，跨窗桥恢复不能从别处借用" begin
    mark(f)=(f[1,[1,3]].=6; f)
    x=setup(;mark)
    d=x.d
    preview=proposal(x)
    trial=preview.trial
    b=R.ballot(d.before,trial)
    (;ar,contracts)=arbitration(d.before,(b,),up,b.revision_probe.question)
    plan=(;before=d.before,revision_preview=preview)
    frozen=R.freeze(plan,ar,contracts)
    order=(;before=d.before,selected=up,reads=D.source_ids(d),authority=false,
        protection=(;image=G.route_image(obs(d.frame,down))),revision=frozen)
    R.authorize(plan,order,(;ar.ranking_ready,ar.served,contracts))
    middle=copy(d.frame)
    middle[1,2]=6
    final=mark(scene(5))
    final[1,2]=7
    receipt=R.payment(order,"e3",d.frame,(;frames=[middle,final]),groups,"continuous")
    @test receipt.trial.status=="distinguished"
    info=receipt.trial.observation
    @test info.bridges==2 && info.recovery.version==2 && !info.recovery.control
    @test info.relation.same && info.relation.split.separate==[(1,2)] && !info.relation.authority
    @test info.relation.join.step==(0,-4) && info.relation.parts==[(0,-7),(0,-3)]
    @test all(e->!e.restored && e.unrestored==[2] && e.phases==[1],info.recovery.episodes)
    @test isnothing(R.payment(order,"e3",d.frame,(;frames=[middle,final]),groups,"boundary").trial.observation)
    push!(records,(;order,payment=receipt,ar,contracts))
end
if haskey(ENV,"TDDE_REVISION_CASES")
    T.atomic_json(ENV["TDDE_REVISION_CASES"],records)
end
end
