using Test,TddESCat

@testset "同一付费前缀的末帧频率、算子条件与未读" begin
    T=TddESCat
    memory=T.OperatorMonitor()
    function next(i;signal="clock",advance=true,changed=true,edits=Int(changed),status="supported",
                  command=(6,i,2),before="e$(i-1)")
        parts=[(;kind=signal,writes=collect(1:Int(advance)))]
        contract=(;command,before,status="forecast",parts)
        frozen=T.freeze_operator_judgment(memory,contract)
        event="e$i"
        receipt=(;event,status,changed=isnothing(changed) ? nothing : Int(changed))
        action=command[1]==6 ? Dict("id"=>6,"x"=>command[2],"y"=>command[3]) : Dict("id"=>command[1])
        pattern=(;event,before,windows=[(;edits=zeros(UInt8,4edits))])
        feedback=T.settle_operator_judgment(frozen,receipt,pattern,action)
        @test_throws ErrorException T.settle_operator_judgment(frozen,merge(receipt,(event="bad",)),pattern,action)
        T.observe_operator!(memory,feedback)
        return feedback
    end
    a=next(1)
    @test isnothing(a.history) && isnothing(a.conditioned) && a.quiet
    b=next(2;advance=false,changed=false)
    @test b.history_loss==(numerator=1,denominator=1) && isnothing(b.conditioned) && b.quiet
    c=next(3)
    @test c.history==(observations=2,changes=1) && c.conditioned==(observations=1,changes=1)
    @test c.history_loss==(numerator=1,denominator=4) && c.conditioned_loss==(numerator=0,denominator=1)
    @test memory.recent==[b,c]
    restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(memory))))
    @test restored.recent==memory.recent && restored.counts==memory.counts && restored.head==memory.head
    @test !next(4;signal="same_image",advance=false,changed=false,edits=2).quiet
    @test !next(5;status="refuted").quiet
    @test !next(6;signal="translation").quiet
    d=next(7;changed=nothing,edits=0,status="boundary")
    @test isnothing(d.history_loss) && isnothing(d.conditioned_loss) && isempty(memory.recent)
    @test isnothing(next(8).history)
    @test isnothing(next(9;before="disconnected").history)
    @test isnothing(next(10;command=(7,-1,-1)).changed)
    @test isempty(memory.counts)
end

@testset "保留请求保存两个分支的事前判断，未派发结果未知" begin
    T=TddESCat
    a,b=(2,-1,-1),(1,-1,-1)
    readings=[(;action=a,states=["v1","v2"],missing=[1]),(;action=b,states=["v3"],missing=Int[])]
    frozen=(review=(;baseline=a,winner=b,readings),)
    result=(;id="r1",window=3,question="q",status="preserved",missing=Int[],predicted=true,
        changed=true,source_outside=true)
    pair=T.preservation_comparison(frozen,result)
    @test pair.baseline==readings[1] && pair.selected==readings[2]
    @test pair.feedback==result && isnothing(pair.unissued_outcome)
    check=Dict{String,Any}("window_preservation_feedback"=>result)
    @test T.summarize_window_request_feedback(check).version==2
    check["operator_judgment"]=(event="e",)
    @test_throws ErrorException T.summarize_window_request_feedback(check)
    check["preservation_comparison"]=pair
    summary=T.summarize_window_request_feedback(check)
    @test summary.version==3 && summary.preservation==pair && summary.operator.event=="e"
end

