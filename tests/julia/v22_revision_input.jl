module RevisionInputTests
using TddESCat, Test
const T=TddESCat

function shared()
    action=Dict("id"=>2)
    obligation=(;event="lost",initial="screen",first=(1,-1,-1),level=0,attempt=1,attribution=:unresolved,
        role=nothing,prefix=Int[],experiment_path=Int[],cursor=1)
    leader=(;question="primary",source=:relation,action,reason="test_preparation_omission",ready=true,control=false,
        subject=(:test_preparation_omission,T.action_key(action),String[],String[],nothing))
    question=T.service_question_key(:relation,(:revise_failed_trace,T.action_key(action),String[],String[],
        [(:first,obligation.first)],nothing,nothing))
    revision=(;question,source=:relation,action,reason="revise_failed_trace",ready=true,control=false,
        subject=(:revise_failed_trace,T.action_key(action),String[],String[],obligation))
    other=merge(revision,(;question="not-served",subject=(revision.subject[1:4]...,merge(obligation,(;event="unserved")))))
    cross=merge(other,(;question,action=Dict("id"=>3)))
    skip=merge(other,(;question,ready=false))
    candidates=NamedTuple[leader,cross,skip,revision,other,revision]
    served=[leader.question,revision.question]
    arbitration=(;choice=leader,candidates,served,round=1,ready=[served;other.question],blocked=String[])
    port=(;before_ref="again",query_ref="owner-port")
    task=(;action,intent=:test_preparation_omission,transitions=[(;query_refs=[port])])
    freeze(owner)=T.freeze_question_contracts(arbitration,(;action),"again",(),owner)
    contracts=freeze(task)
    (;action,revision,task,freeze,contracts,arbitration=merge(arbitration,(;contracts)))
end

@testset "共服失败修订只冻结本合同的来源" begin
    x=shared()
    @test length(x.contracts)==2
    lead,companion=x.contracts
    @test lead.queries==["owner-port"] && !hasproperty(lead,:revision_input)
    @test isempty(companion.queries) && companion.question==x.revision.question
    @test get(companion,:revision_input,nothing)=="lost"
    main=last(x.freeze(merge(x.task,(;intent=:revise_failed_trace))))
    @test main.queries==["owner-port"] && !hasproperty(main,:revision_input)
end

function recorder(directory)
    store=T.RunStore(directory)
    client=T.PublicClient(Dict{String,Any}(),T.HTTP.Client(;cookiejar=T.HTTP.CookieJar(),
        transport=T.HTTP.Transport()),nothing)
    obs=T.PublicObservation("fixture","same",[zeros(UInt8,4,4)],"NOT_FINISHED",0,1,Dict("id"=>0),[1,2],false)
    ids=["start","lost","again"]
    T.Recorder(store,client,5,3,nothing,1,25,"card",obs,"again",false,ReentrantLock(),
        Dict(ref=>i+1 for (i,ref) in enumerate(ids)),ids)
end

function frozen(rec,x)
    before=rec.before_ref
    entry=(;event=Dict("event_id"=>before,"response_blob"=>"frame"),observation=rec.observation)
    slot=T.command_id(rec.next_sequence)
    record=Dict{String,Any}("command_id"=>slot,"before_ref"=>before,"action"=>x.action,
        "question_contracts"=>x.contracts,"public_relation_task"=>x.task,"adopted_proofs"=>[])
    decision_sha256=T.write_public_decision(rec.store,slot*".json",record)
    payload=Dict{String,Any}("action"=>x.action,"event_reads"=>[before],"predicted_values"=>Dict{String,Any}())
    foreach(c->T.freeze_question_prediction!(payload,c),x.contracts)
    prediction=(;before_ref=before,payload)
    receipt=T.receipt_dispatch_inputs(record,decision_sha256,before,prediction,x.arbitration.choice)
    dispatch_scope=(;before,command=T.action_key(x.action),remaining=T.remaining_public_actions(rec),grants=())
    ticket=(;before,item=(;x.action),receipt.decision_record,decision_sha256,receipt.read_events,
        x.arbitration,dispatch_scope)
    state=(;knowledge=T.OnlineKnowledge(),relations=(restart=last(x.revision.subject),))
    (;entry,ticket,state,prediction)
