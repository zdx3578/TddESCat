using Test, TddESCat

@testset "局部查询逐相读取，实验重绑与冲突撤销" begin
    T=TddESCat
    counts=(;state="NOT_FINISHED",levels_completed=0,available_actions=(1,2))
    edits=T.ReceiptWindow((3,5),(3,5),:aligned,[0,0,1,2,1,0,2,1])
    shifted=T.ReceiptWindow((3,5),(3,5),:aligned,[2,1,1,2,3,1,2,1])
    reversed=T.ReceiptWindow((3,5),(3,5),:aligned,[2,1,2,1,3,1,1,2])
    readout(w...)=T.context_readout(T.ReceiptPattern("later","now",0,:continuous,collect(w),counts,counts))
    @test readout(edits)==readout(shifted)
    located(w)=T.context_readout(T.ReceiptPattern("later","now",0,:continuous,[w],counts,counts);spatial=true)
    @test located(edits).spatial!=located(shifted).spatial
    @test readout(edits).summary==readout(reversed).summary
    @test readout(edits).detail!=readout(reversed).detail
    @test readout(edits,reversed)!=readout(reversed,edits)
    @test isnothing(readout(T.ReceiptWindow((3,5),(3,6),:unaligned,[])))
    @test isnothing(T.context_readout(nothing))
    @test T.contextual_closure([[1,2]],[(;image=[2,1])];max_depth=0).status==:bounded
    @test_throws ArgumentError T.contextual_closure([[1]],();max_depth=-1)

    # A finite table of input/output labels, independent of any game.
    rows=NamedTuple[]
    function add(a,d;input="u")
        i=length(rows)
        push!(rows,(;event="r$(i+1)",before="r$i",command=(a,-1,-1),summary=input,detail=d))
    end
    command=(2,-1,-1)
    query()=T.context_experiment(rows,command)
    add(1,"left")
    add(2,"A";input="v")
    @test query().status==:insufficient_history
    add(3,"right")
    first_use=query().obligation
    @test first_use.expected=="A" && isempty(first_use.material.selected)
    @test first_use.before ∉ first_use.material.training
    @test T.context_experiment(rows,command;max_work=1).status==:work_limit
    @test T.context_experiment(rows,(6,1,1)).status==:no_witness
    add(2,"B";input="v")
    add(1,"left")
    refined=query().obligation
    @test refined.expected=="A" && refined.definition!=first_use.definition
    @test refined.material.selected==[(lag=0,field="command")]
    @test length(refined.material.program.programs)==2
    add(2,"A";input="v")
    add(3,"right")
    @test query().obligation.expected=="B"
    add(2,"A";input="v")
    add(3,"right")
    @test query().status==:insufficient_reads
    action=Dict("id"=>2)
    proposal=(;action,intent=:test_context_transfer,tests=NamedTuple[],reads=refined.reads,obligation=refined)
    item=(;action,reason="observe_new_menu")
    arbitration=T.task_arbitration(item,nothing,nothing,[proposal],nothing;program=false,
        continuing_contact=false,conditional=false,object_probes=false)
    scheduled=only(T.discovery_offers(arbitration,()))
    @test scheduled.kind==:context_transfer && scheduled.served
    contracts=T.freeze_question_contracts(arbitration,item,refined.before,(),nothing)
    contract=only(c for c in contracts if c.question==scheduled.question)
    @test contract.public_query.kind==:context_transfer && isnothing(contract.model)
    @testset "并行受理的查询独立冻结回执依赖" begin
        rec=(;before_ref=refined.before)
        primary=(;intent=:test_endpoint_transform,reads=["primary"],contracts=NamedTuple[])
        response=(;reads=["response"],expected=true)
        plan_reads=[refined.reads;"other";refined.before]
        seed=T.predict_public(rec,(;item...,chosen=nothing);plan_reads)
        @test isnothing(seed)
        freeze! = T.OnlineDriver.freeze_late_plan_reads!
        @test isnothing(freeze!(seed,plan_reads))
        for prediction in (T.relation_prediction(rec,item,seed,primary),
                           T.add_response_prediction(rec,item,seed,"repeat-response",response))
            reads=prediction.payload["event_reads"]
            expected=unique([reads;plan_reads])
            @test !issubset(contract.public_query.obligation.reads,reads)
            @test freeze!(prediction,plan_reads)===prediction
            @test reads==expected
            @test issubset(contract.public_query.obligation.reads,reads)
            freeze!(prediction,plan_reads)
            @test reads==expected
        end
    end
    @test scheduled.question==T.semantic_hash(["relation",["context_transfer",refined.definition,refined.key]])
    @test T.context_transfer_readings(contracts,nothing,nothing,"res",action)[scheduled.question].reason==:context_unread
    @test_throws ErrorException T.context_transfer_readings(contracts,nothing,nothing,"res",Dict("id"=>1))
    genuine=T.ReceiptPattern("res",refined.before,0,:continuous,[edits],counts,counts)
    group=Dict("res"=>"test",last(refined.material.training)=>"test")
    record=Dict{String,Any}("context_source_version"=>1,"recursive_discovery_version"=>6,
        "future_protocol_version"=>3,"mechanism_version"=>"unrelated")
    choice=(;action,source=:relation,question=scheduled.question,control=false)
    bytes=T.JSON.json(Vector{UInt8},record)
    for content in (bytes,T.content_hash(bytes))
        dispatch=T.receipt_dispatch_inputs(record,content,refined.before,nothing,choice)
        ticket=(;dispatch.decision_record,context_source_version=1)
        raw=T.pack_cognition(ticket)
        restored=T.unpack_cognition(T.parse_json(T.JSON.json(raw)))
        for original in (ticket,restored)
            @test T.ticket_context_review(original)
            @test original.decision_record["future_protocol_version"]==3
            @test !haskey(original.decision_record,"mechanism_version")
            for groups in (group,Dict("res"=>"test"))
                answer=T.context_transfer_readings(contracts,genuine,groups,"res",action;
                    source_review=T.ticket_context_review(original))[scheduled.question]
                @test answer.status==:pending && !answer.observed.outside
                @test answer.reason==(groups===group ? :context_overlap : :context_missing_sources)
            end
            @test_throws ErrorException T.ticket_context_review(merge(original,(;decision_record=Dict())))
            @test_throws ErrorException T.ticket_context_review(merge(original,(;context_source_version=0)))
        end
    end
    @test !T.ticket_context_review((;decision_record=Dict()))
    mktempdir() do dir
        store=T.RunStore(dir)
        id="c000000016"
        record["command_id"]=id
        data=T.JSON.json(Vector{UInt8},record)
        T.atomic_write(T.store_path(store,"decisions",id*".json"),data)
        digest=T.content_hash(data)
        frozen=T.receipt_dispatch_inputs(record,digest,refined.before,nothing,choice)
        @test T.verify_cognitive_decision(store,merge(frozen,(;context_source_version=1));verify_storage=true)===nothing
        lost=merge(frozen,(;decision_record=Dict("command_id"=>id)))
        @test_throws ErrorException T.verify_cognitive_decision(store,lost;verify_storage=true)
    end
    conflict=T.context_transfer_readings(contracts,genuine,group,"res",action)[scheduled.question]
    @test conflict.status==:pending && conflict.reason==:context_overlap
    @test conflict.observed.outcome==:conflict && conflict.observed.review==:recheck_conflict
    @test !isempty(conflict.observed.source.missing) && !conflict.observed.outside
    pending=T.context_transfer_readings(contracts,genuine,Dict("res"=>"test"),"res",action)[scheduled.question]
    @test pending.reason==:context_missing_sources && pending.observed.source.missing==refined.material.training
    @test T.context_source_review(Dict("res"=>"test","x"=>"t"),"res",["x"],1,1).review===nothing
    empty!(rows)
    for (precursor,answer) in [(1,"A"),(3,"B"),(1,nothing)]
        add(precursor,"pre";input="w")
        add(4,"lead")
        isnothing(answer) || add(2,answer;input="v")
    end
    @test query().obligation.material.selected==[(lag=1,field="command")]
    @test query().obligation.expected=="A"