@testset "诊断只为已经发出的保留请求重读封存回执" begin
    T=TddESCat
    mktempdir() do directory
        store=T.RunStore(directory)
        event="e1"
        T.atomic_json(T.store_path(store,"events","e1.json"),(;event,command_ref="cmd1"))
        previous=(;action=(2,-1,-1),states=["v1"],missing=[1])
        selected=(;action=(1,-1,-1),states=["v2"],missing=Int[])
        feedback=(;id="keep",window="w",question="q",status="preserved",source_outside=true,
            predicted=true,changed=true,missing=Int[])
        pair=(;version=1,baseline=previous,selected,feedback,unissued_outcome=nothing)
        row=Dict{String,Any}("event_ref"=>event,"operator_judgment"=>(;event),
            "window_preservation_feedback"=>feedback,"preservation_comparison"=>pair)
        path=T.store_path(store,"checks","cmd1.json")
        check=T.atomic_json(path,row;digest=true)
        summary=T.summarize_window_request_feedback(row)
        body=(;event,stage="event_fit",verdict="L",necessary_complete=true,check,window_request_feedback=summary)
        proof=T.write_blob(store,codeunits(T.JSON.json(body)))
        progress=(closed=[(;event,verdict="L",proof)],)
        old=Dict("pending_requests"=>[Dict("id"=>"keep","window"=>"w","owner"=>"preservation")],
            "retired_requests"=>String[])
        updated=T.settled_diagnosis_requests(store,progress,old;preservation_feedback_version=1)
        @test isempty(updated["pending_requests"])
        @test only(updated["last_consumptions"]).comparison==T.parse_json(T.JSON.json(pair))
        row["preservation_comparison"]=merge(pair,(unissued_outcome=true,))
        T.atomic_json(path,row)
        @test_throws ErrorException T.settled_diagnosis_requests(store,progress,old;preservation_feedback_version=1)
    end
end

@testset "按连续实收重开动作实验，同一前缀结算实发项" begin
    T=TddESCat
    memory=T.OperatorMonitor()
    function paid(i,cmd;quiet=true,changed=false)
        T.observe_operator!(memory,(;command=cmd,event="p$i",before="p$(i-1)",quiet,changed,
            signal="clock_held",edits=0))
    end
    function alternative(id)
        return (source=:intervention,action=Dict("id"=>id),reason="sample_action_alternative",
            question="x$id",ready=true,control=false,unit=:observation,unvisited=false,
            comparison_scope="b$id",goal=nothing)
    end
    click=(source=:intervention,action=T.click_action((5,4)),reason="probe_visible_object",
        question="a",ready=true,control=false,unit=:observation,unvisited=false,
        comparison_scope="a",goal=nothing)
    paid(1,(2,-1,-1);changed=true)
    paid(2,(6,1,2))
    @test isnothing(T.operator_probe(memory,"p2",1))
    paid(3,(6,1,2))
    @test isnothing(T.operator_probe(memory,"p3",1))
    paid(4,(6,2,3);quiet=false)
    paid(5,(6,2,4))
    @test isnothing(T.operator_probe(memory,"p5",1))
    paid(6,(6,1,3))
    @test isnothing(T.operator_probe(memory,"p6",7)) && isnothing(T.operator_probe(memory,"p5",2))
    offers=NamedTuple[click,alternative(2),alternative(1),alternative(7)]
    T.bind_operator_probes!(offers,memory,"p6")
    @test !hasproperty(offers[4],:operator_probe)
    @test offers[2].operator_probe.history==(observations=1,changes=1)
    @test [row.event for row in offers[3].operator_probe.source]==["p5","p6"]
    old=Set(["a"])
    extra=T.operator_reopen(offers,old)
    @test extra==["x1"]
    queued=(;request=Dict("id"=>"wait"),routing_version=3)
    options=(;compatible=true,comparison=true,priority=Set{String}(),branches=Set{String}(),
        committed=false,fresh=false,window=queued,continuations=String[],starts=String[])
    function release(;kwargs...)
        T.experiment_reopenings(offers,old,1;merge(options,(;kwargs...))...)
    end
    @test release().operator_reopened==extra
    @test release().release==(;request="wait",allowed=true,channel=:operator,prior=["a"],added=["x1"])
    for protections in ((;committed=true),(;fresh=true),(;starts=["h"]),(;continuations=["h"]),
                        (;branches=Set(["paid"])),(;priority=Set(["q"])),(;compatible=false),
                        (;window=merge(queued,(routing_version=2,))))
        @test isempty(release(;protections...).operator_reopened)
    end
    for protect in ((;control=true),(;pulse_probe=true),(;source=:base),(;slot_probes=[]),(;permutation_probe=true))
        @test isempty(T.operator_reopen([merge(click,protect),offers[2:end]...],old))
    end
    @test isempty(T.operator_reopen(offers,Set{String}()))
    ready=union(old,extra)
    inputs=(;protect=true,compatible=true,enabled=true,remaining=12,experiment_deadline_version=1,
        branches=Set{String}(),history=Set{String}(),coverage_start=false,scientific_domains=Dict(),
        operator_reopened=extra)
    r=T.select_action_group(offers,ready,ready,0,inputs)
    trial=r.comparison.operator_experiment
    @test r.choice==offers[3] && !r.choice.control
    @test trial.without==(action=click.action,question="a") && trial.changed_command
    @test trial.changed_question && trial.reopened==extra
    frame=zeros(Int,8,8)
    chosen=T.freeze_response_operator([],"p6",frame,r.choice.action)
    judgment=T.paired_operator_judgment(memory,chosen,r.comparison,[],frame,IdDict())
    @test judgment.without.command==(6,5,4) && isnothing(judgment.unissued_outcome)
    @test judgment.without_operator==T.freeze_response_operator([],"p6",frame,click.action)
    @test judgment.without.history==(observations=5,changes=0)
    @test isnothing(judgment.history) && memory.head=="p6" && length(memory.recent)==2
    @test !hasproperty(T.paired_operator_judgment(memory,chosen,nothing,[],frame,IdDict()),:without)