end

function open_prefix()
    id=T.authority_id
    rows=[(1,0,0,0,0,8,-1,-1,1,0,0),
          (2,0,0,0,0,0,-1,-1,1,id("start"),id("board")),
          (3,id("start"),id("board"),id("command"),id("guess"),1,-1,-1,1,id("lost"),id("end")),
          (4,id("lost"),id("end"),0,0,0,-1,-1,1,id("again"),id("frame"))]
    @test T.authority_request(1,rows).reply==[1,5,3,1]
end

function regenerated(rec,index)
    agenda=T.RelationAgenda()
    observation=rec.observation
    start=(;event=Dict("event_id"=>"start","before_ref"=>nothing),observation)
    loss=T.PublicObservation("fixture","same",observation.frames,"GAME_OVER",0,1,Dict("id"=>1),[1,2],false)
    failed=(;event=Dict("event_id"=>"lost","before_ref"=>"start"),observation=loss)
    T.observe_relations!(agenda,start,failed,T.observed_effects(start,failed),nothing,NamedTuple[],nothing)
    T.begin_relation_attempt!(agenda,T.failure_retry!(agenda);observation)
    item=(;action=Dict("id"=>2),reason="uncovered",rank=(0,0))
    decision=(;ranked=[item],groups=T.public_components(last(observation.frames)))
    proposals=T.relation_experiments(agenda,observation,decision,nothing,T.relation_context(observation);
        allow_failure_revision=T.live_revision(rec,index,agenda.restart))
    primary=(;item.action,intent=:test_preparation_omission,tests=NamedTuple[],reads=String[],obligation=nothing)
    arb=T.task_arbitration(item,nothing,nothing,[primary;proposals],nothing;
        program=false,continuing_contact=false,conditional=false,object_probes=false,service=T.ServiceRound())
    contracts=T.freeze_question_contracts(arb,item,"again",(),T.relation_task_record(primary))
    @test any(c->c.reason=="test_preparation_omission",contracts)
    filter(c->c.reason=="revise_failed_trace",contracts)
end

@testset "来源去重、独立结算与声明反串" begin
    mktempdir() do directory
        rec=recorder(directory)
        x=shared()
        (;ticket,state,prediction)=frozen(rec,x)
        @test prediction.payload["event_reads"]==["again","lost"]==ticket.read_events
        @test Set(keys(prediction.payload["predicted_values"]))==Set("question-".*x.arbitration.served)
        T.freeze_question_prediction!(prediction.payload,last(x.contracts))
        @test ticket.read_events==["again","lost"]
        rights=T.revision_rights(rec,state,ticket,prediction)
        @test length(rights)==1
        right=only(rights)
        @test right.previous==right.current=="lost" && isempty(right.excluded)
        version=T.semantic_hash(["revision_input",x.revision.question,"lost"])
        @test T.authority_right(right)[3:4]==(T.authority_id(version),T.authority_id(version))
        for edit in (p->pop!(p.payload["event_reads"]),p->push!(p.payload["event_reads"],"lost"),
                     p->(p.payload["action"]=Dict("id"=>1)),
                     p->(p.payload["predicted_values"]["question-"*x.revision.question]=first(x.contracts)))
            changed=deepcopy(prediction)
            edit(changed)
            @test_throws ErrorException T.revision_rights(rec,state,ticket,changed)
        end
        @test_throws ErrorException T.revision_rights(rec,state,ticket,nothing)
        stripped=Base.structdiff(last(x.contracts),(;revision_input=nothing))
        removed=merge(x.arbitration,(;contracts=[first(x.contracts),stripped]))
        @test_throws ErrorException T.revision_rights(rec,state,merge(ticket,(;arbitration=removed)),prediction)
        @test_throws ErrorException T.revision_rights(rec,state,merge(ticket,(;read_events=["again"])),prediction)
        for change in ((;revision_input="start"),(;queries=["owner-port"]),(;question="other"))
            c=merge(last(x.contracts),change)
            forged=merge(ticket,(;arbitration=merge(x.arbitration,(;contracts=[first(x.contracts),c]))))
            @test_throws ErrorException T.revision_rights(rec,state,forged,prediction)
        end
        crossed=(;state.knowledge,relations=(restart=merge(state.relations.restart,(;event="start")),))
        @test_throws ErrorException T.revision_rights(rec,crossed,ticket,prediction)
        rec.sequence_by_event["lost"]=5
        @test_throws ErrorException T.revision_rights(rec,state,ticket,prediction)
        service=T.ServiceRound()
        event=Dict("event_id"=>"after","before_ref"=>"again","action"=>x.action,"completion"=>"confirmed")
        pay=()->T.settle_service!(service,x.arbitration,event)
        paid=pay()
        answer=only(r for r in paid.questions if r.question==x.revision.question)
        @test answer.status==:pending && answer.reason==:needs_observation && isempty(answer.queries)
        @test isempty(pay().questions)
    end