end

@testset "反例触发的是撤销与修订，修订本身不算预测" begin
    T=TddESCat
    rows=NamedTuple[]
    function add(a,d,input)
        i=length(rows)
        push!(rows,(;event="v$(i+1)",before="v$i",command=(a,-1,-1),summary=input,detail=d))
    end
    cmd=(5,-1,-1)
    add(1,"x","first")
    add(3,"lead","shared")
    add(5,"A","end")
    @test T.context_revision(rows,cmd).status==:expired
    add(2,"y","second")
    add(3,"lead","shared")
    initial=T.context_experiment(rows,cmd).obligation
    @test initial.expected=="A"
    add(5,"B","end")
    @test T.context_revision(rows,(6,2,3)).status==:expired
    @test T.context_revision(rows,cmd;max_work=1).status==:work_limit
    revision=T.context_revision(rows,cmd)
    @test revision.status==:refined && revision.definition!=initial.definition
    @test revision.material.selected==[(lag=1,field="command")]
    @test !hasproperty(revision,:obligation) && !hasproperty(revision,:expected)
    add(2,"y","second")
    add(3,"lead","shared")
    rebound=T.context_experiment(rows,cmd).obligation
    @test rebound.definition==revision.definition && rebound.expected=="B"
    add(5,"A","end")
    @test T.context_revision(rows,cmd).status==:insufficient_reads
    # The same counts and moments can hide different locations. A raw
    # location from the pre-dispatch input resolves the failed summary.
    located=[merge(r,(;spatial=i==5 ? "translated" : "same")) for (i,r) in pairs(rows)]
    repaired=T.context_revision(located,cmd)
    @test repaired.status==:refined && repaired.material.version==2
    @test repaired.material.selected==[(lag=0,field="spatial")]
    push!(located,merge(located[5],(;event="new",before="v9")))
    @test T.context_experiment(located,cmd).obligation.expected=="B"
    @test T.context_experiment([merge(r,(;spatial="same")) for r in located],cmd).status==:insufficient_reads