end

@testset "普通探测重开须有公共条带以外的区别或确属未试" begin
    T=TddESCat
    memory=T.OperatorMonitor()
    trials=NamedTuple[]
    frames=[zeros(UInt8,5,10) for _ in 0:4]
    for (i,frame) in enumerate(frames)
        frame[1,1:10-i].=2
        frame[1,11-i:end].=4
        i>=3 && (frame[3,3]=7)
    end
    for (i,id) in enumerate((1,2,6,6))
        action=id==6 ? T.click_action((i,4)) : Dict("id"=>id)
        sample=(event_id="p$i",before_id="p$(i-1)",action=id,before=frames[i],after=frames[i+1])
        edits=1+(id==2)
        pattern=(boundary=:continuous,windows=[(;alignment=:aligned,edits=zeros(UInt8,4edits))])
        T.observe_operator!(memory,(;command=T.action_key(action),event=sample.event_id,before=sample.before_id,
            quiet=id==6,changed=true,signal="clock_advanced",edits))
        push!(trials,(;sample,action,effects=(;pattern)))
    end
    click=(source=:intervention,action=T.click_action((9,2)),reason="probe_visible_object",
           question="click",ready=true,control=false,goal=nothing)
    offers=NamedTuple[click]
    for id in (1,2,3)
        push!(offers,merge(click,(reason="sample_action_alternative",action=Dict("id"=>id),question="q$id")))
    end
    index=IdDict()
    T.bind_operator_probes!(offers,memory,"p4";trials,frame=frames[end],index)
    probe=offers[2].operator_probe
    @test probe.version==2 && !probe.contrast.eligible && probe.contrast.reason=="no_observed_contrast"
    @test offers[3].operator_probe.contrast.witness==(event="p2",residual=1,extra=0)
    @test offers[4].operator_probe.contrast.reason=="untried"
    @test T.operator_reopen(offers,Set(["click"]))==["q3"]
    @test T.operator_reopen(offers[1:3],Set(["click"]))==["q2"]
    @test isempty(T.operator_reopen(offers[1:2],Set(["click"])))
    rows=T.response_timeline(trials,1:4,index)
    clocks=T.forecast_clocks(rows,frames[end],T.response_index!(index,frames[end]))
    @test T.operator_residual(first(rows),clocks,4)==0
    @test T.operator_residual(rows[2],vcat(clocks,clocks),3)==1
    @test T.operator_residual(first(rows),clocks,5)==1
    @test T.operator_contrast(rows[2:end],clocks,1,probe.history).reason=="incomplete_prefix"
    rows[1].pattern.windows[1]=(alignment=:aligned,edits=zeros(UInt8,12))
    @test T.operator_contrast(rows,clocks,1,probe.history).witness==(event="p1",residual=0,extra=2)
end

