module PlacementAuthorityTests
using Test, TddESCat
const T=TddESCat
const X=T.ExperimentSearch
const D=T.GeneratedReads
const G=T.GeneratedRoutes
const A=(1,-1,-1)
const B=(2,-1,-1)
const records=NamedTuple[]
image(n)=UInt8[x<=n ? 7 : 4 for _ in 1:2,x in 1:8]
raster(frame)=[collect(row) for row in eachrow(frame)]
restore(x)=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(x))))

function entry(n,c,frames)
    action=G.action(c)
    id="e$n"
    event=Dict{String,Any}("event_id"=>id,"before_ref"=>"e$(n-1)","sequence"=>n+1,"action"=>action,
        "completion"=>"confirmed","response_blob"=>T.semantic_hash(raster.(frames)))
    observation=T.PublicObservation("example","scope",frames,"NOT_FINISHED",0,1,action,[1,2],false)
    (;event,observation)
end

function start()
    before=entry(0,B,[image(0)])
    d=D.begin!(D.History(),"e0",image(0))
    book=G.Memory()
    G.align!(book,d.anchor)
    (;d,book,entries=[before],trials=NamedTuple[],groups=Dict{String,Union{Nothing,String}}(),k=T.OnlineKnowledge())
end

function issue(x,c,forecast)
    (;d,k,book,groups)=x
    prior=last(x.entries)
    obs=prior.observation
    action=G.action(c)
    forecasts=D.forecasts(d,obs,d.before,[c])
    route=(;before=d.before,offer=nothing)
    capture=Ref{Any}(nothing)
    plan=X.prepare(k,d,book,obs,[c],forecasts,route,12,groups,"build";mode=:full,readers=capture)
    ar=T.task_arbitration((;action,reason="coverage"),nothing,nothing,nothing,nothing;
        program=false,conditional=false,continuing_contact=false,object_probes=false,
        open_questions=plan.offers,compatible_service_votes=true,source_routes=true)
    contracts=T.freeze_question_contracts(ar,(;action),d.before,(),nothing)
    order=X.freeze(plan,ar,contracts;readers=capture[],forecast)
    @test order.selected==c && !order.authority
    base=T.freeze_effect_task(x.trials,prior,action)
    record=Dict{String,Any}("action"=>action,"search_experiment"=>order,"generated_route"=>route,
        "adjacent_effect"=>(;forecast),"action_effect_task"=>base)
    T.bind_effect_completion!(record,prior,book,k.dependencies.invalid)
    ticket=(;decision_record=record,dispatch_scope=(;remaining=12),
        decision=(;ranked=[(;action)]),arbitration=(;ar.served,ar.ranking_ready,contracts))
    @test X.authorize(k,book,d,groups,restore(ticket),obs,d.before,action)
    context=(;entry=prior,knowledge=(;x.trials,k.dependencies),state=(;generated_routes=book))
    T.authorize_effect_completion(restore(record),context,action)
    (;order,base,task=record["action_effect_task"],forecast)
end

function receive!(x,c,n;protected=Int[],root="g$(length(x.entries))",cut=nothing,damage=false,save=false)
    i=length(x.entries)
    forecast=(;command=c,edits=[(0,n-1,j-1,4,7) for j in protected],expects_empty=isempty(protected))
    ticket=issue(x,c,forecast)
    (;d,k,book,groups)=x
    (;order,task)=ticket
    prior=last(x.entries)
    frames=[image(n)]
    damage && (first(frames)[only(protected),n]=4)
    if first(frames)==d.frame
        transient=copy(d.frame)
        transient[1,end]=3
        pushfirst!(frames,transient)
    end
    now=entry(i,c,frames)
    event=now.event["event_id"]
    groups[event]=root
    measured=X.measure(order,prior,now,groups)
    isnothing(cut) || T.invalidate_dependents!(k.dependencies,[cut isa Function ? cut(ticket) : cut])
    book.last=event
    paid=X.pay!(k,book,order,prior,now,groups,measured)
    @test X.pay!(k,book,order,prior,now,groups,measured)==paid
    pattern=T.receipt_pattern(prior,now)
    report=hasproperty(task,:completion) ?
        T.judge_completed_effect(task,order,paid,prior,now,pattern,k.dependencies.invalid) :
        T.judge_effect_relation(task,prior,now,pattern)
    sample=T.MotionExample(event,d.before,c[1],d.frame,last(frames),Int[],nothing)
    push!(x.trials,(;sample,action=now.event["action"],effects=(;pattern)))
    if save
        push!(records,(;prior=prior.event,before=raster(d.frame),now.event,frames=raster.(frames),root,
            order,forecast,task,paid,report))
    end
    D.advance!(d,T.AdjacentEffects.action_frame_diff(event,d.before,c,d.frame,frames))
    push!(x.entries,now)
    (;ticket...,paid,report)
end