end

@testset "已结算定义重绑，未知值只申请测量，受影响来源撤销" begin
    T=TddESCat
    rows=NamedTuple[]
    function add(a,d,input)
        i=length(rows)
        push!(rows,(;event="p$(i+1)",before="p$i",command=(a,-1,-1),summary=input,detail=d))
    end
    function lead(a)
        add(a,"same","previous")
        add(4,"lead","shared")
    end
    index=T.DependencyIndex()
    cmd=(5,-1,-1)
    ask()=T.active_context(index,rows,cmd)
    lead(1)
    add(5,"A","end")
    lead(2)
    first=ask().obligation
    add(5,"A","end")
    T.register_context!(index,first,:context_supported,"p6",nothing)
    lead(1)
    supported=ask().obligation
    @test supported.rebound==(;cutoff="p6",reason=:context_supported)
    @test supported.definition==first.definition && supported.expected=="A"
    @test length(supported.material.cases)==1
    add(5,"A","end")
    lead(2)
    # Contradict the constant prediction using a genuinely new precursor.
    rows[end-1]=merge(rows[end-1],(;command=(3,-1,-1)))
    old=ask().obligation
    add(5,"B","end")
    revision=T.context_revision(rows,cmd)
    @test revision.status==:refined
    T.register_context!(index,old,:context_refuted,"p12",revision)
    lead(3)
    fixed=ask().obligation
    @test fixed.rebound.reason==:context_refuted
    @test fixed.definition==revision.definition && fixed.expected=="B"
    extended=[merge(r,(;spatial="same")) for r in rows]
    upgraded=T.DependencyIndex()
    failed=T.active_context(upgraded,extended[1:11],cmd).obligation
    child=T.context_revision(extended[1:12],cmd)
    T.register_context!(upgraded,failed,:context_refuted,"p12",child)
    review=T.active_context(upgraded,extended,cmd).obligation
    @test review.revision_review && review.definition==child.definition
    @test !T.first_revision_review(extended,merge(review,(;expected=nothing)))
    repeated=[extended;merge(last(extended),(;before="p14",event="p15"))]
    @test !T.first_revision_review(repeated,merge(review,(;before="p15")))
    next_review=merge(review,(;before="p15"))
    @test T.first_revision_review(repeated,next_review;until_observed=true)
    repeated[end]=merge(last(repeated),(;command=cmd))
    @test !T.first_revision_review(repeated,next_review;until_observed=true)
    clicked=merge(next_review,(;material=merge(review.material,(;command=(6,3,4)))))
    repeated[end]=merge(last(repeated),(;command=(6,3,5)))
    @test T.first_revision_review(repeated,clicked;until_observed=true)
    repeated[end]=merge(last(repeated),(;command=(6,3,4)))
    @test !T.first_revision_review(repeated,clicked;until_observed=true)
    item=(;action=Dict("id"=>1),reason="observe_new_menu")
    task=(;action=Dict("id"=>5),intent=:test_context_transfer,tests=NamedTuple[],
        reads=review.reads,obligation=review)
    function choose(service;confirmation=nothing)
        T.task_arbitration(item,nothing,nothing,[task],nothing;program=false,protect_opportunities=true,
            continuing_contact=false,conditional=false,object_probes=false,service,confirmation)
    end
    round=T.ServiceRound()
    push!(round.remaining,choose(round).baseline.question)
    recheck=choose(round)
    @test recheck.choice.question in recheck.branch_continuations
    @test recheck.choice.action==task.action && !recheck.choice.control
    confirmation=(;action=Dict("id"=>2),origin="changed")
    waiting=choose(round;confirmation)
    repeat=only(p for p in waiting.candidates if p.source==:repeat_confirmation)
    @test repeat.ready && repeat.question ∉ waiting.ready
    @test waiting.choice.question==recheck.choice.question && waiting.choice.question in waiting.branch_continuations
    push!(round.remaining,repeat.question)
    protected=choose(round;confirmation)
    @test repeat.question in protected.ready
    @test recheck.choice.question ∉ protected.branch_continuations && recheck.choice.question ∉ protected.ready
    @test isempty(choose(T.ServiceRound();confirmation).branch_continuations)
    rows[end-1]=merge(rows[end-1],(;command=(6,2,4)))
    @test ask().status==:probe
    @test isnothing(ask().obligation.expected)
    @test T.context_experiment(rows,cmd).status==:new_key
    @test T.active_context(index,rows,cmd;max_work=1).status==:work_limit
    T.invalidate_dependents!(index,["p6"])
    @test ask().status==:withdrawn
end