@testset "同等服务中，实测往返可提出尚未到达的位置" begin
    T=TddESCat
    function picture(x)
        a=zeros(UInt8,8,12)
        a[4:5,x+1:x+2].=7
        return a
    end
    function trial(i,id,left,right)
        sample=(event_id="m$i",before_id="m$(i-1)",action=id,before=left,after=right)
        return (;sample,action=Dict("id"=>id),effects=nothing)
    end
    a,b,c=picture.((4,2,6))
    rows=NamedTuple[trial(1,1,a,b),trial(2,2,b,a)]
    function options()
        return NamedTuple[(source=:intervention,action=Dict("id"=>id),reason="sample_action_alternative",
            question="x$id",ready=true,control=false,unit=:observation,unvisited=false,
            comparison_scope="tied",goal=nothing) for id in 1:2]
    end
    function bind(trials)
        opts=options()
        T.bind_operator_probes!(opts,T.OperatorMonitor(),last(trials).sample.event_id;
            trials,frame=last(trials).sample.after,index=IdDict())
        return opts
    end
    ready=Set(("x1","x2"))
    inputs=(;protect=true,compatible=true,enabled=true,remaining=12,experiment_deadline_version=1,
        branches=Set{String}(),history=Set{String}(),coverage_start=false,scientific_domains=Dict())
    rank(offers)=T.select_action_group(offers,ready,ready,0,inputs)
    function without_click(menu,history)
        obs=(;levels_completed=0,available_actions=menu,frames=[last(history).sample.after])
        ranked=[(;action=Dict("id"=>id),rank=id) for id in [1,2,3,4,5,7]]
        T.primitive_experiments(T.InterventionMemory(),T.OperatorMonitor(),obs,ranked,Dict(),
            length(history),history,last(history).sample.event_id,IdDict())
    end
    measured=without_click([2,1,7,3],rows)
    @test measured.evidence==(;version=1,ordinal=2,menu=[1,2,3],scheduled=[1,2,3],presented=[1,2])
    @test all(p->hasproperty(p,:motion_probe) && isnothing(p.goal),measured.options)
    @test isempty(without_click([2,7],rows).options)
    @test isempty(without_click([1,2,7],rows[1:1]).options)
    config=(;planning=Dict("autonomous"=>true))
    @test T.primitive_probe_version(config,false)==1
    @test T.primitive_probe_version(config,true)==0
    @test T.primitive_probe_version((;planning=nothing),false)==0
    @test T.primitive_probe_version((;planning=Dict("autonomous"=>true,"goal"=>true)),false)==0
    offers=bind(rows)
    @test only(offers[1].motion_probe).visited && !only(offers[2].motion_probe).visited
    @test only(offers[2].motion_probe).inverse=="m1"
    @test rank(options()).choice.action["id"]==1
    selected=rank(offers)
    @test selected.choice==offers[2] && selected.comparison.reason==:unvisited_landing
    @test selected.comparison.motion_experiment.without.action==Dict("id"=>1)
    guess=T.freeze_response_operator(rows,"m2",a,offers[2].action)
    judgment=T.paired_operator_judgment(T.OperatorMonitor(),guess,selected.comparison,rows,a,IdDict())
    @test judgment.without_motion.prediction.command==(1,-1,-1)
    @test isnothing(judgment.without_motion.unissued_outcome)
    @test isnothing(T.motion_frontier(Dict((1,-1,-1)=>offers[1],(2,-1,-1)=>merge(offers[2],(;control=true))),
        [(1,-1,-1),(2,-1,-1)]))
    @test only(bind([rows;trial(3,2,a,c)])[2].motion_probe).target==(8,3)
    for more in ([trial(3,2,a,a)], [trial(3,2,a,c),trial(4,1,c,a)], [trial(3,2,a,b)],
            [trial(3,3,a,zeros(UInt8,8,12)),trial(4,4,zeros(UInt8,8,12),a)])
        @test all(p->!hasproperty(p,:motion_probe),bind([rows;more]))
    end
end

