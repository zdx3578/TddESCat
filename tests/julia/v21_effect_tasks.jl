using TddESCat, Test

@testset "承诺在前、逐相位写和保持互斥、缺帧及隔离" begin
    T=TddESCat
    function observed(n,frames;id=1,level=0)
        action=Dict("id"=>id)
        event=Dict("event_id"=>"r$n","before_ref"=>"r$(n-1)","sequence"=>n,"action"=>action,
            "completion"=>"confirmed","response_blob"=>"original-$n")
        observation=T.PublicObservation("read","same",frames,"NOT_FINISHED",level,2,action,[1,2,6,7],false)
        return (;event,observation)
    end
    frame=UInt8[0 1 1;2 1 0]
    @test T.effect_relation(:pigment,[1],[2])=="pigment-"*T.semantic_hash([[1],[2]])
    @test T.program_effect_relation(:pigment,[1],[2])==T.effect_relation(:pigment,[1],[2])
    changed=UInt8[0 4 4;5 1 0]
    a=observed(1,[frame];id=0)
    b=observed(2,[changed,frame])
    act=Dict("id"=>1)
    input=T.freeze_effect_input(a,act)
    frame[1]=9
    @test T.effect_pixel(input,0,0)==0
    frame[1]=0
    @test_throws ArgumentError T.freeze_effect_input(a,Dict("id"=>6))
    @test_throws ArgumentError T.freeze_effect_input(a,Dict("id"=>6,"x"=>64,"y"=>0))
    @test T.freeze_effect_input(a,Dict("id"=>6,"x"=>31,"y"=>9)).scope.command==(6,31,9)
    @test_throws ArgumentError T.freeze_effect_input(a,Dict("id"=>3))
    @test_throws ArgumentError T.effect_phase(-1)
    final=T.effect_phase()
    phase=T.effect_phase(0)
    @test final!=phase
    function judge(relations;entry=b,end_count=nothing)
        contract=T.freeze_effect_contract(input,relations;end_count)
        return T.judge_effect_relation(contract,a,entry,T.receipt_pattern(a,entry))
    end
    views=T.effect_phase_views(T.receipt_pattern(a,b))
    @test length.(getproperty.(views,:adjacent))==[12,12]
    @test length.(getproperty.(views,:from_before))==[12,0]
    rel(p,rows;closed=true)=T.phase_write_relation(input,p,rows;closed)
    local_writes=[(1,0,4,"w1"),(1,0,4,"w2"),(2,0,4,"w1")]
    local_task=rel(phase,local_writes)
    @test first(local_task.proofs).proof==["w1","w2"]
    v=only(judge([local_task]).verdicts)
    @test v.status=="local_support" && v.score.correct==2 && v.score.outside==[(0,1)]
    @test only(judge([rel(final,local_writes)]).verdicts).score.extra==[(1,0),(2,0)]
    @test only(judge([rel(phase,[(0,1,2,"h"),(1,0,2,"bad")])]).verdicts).score.missing==[(0,1)]
    @test only(judge([rel(phase,[(1,0,2,"bad")])]).verdicts).score.wrong==[(1,0)]
    @test only(judge([rel(final,[])]).verdicts).status=="uncommitted"
    @test only(judge([rel(final,[];closed=false)]).verdicts).status=="incomplete"
    @test only(judge([rel(T.effect_phase(2),[])]).verdicts).status=="missing_phase"
    contested=rel(phase,[local_writes;(1,0,2,"w3")])
    @test only(judge([contested]).verdicts).status=="contested"
    @test length(only(contested.conflicts).options)==2
    whole(i,f)=rel(T.effect_phase(i),[(x-1,y-1,Int(f[y,x]),"law") for x in axes(f,2) for y in axes(f,1)])
    complete=[whole(0,changed),whole(1,frame)]
    @test judge(complete;end_count=2).status=="supported"
    @test judge(complete).status=="undecided"
    @test judge(complete;end_count=3).status=="refuted"
    @test judge(complete;entry=observed(2,[changed,frame];level=1),end_count=2).status=="boundary"
    resized=observed(2,[zeros(UInt8,2,4),frame])
    @test all(v->v.status=="unaligned",judge(complete;entry=resized,end_count=2).verdicts)
    @test_throws ErrorException judge(complete;entry=observed(2,[changed];id=2))
    @test_throws ErrorException judge([local_task,local_task])
    @test_throws ErrorException T.freeze_effect_contract(T.freeze_effect_input(a,Dict("id"=>7)),[local_task])
    @test T.freeze_effect_task([],a,act;frozen=true).trace.reason=="frozen_without_published_method"
    frozen=T.freeze_effect_contract(input,[local_task])
    empty!(local_task.writes)
    @test_throws ErrorException T.judge_effect_relation(frozen,a,b,T.receipt_pattern(a,b))
    t=(;enumerated=true,domain_complete=true,witnesses_complete=true,completion_ref="scope",rows=Dict((1,)=>"x",(2,)=>"y"))
    @test T.output_verdict(t,(1,))==:refuted
    @test T.output_verdict(t,T.EffectRelationTarget([(1,),(2,)]))==:supported
    @test T.output_verdict(t,T.EffectRelationTarget([(1,)]))==:refuted
    @test T.output_verdict(t,T.EffectRelationTarget([];complete=false))==:unknown
    @test T.output_verdict(merge(t,(;rows=Dict())),T.EffectRelationTarget([]))==:supported
    @test T.output_verdict(merge(t,(;domain_complete=false,)),T.EffectRelationTarget([]))==:unknown
