using Test, TddESCat

@testset "条件历史树保留所有起点，按已付费回执逐步分支" begin
    T=TddESCat
    rows=NamedTuple[]
    function record(a,d;lead=false)
        i=length(rows)
        push!(rows,(;event="e$(i+1)",before="e$i",command=(a,-1,-1),
            summary=lead ? "same" : "other",detail=d))
    end
    # The first answer does not identify the input. The two public
    # answers require different commands and each still has two labels.
    for (label,reply,tail) in [(1,"a",2),(2,"a",2),(3,"b",3),(4,"b",3)]
        record(label,"same";lead=true)
        record(5,reply)
        record(tail,string(label))
    end
    record(3,"same";lead=true)
    cmd=(5,-1,-1)
    query=T.history_program(rows,cmd,2)
    @test query.status==:proposed && query.rank==2
    @test T.history_program(rows,cmd,1).status==:insufficient_history
    @test T.history_program(rows,cmd,2;max_work=1).status==:work_limit
    o=query.obligation
    @test o.before ∉ o.material.training
    @test T.history_program_node(o).ports==collect(1:4)
    step=T.history_program_step(o,"b",true,"e14")
    @test step.reason==:history_branch_observed
    @test T.history_program_node(step.continuation).action==(3,-1,-1)
    @test step.continuation.paid==["e14"] && step.continuation.before=="e14"
    @test T.history_program_step(step.continuation,"3",true,"e15").reason==:history_program_supported
    @test T.history_program_step(step.continuation,"4",true,"e15").reason==:history_program_refuted
    @test T.history_program_step(o,"a",true,"e14").reason==:history_program_refuted
    @test T.history_program_step(o,"z",true,"e14").reason==:history_program_unseen
    @test T.history_program_step(o,nothing,true,"e14").reason==:history_program_unread
    @test T.history_program_step(o,"a",false,"e14").reason==:history_program_training_group
    @test_throws ErrorException T.history_program_step(merge(o,(;definition="changed")),"b",true,"e14")
    action=T.concrete_action(cmd)
    task=(;action,intent=:test_conditional_history,tests=NamedTuple[],reads=o.reads,obligation=o)
    item=(;action,reason="observe_new_menu")
    arb=T.task_arbitration(item,nothing,nothing,[task],nothing;program=false,
        continuing_contact=false,conditional=false,object_probes=false)
    p=only(T.discovery_offers(arb,()))
    @test p.kind==:conditional_history && p.served
    @test p.question ∉ arb.branch_continuations
    # An unrelated open round must not park the child of an already paid test.
    child=step.continuation
    child_action=T.concrete_action(T.history_program_node(child).action)
    nexttask=merge(task,(;action=child_action,reads=child.reads,obligation=child))
    base=merge(item,(;action=child_action))
    function reoffer(service)
        T.task_arbitration(base,nothing,nothing,[nexttask],nothing;program=false,
            continuing_contact=false,conditional=false,object_probes=false,service)
    end
    service=T.ServiceRound()
    push!(service.remaining,reoffer(service).baseline.question)
    active=reoffer(service)
    continuation=only(T.discovery_offers(active,()))
    @test continuation.question in active.branch_continuations && continuation.question in active.ready
    @test continuation.served && continuation.same_command && continuation.question!=p.question
    frozen=T.freeze_question_contracts(active,base,child.before,(),nothing)
    @test only(c for c in frozen if c.question==continuation.question).public_query.obligation==child
    index=T.DependencyIndex()
    T.register_consumer!(index,T.HISTORY_PROGRAM_OWNER,(;kind=:conditional_history,obligation=child);reads=child.reads)
    @test T.live_history_continuation(index,"e14")==child
    @test isnothing(T.live_history_continuation(index,"e15"))
    @test_throws ErrorException T.paid_history_continuation(merge(child,(;node=1)),"e14")
    push!(index.invalid,"e14")
    @test isnothing(T.live_history_continuation(index,"e14"))
    contracts=T.freeze_question_contracts(arb,item,o.before,(),nothing)
    @test only(c for c in contracts if c.question==p.question).public_query.kind==:conditional_history
    @test T.history_program_readings!(T.DependencyIndex(),contracts,nothing,nothing,"e14",action)[p.question].reason==:history_program_unread
    rows[6]=merge(rows[6],(;command=(4,-1,-1)))
    @test T.history_program(rows,cmd,2).status==:unresolved
end