@testset "改判前原命令逐一复算，同一命令只读一次" begin
    T=TddESCat
    frame=zeros(Int,8,8)
    choice=(;action=Dict("id"=>6,"x"=>3,"y"=>4),question="selected")
    original=(;action=Dict("id"=>6,"x"=>1,"y"=>2),question="old")
    history=(;original,selected=choice)
    plan=(;without=original,changed_command=true,changed_question=true)
    comparison=(;permutation_experiment=plan)
    arb=(;choice,comparison,window_history_review=history)
    memory=T.OperatorMonitor()
    contract=T.freeze_response_operator([],"p",frame,choice.action)
    function forecasts(arm)
        T.paired_operator_judgment(memory,contract,nothing,[],frame,IdDict();arbitration=arm)
    end
    outcome=forecasts(arb)
    @test length(outcome.reviews.alternatives)==1
    old=only(outcome.reviews.alternatives)
    @test old.prediction==T.freeze_response_operator([],"p",frame,original.action)
    @test isnothing(old.unissued_outcome) && old.judgment.before==contract.before
    @test [a.slot for a in outcome.reviews.decisions]==[1,1] && isempty(memory.counts)
    @test [a.cause for a in outcome.reviews.decisions]==["permutation_experiment","window_history_review"]
    same=(;without=merge(choice,(;question="other")),changed_command=false,changed_question=true)
    alt=forecasts((;choice,comparison=(;pulse_experiment=same)))
    @test isempty(alt.reviews.alternatives) && only(alt.reviews.decisions).slot==0
    @test !hasproperty(forecasts((;choice)),:reviews)
    @test_throws ErrorException forecasts((;choice,comparison=(;slot_experiment=merge(same,(;changed_command=true)),)))
    @test_throws ErrorException forecasts((;choice,window_history_review=(;original=choice,selected=choice)))
    @test_throws ErrorException forecasts(merge(arb,(;choice=original)))
end

@testset "按原请求复算改判与队列费用，原回执和未选分支不可互借" begin
    T=TddESCat
    previous=(;command=(6,0,0),signal="held",history=nothing,conditioned=nothing)
    current=merge(previous,(;command=(6,1,1),signal="unseen"))
    evidence=(;question="old",selected="new",slot=1,cause="window_history_review")
    reviews=(;decisions=[evidence],alternatives=[(;judgment=previous,unissued_outcome=nothing)])
    judgment=merge(current,(;before="prior",event="e",reviews,changed=false,status="abstained",
        edits=12,history_loss=nothing,conditioned_loss=nothing))
    hist=(;id="h",owner="history",window="w",source=[(;events=["a","b"]),(;events=["c","prior"])])
    build=(;id="b",owner="construction",window="w",source=(;events=["a","a","d"]),catalog="f",question="y")
    decision=Dict{String,Any}("window_construction_request"=>build,
        "task_arbitration"=>(window_history_review=(request=hist,),))
    feedback=(;id="h",window="w",context="c",receipt="r",status="same_public_response")
    construction=(;id="b",window="w",question="y",catalog="f",status="construction_slice_reordered",
        candidates=["x","y"],original="x",selected="y",constructed_in_intervention=4)
    check=Dict{String,Any}("operator_judgment"=>judgment,"event_ref"=>"e",
        "window_history_feedback"=>feedback,"window_construction_feedback"=>construction)
    pairs=T.compare_window_requests(decision,check)
    choice=(;action=6,source="frozen",question="new",control=false)
    ticket=T.receipt_dispatch_inputs(decision,"digest","prior",nothing,choice)
    @test !haskey(ticket.decision_record,"task_arbitration")
    dispatched=ticket.decision_record["window_construction_request"]
    @test T.compare_window_requests(ticket.window_history_request,dispatched,check)==pairs
    @test_throws ErrorException T.compare_window_requests(nothing,dispatched,check)
    @test_throws ErrorException T.compare_window_requests(merge(hist,(;id="detached")),dispatched,check)
    @test_throws ErrorException T.compare_window_requests(hist,nothing,check)
    @test_throws ErrorException T.compare_window_requests(hist,dispatched,
        merge(check,Dict("window_history_feedback"=>nothing)))
    old=pairs["history"]
    @test !old.before_outside && old.baseline.command==(6,0,0) && old.selected.command==(6,1,1)
    @test old.consequence.edits==12 && !old.consequence.changed && isnothing(old.unissued_outcome)
    task=pairs["construction"]
    @test task.before_outside && task.rank==2 && task.queued==2 && task.sources==["a","d"]
    @test task.constructed_in_intervention==4 && isnothing(task.attributed_to_slice) && isnothing(task.without_outcome)
    check["window_comparisons"]=pairs
    summary=T.summarize_window_request_feedback(check)
    @test summary.version==4
    convert_json(x)=T.parse_json(T.JSON.json(x))
    @test convert_json(T.compare_window_requests(convert_json(decision),convert_json(check)))==convert_json(pairs)
    @test_throws ErrorException T.compare_window_requests(decision,merge(check,Dict("event_ref"=>"other")))
    @test_throws ErrorException T.summarize_window_request_feedback(merge(check,
        Dict("window_comparisons"=>Dict("history"=>old))))
    mktempdir() do root
        store=T.RunStore(root)
        T.atomic_json(T.store_path(store,"events","e.json"),(;command_ref="cmd1"))
        path=T.store_path(store,"checks","cmd1.json")
        seal=T.atomic_json(path,check;digest=true)
        function progress(item)
            body=(;event="e",stage="event_fit",verdict="L",necessary_complete=true,check=seal,window_request_feedback=item)
            proof=T.write_blob(store,codeunits(T.JSON.json(body)))
            return (closed=[(;event="e",verdict="L",proof)],)
        end
        pending=convert_json((;pending_requests=[hist,build],retired_requests=String[]))
        result=T.settled_diagnosis_requests(store,progress(summary),pending)
        @test isempty(result["pending_requests"])
        @test Dict(r.owner=>r.comparison for r in result["last_consumptions"])==convert_json(pairs)
        changed=deepcopy(summary)
        changed.comparisons["history"]=merge(old,(;before_outside=true))
        @test_throws ErrorException T.settled_diagnosis_requests(store,progress(changed),pending)
        reused=deepcopy(pending)
        reused["pending_requests"][1]["source"][1]["events"][1]="e"
        @test_throws ErrorException T.settled_diagnosis_requests(store,progress(summary),reused)
        T.atomic_json(path,merge(check,Dict("event_ref"=>"other")))
        @test_throws ErrorException T.settled_diagnosis_requests(store,progress(summary),pending)
    end