function run()
    x=start()
    for (c,n) in ((A,1),(A,1),(A,2),(B,2))
        receive!(x,c,n;save=true)
    end
    first_use=receive!(x,A,3;protected=[1,2],save=true)
    initial=only(first_use.order.placements.rows)
    @test only(first_use.paid.placements).status=="supported"
    @test !hasproperty(first_use.task,:completion)
    receive!(x,B,3;save=true)
    approved=deepcopy(x)
    # GeneratedRoutes drops the preceding segment before the payment
    # of a level transition. Keep the raw observation for comparison.
    z=deepcopy(approved)
    order=issue(z,A,(;command=A,edits=[(0,3,1,4,7)],expects_empty=false)).order
    previous=last(z.entries)
    next=entry(7,A,[image(4)])
    response=T.PublicObservation("example","scope",[image(4)],"NOT_FINISHED",1,2,G.action(A),[1,2],false)
    next=merge(next,(;observation=response))
    z.groups["e7"]="g7"
    @test only(order.placements.rows).previous!==nothing
    z.book.last="e7"
    G.clear!(z.book)
    raw=X.measure(order,previous,next,z.groups)
    @test raw.boundary=="level_boundary" && only(raw.placements).status=="unknown"
    paid=X.pay!(z.k,z.book,order,previous,next,z.groups,raw)
    @test only(paid.placements)==merge(only(raw.placements),(;status="withdrawn"))
    @test only(raw.placements).status=="unknown"
    @test !haskey(z.book.stats,X.placement_key(initial.problem))
    claim=receive!(x,A,4;protected=[2],save=true)
    @test claim.order.placements.consumer.edits==[(4,4,7)]
    @test T.terminal_gap(claim.base)
    @test hasproperty(claim.task,:completion)
    first_claim=only(claim.order.placements.rows)
    @test first_claim.ancestor==initial.binding
    @test only(claim.task.relations).writes==[(3,0,4,7)]
    @test claim.report.completion.status=="supported"
    @test claim.report.completion.delta.final==claim.report.completion.image.net==1
    @test claim.report.completion.image.protected==claim.report.completion.image.added==1
    receive!(x,B,4;save=true)
    earlier=only(first_use.order.placements.programs)
    key=X.placement_key(initial.problem)
    for ref in (initial.binding,first_use.order.seal,earlier.digest,"g5")
        z=deepcopy(x)
        lost=T.invalidate_dependents!(z.k.dependencies,[ref])
        @test initial.binding in lost && first_claim.binding in lost
        denied=receive!(z,A,5;protected=[2])
        @test !hasproperty(denied.task,:completion)
        @test only(denied.paid.placements).status=="withdrawn"
        @test !haskey(z.book.stats,key)
    end
    for ref in (first_use.order.seal,earlier.digest,"g5","g7",t->t.order.seal,
                t->only(t.order.placements.programs).digest,t->t.order.placements.consumer.seal)
        z=deepcopy(approved)
        blocked=receive!(z,A,4;protected=[2],cut=ref)
        @test only(blocked.paid.placements).status=="withdrawn"
        @test blocked.report.completion.status=="withdrawn" && isnothing(blocked.report.completion.delta)
        @test !hasproperty(z.book.stats[X.REACH*"e7"],:qualified)
        if ref==earlier.digest
            receive!(z,B,4)
            proof=receive!(z,A,5;protected=[2])
            row=only(proof.order.placements.rows)
            @test row.path=="trial" && !row.use && isnothing(row.ancestor)
            @test !hasproperty(proof.task,:completion) && z.book.stats[key].binding==row.binding
            receive!(z,B,5)
            later=receive!(z,A,6;protected=[1])
            @test only(later.order.placements.rows).ancestor==row.binding
            @test later.report.completion.status=="supported" && later.report.completion.image.net==1
        end
    end
    for root in ("g5",nothing)
        z=deepcopy(approved)
        observed=receive!(z,A,4;protected=[2],root)
        @test observed.report.completion.status=="unknown" && isnothing(observed.report.completion.image)
        @test z.book.stats[key].binding==initial.binding
    end
    z=deepcopy(approved)
    failure=receive!(z,A,4;protected=[2],damage=true)
    @test failure.report.completion.status=="refuted"
    @test failure.report.completion.image.after==0 && failure.report.completion.image.held==1
    @test failure.report.completion.image.net==0 && !z.book.stats[key].authorized
    @test !hasproperty(z.book.stats[X.REACH*"e7"],:qualified)
    reuse=receive!(x,A,5;protected=[1],save=true)
    @test only(reuse.order.placements.rows).ancestor==first_claim.binding
    @test reuse.report.completion.status=="supported"
    @test reuse.report.completion.image.net==1
    @test only(reuse.task.relations).writes==[(4,1,4,7)]
end

T.NativeActionCategory.with_backend(T.NativeActionCategory.contract()) do
    @testset "实际空白任务、严格扩展、复用与旧授权撤销" begin
        run()
    end
end
if haskey(ENV,"TDDE_PLACEMENT_CASES")
    T.atomic_json(ENV["TDDE_PLACEMENT_CASES"],records)
end
end
