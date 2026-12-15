using Test, TddESCat

@testset "局部查询逐相读取，实验重绑与冲突撤销" begin
    T=TddESCat
    counts=(;state="NOT_FINISHED",levels_completed=0,available_actions=(1,2))
    edits=T.ReceiptWindow((3,5),(3,5),:aligned,[0,0,1,2,1,0,2,1])
    shifted=T.ReceiptWindow((3,5),(3,5),:aligned,[2,1,1,2,3,1,2,1])
    reversed=T.ReceiptWindow((3,5),(3,5),:aligned,[2,1,2,1,3,1,1,2])
    readout(w...)=T.context_readout(T.ReceiptPattern("later","now",0,:continuous,collect(w),counts,counts))
    @test readout(edits)==readout(shifted)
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
    @test query().status==:fixed_conflict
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
    @test scheduled.question==T.semantic_hash(["relation",["context_transfer",refined.definition,refined.key]])
    @test T.context_transfer_readings(contracts,nothing,nothing,"res",action)[scheduled.question].reason==:context_unread
    @test_throws ErrorException T.context_transfer_readings(contracts,nothing,nothing,"res",Dict("id"=>1))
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
    @test T.context_revision(rows,cmd).status==:fixed_conflict
end