end

@testset "无变化点击后的同色异形与同形异色对照，保持公平服务和未执行反馈" begin
    T=TddESCat
    a=zeros(UInt8,9,18)
    a[3,3]=a[6,3]=8
    a[3:5,8:10].=8
    a[3:5,14:16].=9
    points=[(2,5),(8,3),(14,3)]
    function held(prior=a,post=a;windows=1,point=(2,2),event="held")
        sample=(event_id=event,before_id="prior",action=6,before=prior,after=post)
        pattern=(boundary=:continuous,windows=fill((;alignment=:aligned),windows))
        return (;sample,action=T.click_action(point),effects=(;pattern))
    end
    function offers(rows=[held()],frame=a)
        opts=NamedTuple[(source=:intervention,action=T.click_action(q),reason="probe_visible_object",
            question="test$i",ready=true,control=false,unit=:observation,unvisited=false,
            comparison_scope="tied",goal=nothing) for (i,q) in pairs(points)]
        T.bind_operator_probes!(opts,T.OperatorMonitor(),"held";trials=rows,frame,index=IdDict())
        return opts
    end
    granted=offers()
    @test granted[1].form_probe.role=="repeat"
    @test granted[2].form_probe.peer==(14,3) && granted[2].form_probe.rim==0
    @test !hasproperty(granted[3],:form_probe)
    ready=Set(p.question for p in granted)
    inputs=(;protect=true,compatible=true,enabled=true,remaining=12,experiment_deadline_version=1,
        branches=Set{String}(),history=Set{String}(),coverage_start=false,scientific_domains=Dict())
    rank(opts,d=ready,c=inputs)=T.select_action_group(opts,d,d,0,c)
    selected=rank(granted)
    @test selected.choice==granted[2] && selected.comparison.reason==:matched_form
    @test selected.comparison.form_experiment.without.action==T.click_action(points[1])
    @test rank(granted,Set(["test1","test2"])).choice==granted[1]
    @test rank(granted,ready,merge(inputs,(;history=Set(["test1"])))).choice==granted[1]
    guess=T.freeze_response_operator([held()],"held",a,granted[2].action)
    review=T.review_forecasts(T.OperatorMonitor(),guess,selected,[held()],a,IdDict())
    @test only(review.decisions).cause=="form_experiment"
    @test only(review.alternatives).prediction.command==(6,2,5)
    @test isnothing(only(review.alternatives).unissued_outcome)
    broken=copy(a)
    broken[2,15]=6
    mixed=copy(a)
    mixed[3:5,14:16].=8
    for (history,current) in (([held(event="detached")],a),([held(windows=2)],a),
            ([held(broken,a)],a),([held(broken,broken)],broken),([held(mixed,mixed)],mixed),
            ([held(point=(3,2))],a),([held(event="prior",point=points[3]),held()],a))
        @test all(p->!hasproperty(p,:form_probe),offers(history,current))
    end
end
