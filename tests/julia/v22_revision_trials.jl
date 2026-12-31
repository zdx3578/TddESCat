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
function setup()
    d=D.begin!(D.History(),"e0",scene(9))
    D.advance!(d,T.AdjacentEffects.action_frame_diff("e1",d.before,up,d.frame,[scene(5)]))
    D.advance!(d,T.AdjacentEffects.action_frame_diff("e2",d.before,down,d.frame,[scene(9,true)]))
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
    function predicted(edits;mode="full",ref="rebuilt")
        support=model("a","e3",edits;ref)
        c=M.commitment((;version=2,control=false,models=[support]),up)
        R.bind(book,d,groups,k.dependencies.invalid,c,up,"prediction",mode)
    end
    @test isnothing(predicted(edits))
    @test predicted(edits;mode="no_failure").stage=="new"
    repaired=predicted(NTuple{5,Int}[])
    @test repaired.stage=="revised" && repaired.parent==previous.grant
    empty_order=merge(order,(;before=d.before,revision=merge(revision,(;prediction=repaired)),reads=D.source_ids(d)))
    exact=R.payment(empty_order,"e4",d.frame,obs(d.frame,up),groups,"continuous")
    @test exact.prediction.status=="supported" && exact.prediction.correct
    D.advance!(d,T.AdjacentEffects.action_frame_diff("e4","e3",up,d.frame,[d.frame]))
    book.last=d.before
    @test predicted(edits).stage=="retested"
    R.retain!(k.dependencies,book,empty_order,(;event="e4",selected=up,revision=exact))
    replacement=book.stats[use.key]
    @test previous.grant in replacement.required
    T.invalidate_dependents!(k.dependencies,["a/implementation"])
    @test previous.grant ∉ k.dependencies.invalid
    @test replacement.grant ∉ k.dependencies.invalid
    T.invalidate_dependents!(k.dependencies,["b/path"])
    @test previous.grant in k.dependencies.invalid
    @test replacement.grant in k.dependencies.invalid
    @test isnothing(predicted(edits;ref="a/implementation"))
    @test predicted(edits).stage=="new"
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
end
if haskey(ENV,"TDDE_REVISION_CASES")
    T.atomic_json(ENV["TDDE_REVISION_CASES"],records)
end
end