end

@testset "失效的共服修订在发令前撤销，归档恢复不得重新授权" begin
    N=T.NativeActionCategory
    mktempdir() do directory
        rec=recorder(directory)
        x=shared()
        (;entry,ticket,state,prediction)=frozen(rec,x)
        index=state.knowledge.dependencies
        restart=state.relations.restart
        @test T.live_revision(rec,index,restart)
        @test only(regenerated(rec,index)).revision_input=="lost"
        N.with_backend(N.contract()) do
            open_prefix()
            Base.ScopedValues.with(T.LIVE_AUTHORITY=>rec) do
                rights=T.revision_rights(rec,state,ticket,prediction)
                review=T.review_ticket(rec,entry,state,ticket,rights)
                @test isnothing(review.change)
                version=T.semantic_hash(["revision_input",x.revision.question,"lost"])
                @test only(review.witnesses)==(;kind=5,scope=nothing,version,count=0)
            end
        end
        push!(index.invalid,"lost")
        @test !T.live_revision(rec,index,restart)
        @test isempty(regenerated(rec,index))
        expired=only(T.revision_rights(rec,state,ticket,prediction))
        @test isnothing(expired.current) && expired.excluded==["lost"]
        N.with_backend(N.contract()) do
            open_prefix()
            Base.ScopedValues.with(T.LIVE_AUTHORITY=>rec) do
                result=T.dispatch_claimed_action!(rec,entry,state,ticket,prediction,(;execution=Dict()))
                @test result.withdrawal.cause==Dict("reason"=>"revision_input","question"=>x.revision.question,
                    "previous"=>"lost","current"=>nothing,"excluded"=>["lost"])
                @test !result.withdrawal.sent
                @test all(d->isempty(T.records(rec.store,d)),("commands","predictions","events","checks"))
                @test rec.next_sequence==5 && rec.before_ref=="again" && rec.ordinary_sent==1
            end
        end
        archived=only(T.unsent_revisions(rec))
        earlier=T.parse_json(String(T.read_blob(rec.store,archived["decision"])))
        @test_throws ErrorException T.check_revision_withdrawal(merge(archived["cause"],Dict("question"=>"primary")),earlier)
        @test_throws ErrorException T.check_revision_withdrawal(merge(archived["cause"],Dict("excluded"=>["start"])),earlier)
        @test T.recovered_right(archived)[4:end]==T.authority_right(expired)
        delete!(index.invalid,"lost")
        @test !T.live_revision(rec,index,restart)
        @test isempty(regenerated(rec,index))
        @test T.live_revision(rec,index,merge(restart,(;event="later")))
        N.with_backend(N.contract()) do
            open_prefix()
            @test T.authority_request(6,[T.recovered_right(archived)]).reply==[1,5,1]
            # A reloaded worker independently rejects the same right under a new decision.
            Base.ScopedValues.with(T.LIVE_AUTHORITY=>rec) do
                rebound=merge(expired,(;current="lost",excluded=String[]))
                key=T.action_key(x.action)
                @test_throws ErrorException T.authority_review(rec,"again","frame","another",key,key,
                    T.remaining_public_actions(rec),[rebound])
            end
        end
    end
end
end
