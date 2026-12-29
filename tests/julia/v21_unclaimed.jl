using Test,TddESCat

@testset "联合窗口、既有读者、首个问题、独立后继与逐根撤证" begin
    T=TddESCat
    function obs(frames)
        return (;frames,game_id="reading",levels_completed=0,available_actions=[1,2])
    end
    function reading(n)
        Dict{String,Any}("event_id"=>"e$n","before_ref"=>"e$(n-1)","sequence"=>n,
            "completion"=>"confirmed","action"=>Dict("id"=>1),"response_blob"=>"B$n")
    end
    left=[0 0 2; 4 1 0]
    mid=[1 0 2; 4 1 0]
    right=[0 2 2; 4 1 0]
    before,after=obs([left]),obs([mid,right])
    pattern=(boundary=:continuous,windows=[T.receipt_window(left,mid,:aligned),T.receipt_window(mid,right,:aligned)])
    event=reading(2)
    prior=(event="e2",action=event["action"],id="old",window="final",points=[(1,0)])
    op=(status="forecast",parts=[(writes=[(0,1,4,3)],)])
    open=T.unclaimed_observations(before,after,event,pattern,[prior],[(1,0)],String[],op)
    @test open.reused==["old"]
    @test Set(r.spec.kind for r in open.rows)==Set(["reversal","held"])
    @test isempty(open.unknown)
    @test all(r->r.answer!=r.rival,open.rows)
    @test length(T.unclaimed_observations(before,after,event,pattern,(),[(1,0)],String[],nothing).rows)==2
    boundary=T.unclaimed_observations(before,after,event,(;pattern...,boundary=:reset),(),[],String[],nothing)
    @test isempty(boundary.rows) && boundary.unknown==["missing_successor"]
    @test_throws ErrorException T.unclaimed_observations(before,after,event,pattern,[(;prior...,event="late")],
        [(1,0)],String[],nothing)
    bank=T.OnlineKnowledge()
    reversal=only(r for r in open.rows if r.spec.kind=="reversal")
    facts=T.publish_observations!(bank,before,event,"g2",[reversal],())
    @test T.publish_observations!(bank,before,event,"g2",[reversal],())==facts
    @test_throws ErrorException T.publish_observations!(bank,before,event,"g2",[(;reversal...,answer=0)],())
    pending=T.pending_observations(bank.dependencies,before,"e3")
    @test isempty(T.pending_observations(bank.dependencies,obs([mid]),"e3"))
    @test isempty(T.pending_observations(bank.dependencies,(;before...,levels_completed=1),"e3"))
    @test only(pending).events==["e2"]
    item=(;action=event["action"],reason="ordinary",forecasts=NamedTuple[])
    questions=T.open_effect_questions((;ranked=[item]),Dict();observation_readers=pending)
    @test only(questions).reason=="test_unclaimed_observation"
    service=T.ServiceRound()
    arb=T.task_arbitration(item,nothing,nothing,nothing,nothing;program=false,
        continuing_contact=false,conditional=false,object_probes=false,open_questions=questions,service)
    contracts=T.freeze_question_contracts(arb,item,"e3",(),nothing)
    probe=only(c for c in contracts if hasproperty(c,:observation_probe))
    @test isempty(probe.queries) && probe.observation_probe==only(pending)
    @test_throws ErrorException T.freeze_question_contracts(arb,item,"wrong",(),nothing)
    later=reading(4)
    receipt=Ref{Any}()
    @testset "同一条实发命令独立读取待轮换观察，不追授票或权限" begin
        root=arb.baseline.question
        service=T.ServiceRound(2,Set([root]),Dict(),Set())
        select(companions;tasks=questions)=T.task_arbitration(item,nothing,nothing,nothing,nothing;
            program=false,continuing_contact=false,conditional=false,object_probes=false,open_questions=tasks,
            compatible_service_votes=true,service,share_observations=companions)
        earlier=select(false)
        shared=select(true)
        other=probe.question
        @test earlier.choice==shared.choice && shared.choice.question==root
        @test shared.ranking_ready==earlier.ranking_ready==[root]
        @test earlier.service_vote_counts==shared.service_vote_counts
        @test other ∉ earlier.served && shared.observation_companions==[other]
        @test Set(shared.served)==Set([root,other]) && Set(shared.ready)==Set(shared.served)
        @test isempty(shared.control_offers) && isnothing(shared.control_use)
        inventory=T.dispatch_inventory(shared,"e3",item.action)
        @test count(==(:companion),inventory.decisions)==1
        @test count(==(:selected),inventory.decisions)==1
        companion=T.freeze_question_contracts(shared,item,"e3",(),nothing)
        r=only(T.read_observation_probes(companion,nothing,before,after,later,pattern,String[]))
        @test r.question==other && r.status=="supported" && r.event=="e4"
        receipt[]=T.parse_json(T.JSON.json((unclaimed_version=3,question_contracts=companion,task_arbitration=(;
            shared.candidates,shared.ranking_ready,shared.choice,shared.served,shared.observation_companions))))
        @test service.number==2 && service.remaining==Set([root])
        different=T.observation_offers([merge(only(pending),(;action=Dict("id"=>2)))])
        @test isempty(select(true;tasks=different).observation_companions)
        @test_throws ErrorException select(true;tasks=[questions;questions])
    end
    answers=T.read_observation_probes(contracts,nothing,before,after,later,pattern,String[])
    @test only(answers).answer==1 && only(answers).status=="supported"
    @test T.question_result(probe,Dict(),(observation_readings=answers,);event="e4")==(:resolved,:observed_distinction)
    @test_throws ErrorException T.question_result(probe,Dict(),(observation_readings=answers,);event="e5")
    missing=T.read_observation_probes(contracts,nothing,before,obs([left]),later,
        (boundary=:reset,windows=[]),String[])
    @test T.question_result(probe,Dict(),(observation_readings=missing,);event="e4")==(:pending,:unread_observation)
    check=Dict("public_relation_feedback"=>nothing,"coverage"=>Dict("confirmation_group"=>"g4"))
    result=T.close_observations!(bank,before,after,later,(;pattern,residual=T.Pixel[],alternatives=String[]),
        answers,Dict(),check)
    @test only(result.answers).outside && length(result.fresh)==1
    recorded=T.parse_json(T.JSON.json((coverage=check["coverage"],unclaimed=result)))
    function recover(d,record=recorded)
        counts=Dict{String,Int}()
        T.check_observation_record!(bank.dependencies,before,later,d,record,Set{String}(),counts)
        return counts
    end
    @test recover(receipt[])==Dict("observation-question/"*reversal.scope=>1)
    for key in ("observation_companions","served")
        bad=deepcopy(receipt[])
        empty!(bad["task_arbitration"][key])
        @test_throws ErrorException recover(bad)
    end
    bad=deepcopy(receipt[])
    empty!(bad["question_contracts"])
    @test_throws ErrorException recover(bad)
    stale=deepcopy(recorded)
    push!(stale["unclaimed"]["answers"],only(stale["unclaimed"]["answers"]))
    @test_throws ErrorException recover(receipt[],stale)
    next=only(T.pending_observations(bank.dependencies,before,"e5"))
    @test next.mode=="subsequent" && isempty(T.observation_offers([next]))
    ticket=T.receipt_dispatch_inputs(Dict("observation_forecast"=>next,"unclaimed_version"=>1),"digest","e5",nothing,
        (;item.action,source=:base,question="ordinary",control=false))
    @test ticket.decision_record["observation_forecast"]==next && ticket.decision_record["unclaimed_version"]==1
    restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(bank.dependencies))))
    @test only(T.pending_observations(restored,before,"e5"))==next
    T.invalidate_dependents!(restored,["e2"])
    @test only(T.pending_observations(restored,before,"e5")).events==["e4"]
    T.invalidate_dependents!(restored,["e4"])
    @test isempty(T.pending_observations(restored,before,"e5"))
    @test only(T.pending_observations(bank.dependencies,before,"e5"))==next
    short=(boundary=:continuous,windows=[T.receipt_window(left,mid,:aligned)])
    @test isnothing(T.observation_answer(reversal.spec,before,obs([mid]),short,String[]))
    rival=only(r for r in open.rows if r.spec.kind=="held")
    T.publish_observations!(bank,before,later,"g4",[rival],())
    shared=T.pending_observations(bank.dependencies,before,"e5")
    @test length(shared)==2 && last(shared)==next && length(T.observation_offers(shared))==1
    @test length(T.read_observation_probes((),shared,before,after,reading(6),pattern,String[]))==2
    @testset "一张票，多项独立预报，逐个核验与撤证" begin
        extra=only(r for r in T.unclaimed_observations(before,after,event,pattern,(),[(1,0)],String[],nothing).rows
            if r.spec.kind=="change")
        mixed=deepcopy(bank)
        T.publish_observations!(mixed,before,event,"g2",[extra],())
        bindings=Dict{NTuple{3,Int},Vector{NamedTuple}}()
        ranked=T.pending_observations(mixed.dependencies,before,"e5";services=bindings,rebind=true)
        @test length(ranked)==2 && length(T.observation_offers(ranked))==1
        @test ranked==T.pending_observations(mixed.dependencies,before,"e5";rebind=true)
        active=(observation_probe=first(ranked),question="q")
        passive=T.served_observations(mixed.dependencies,before,item.action,"e5",[active],bindings;rebind=true)
        @test getproperty.(passive,:mode)==["repeat","subsequent"]
        @test Set(r.scope for r in passive)==setdiff(Set([reversal.scope,extra.scope,rival.scope]),[first(ranked).scope])
        @test isempty(T.served_observations(mixed.dependencies,before,Dict("id"=>2),"e5",(),bindings))
        @test_throws ErrorException T.served_observations(mixed.dependencies,before,item.action,"e7",(),bindings)
        function check_services(rows;version=1)
            record=Dict{String,Any}("unclaimed_version"=>4,"observation_service_version"=>version,"observation_forecast"=>rows)
            T.check_observation_services(mixed.dependencies,record,[active],item.action,"e5")
        end
        @test isnothing(check_services(passive))
        @test_throws ErrorException check_services(passive;version=0)
        @test_throws ErrorException check_services(nothing)
        @test_throws ErrorException check_services([merge(first(passive),(spec=last(passive).spec,))])
        @test_throws ErrorException check_services([passive;first(passive)])
        @test_throws ErrorException check_services([first(ranked)])
        @test_throws ErrorException check_services(reverse(passive))
        @test_throws ErrorException check_services([merge(first(passive),(events=["foreign"],))])
        paid=T.read_observation_probes([active],passive,before,after,reading(6),pattern,String[])
        @test getproperty.(paid,:question)==["q",nothing,nothing] && all(r->r.status=="supported",paid)
        @test length(Set(r.scope for r in paid))==3
        coverage=Dict("confirmation_group"=>"g6")
        issued=Dict("public_relation_feedback"=>nothing,"coverage"=>coverage)
        settled=T.close_observations!(mixed,before,after,reading(6),(;pattern,residual=T.Pixel[],alternatives=String[]),
            paid,Dict("unclaimed_version"=>4),issued)
        candidate=(;active...,action=item.action,ready=true,control=false,source="effect_discrimination",reason="test_unclaimed_observation")
        ticket=T.parse_json(T.JSON.json((unclaimed_version=4,observation_service_version=1,observation_forecast=passive,
            question_contracts=[(;active...,action=item.action,queries=[])],task_arbitration=(candidates=[candidate],
            ranking_ready=["q"],choice=(question="q",),served=["q"],observation_companions=[]))))
        payment=T.parse_json(T.JSON.json((;coverage,unclaimed=settled)))
        recover6(d,r)=T.check_observation_record!(mixed.dependencies,before,reading(6),d,r,Set{String}(),Dict{String,Int}())
        @test recover6(ticket,payment)===true
        @test_throws ErrorException recover6(merge(ticket,Dict("observation_service_version"=>0)),payment)
        @test_throws ErrorException recover6(merge(ticket,Dict("isolated_probe"=>Dict())),payment)
        omitted=deepcopy(ticket)
        pop!(omitted["observation_forecast"])
        @test_throws ErrorException recover6(omitted,payment)
        push!(mixed.dependencies.invalid,first(first(passive).facts))
        @test_throws ErrorException check_services(passive)
    end
    changed=copy(left)
    changed[1,2]=3
    adverse=T.observation_example(obs([changed]),reading(6),"g6",(;reversal...,answer=0,rival=1))
    live=[T.observation_example(before,event,"g2",reversal),adverse]
    @test T.observation_reader(live,changed,"e7",item.action).answer==0
    @test T.observation_reader(live,left,"e7",item.action).answer==1
    @test isnothing(T.observation_reader([live[1],(;adverse...,readings=live[1].readings)],left,"e7",item.action))
    # 一次签发同一命令时，逐项核对主动问题与不另占票的读者。
    batch=let
        missed=T.unclaimed_observations(before,after,event,pattern,(),[(1,0)],String[],op)
        fresh=T.OnlineKnowledge()
        T.publish_observations!(fresh,before,event,"g2",missed.rows,())
        services=Dict{NTuple{3,Int},Vector{NamedTuple}}()
        active=only(T.pending_observations(fresh.dependencies,before,"e3";services,rebind=true))
        contracts=[(observation_probe=active,question="q")]
        deliveries=T.served_observations(fresh.dependencies,before,item.action,"e3",contracts,services;rebind=true)
        @test length(missed.rows)==4 && length(deliveries)==3
        (;missed,active,deliveries)
    end
    if haskey(ENV,"TDDE_OBSERVATION_CASE")
        T.atomic_json(ENV["TDDE_OBSERVATION_CASE"],(;open,pending,probe,next,answers,batch))
    end
end