end

@testset "按共同前置读取付费，冲突只用可读端口消除" begin
    T=TddESCat
    rows=[(;summary=0,public_key=(x,y),values=(x,y,2x+y),answer=2x+y) for x in 0:1 for y in 0:1]
    ports=[(;cost=1,inputs=["scope"=>3]),(;cost=1,inputs=["scope"=>3]),(;cost=6,inputs=[])]
    solution=T.separate_readings(rows,ports)
    @test solution.status==:solved && solution.selected==[1,2]
    @test T.separate_readings([rows;rows],ports).selected==[1,2]
    @test T.separate_readings(rows,ports;work=T.DiscoveryWork(1)).status==:work_limit
    @test T.separate_readings([rows;merge(first(rows),(;answer=4))],ports).status==:fixed_conflict
    @test T.separate_readings([rows;merge(first(rows),(;answer=4,public_key=(2,2)))],ports).status==:insufficient_reads
    @test_throws ArgumentError T.section_dependencies([ports; (;cost=0,inputs=["scope"=>4])])
    @test all(w->isdisjoint(w.selected,w.cut),solution.witnesses)
end

@testset "派发票据和来源撤回决定下一次可用的多行预测" begin
    T=TddESCat
    function obs(n,x;id=1)
        f=fill(UInt8(1),3,5)
        f[:,x].=2
        action=Dict("id"=>id)
        e=Dict("event_id"=>"s$n","before_ref"=>"s$(n-1)","completion"=>"confirmed",
            "sequence"=>n,"response_blob"=>"raw$n","action"=>action)
        o=T.PublicObservation("ex","session",[f],"NOT_FINISHED",0,2,action,[1,7],false)
        return (;event=e,observation=o)
    end
    function feed(a,b)
        sample=T.MotionExample(b.event["event_id"],a.event["event_id"],1,last(a.observation.frames),
            last(b.observation.frames),Int[],nothing)
        (;sample,action=b.event["action"],effects=(pattern=T.receipt_pattern(a,b),))
    end
    a,b,c,d=obs.(1:4,1:4)
    trials=[feed(a,b),feed(b,c)]
    action=Dict("id"=>1)
    input=T.freeze_effect_input(c,action)
    contract=T.freeze_effect_task(trials,c,action)
    @test length(only(contract.relations).writes)==6
    @test T.evaluate_effect_task(input,only(contract.trace.tasks);chunk=1).relation==only(contract.relations)
    # Only the second training image saw an unoccupied first column.
    # Its three holds lack a second root even though every write is right.
    partial=T.judge_effect_relation(contract,c,d,T.receipt_pattern(c,d))
    @test partial.status=="undecided" && only(partial.verdicts).status=="local_support"
    @test only(partial.verdicts).committed==12 && only(partial.verdicts).score.correct==6
    e=obs(5,5)
    complete=T.freeze_effect_task([trials;feed(c,d)],d,action)
    @test only(complete.relations).full
    @test T.judge_effect_relation(complete,d,e,T.receipt_pattern(d,e)).status=="supported"
    @test !isempty(first(only(contract.trace.tasks).paths).witnesses)
    @test T.freeze_effect_task(trials,c,action;invalid=["s2"]).trace.reason=="need_repetition"
    @test T.freeze_effect_task(trials,c,action).seal==contract.seal
    record=Dict{String,Any}("action"=>action,"before_ref"=>"s3","command_id"=>"c4")
    T.record_effect_task!(record,Dict("action_effect_task_version"=>1),
        (;trials,dependencies=T.DependencyIndex()),c,action)
    choice=(;action,source="read",question="read",control=false)
    ticket=T.receipt_dispatch_inputs(record,"seal","s3",nothing,choice)
    protocol=(;action_effect_task_version=1)
    @test T.check_effect_task_ticket(ticket.decision_record,protocol)===nothing
    @test_throws ErrorException T.check_effect_task_ticket(ticket.decision_record,(;))
    @test_throws ErrorException T.check_effect_task_ticket(Dict(),protocol)
    @test_throws ErrorException T.check_effect_task_ticket(merge(ticket.decision_record,Dict("before_ref"=>"s4")),protocol)
    @test_throws ErrorException T.freeze_effect_contract(input,[only(contract.relations),T.phase_write_relation(input,T.effect_phase(),[])])
    @test T.freeze_effect_task([trials;feed(c,d)],c,action).trace.reason=="need_repetition"
end
