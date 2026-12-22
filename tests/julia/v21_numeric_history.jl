using Test, TddESCat

@testset "当前数值命令可读，前件只接受紧邻的已结算普通动作" begin
    T=TddESCat
    frame=zeros(UInt8,4,5)
    frame[2,2]=3
    groups=T.public_components(frame)
    key="previous-public-action"
    model=T.EffectModel(:count,T.shape_template(first(groups)),nothing,[0],T.ColorCell[],false)
    relation=(;family=:count,reads=String[],image=(;program="rows"),structure=(;row_program="rows"))
    typed=T.EffectModel(:count,model.template,nothing,[0],model.visibility,false,nothing,
        model.count_domain,model.readings,nothing,relation)
    for (id,history,expected) in ((1,Int[],nothing),(1,[0],nothing),(1,[3,0],nothing),
            (7,[3],nothing),(0,[2],nothing),(1,[3,7],nothing),(6,[7],nothing),
            (1,[0,2],2),(6,[7,3],3),(2,[7,6],6))
        action=id==6 ? Dict("id"=>id,"x"=>1,"y"=>1) : Dict("id"=>id)
        sample=T.MotionExample("e","b",id,frame,frame,history)
        effects=(;live_meters=T.MeterBinding[],effects=NamedTuple[],public_delta=Dict("object_boundary"=>true))
        row=T.numeric_training_row(model,(;sample,action,effects))
        part=T.result_model(model,frame,groups,(),action;history)
        scope=T.numeric_read_contract(model,part)
        @test scope.numeric_history_version==1
        @test row.state==part.numeric_state==scope.state
        @test haskey(row.state.features,key)==!isnothing(expected)
        @test get(row.state.features,key,nothing)==expected
        @test T.scalar_guard([("command",id)],row.state)==T.proven
        @test T.scalar_guard([(key,2)],row.state)==(isnothing(expected) ? T.unknown_truth :
            expected==2 ? T.proven : T.disproven)
        @test haskey(row.state.features,"selected-member")== (id==6)
        @test !haskey(row.state.slots,key)
        value=T.result_model(typed,frame,groups,(),action;history,defer=true)
        @test value.output_inputs.previous_action==expected
        state=T.bound_numeric_state(1,:measurement,frame,groups,(),action;history)
        @test get(state.features,key,nothing)==expected && state.features["command"]==id
    end
end

@testset "数值构造样本的上一动作与当前派发采用同一公开时序" begin
    T=TddESCat
    frame=zeros(UInt8,4,5)
    function packet(ref,id,prev;level=0,guid="s",state="NOT_FINISHED",reset=false,frames=[frame])
        observation=T.PublicObservation("g",guid,frames,state,level,3,Dict("id"=>id),[1,2,3,7],reset)
        return (;event=Dict("event_id"=>ref,"before_ref"=>prev),observation)
    end
    parent=packet("p",2,"start")
    for (prior,expected) in ((packet("a",3,"p"),3),(packet("a",7,"p"),nothing),
            (packet("a",0,"p"),nothing),(packet("a",1,"p";reset=true),nothing),
            (packet("a",3,"p";level=1),nothing),(packet("a",3,"p";guid="other"),nothing),
            (packet("a",1,"p";state="GAME_OVER"),nothing),
            (packet("a",3,"p";frames=[zeros(UInt8,3,5),frame]),nothing))
        events=Dict("a"=>(parent,prior))
        history=[2]
        T.append_command_history!(history,parent,prior)
        @test T.numeric_previous_action(5,history)==expected
        @test T.numeric_receipt_predecessor(5,prior,events)==expected
        @test isnothing(T.numeric_receipt_predecessor(7,prior,events))
        @test isnothing(T.numeric_receipt_predecessor(5,prior,Dict()))
    end
    first_step=packet("a",3,"p";level=1)
    next=packet("b",2,"a";level=1)
    @test T.numeric_receipt_predecessor(5,next,Dict("b"=>(first_step,next)))==2
    @test isnothing(T.numeric_receipt_predecessor(5,next,Dict("b"=>(parent,next))))
end

@testset "倒推候选作用与门控使用同一已结算数值前件" begin
    T=TddESCat
    frame=zeros(UInt8,4,5)
    frame[2,2]=3
    groups=T.public_components(frame)
    # The count succeeds only with a settled predecessor. The separate
    # condition is false at this input, so its producer still needs preparation.
    signature=T.compile_relation_effect(:count).signature
    input=T.relation_atom!(signature,"before-count-value",[("Integer","before")])
    prior=T.relation_atom!(signature,"before-public-action",[("Integer","before")])
    yes=T.pure_scalar_operator!(signature,"true",String[])
    add=T.pure_scalar_operator!(signature,"add",["Integer","Integer"])
    head=T.wire_call(add,T.wire_parameter.([0,1]))
    output=T.expected_rows_operator!(signature,[input,prior],T.output_columns(:count),[head],T.wire_call(yes,[]))
    program=T.render_term(output.term)
    definition=T.relation_definition(program,signature)
    relation=(;family=:count,reads=["training"],image=(;program,signature),structure=(;row_program=program,definition))
    effect=T.EffectModel(:count,T.shape_template(only(filter(g->length(g)==1,groups))),nothing,[2],T.ColorCell[],false,nothing,
        T.CountDomain(),[],nothing,relation)
    rule=T.JointMechanism("counter",1,[effect],[definition["stable_id"]],"training",[],[],[],nothing,nothing)
    guard=T.GuardSearch(T.MotionPredicate[T.HistorySuffix([1,2])],["training"],String[],String[],true,true,1)
    model=T.ActiveMechanism(rule,guard,String[],String[])
    knowledge=T.OnlineKnowledge()
    push!(knowledge.active,model)
    action=Dict("id"=>1)
    selected=T.candidate_evaluation(model,frame,groups,(),action,[3,2])
    @test selected.truth==T.disproven && selected.reason=="learned_condition_false"
    part=only(selected.fragments)
    @test part.expected==part.basis+2
    rows=[(;interface=T.typed_output_interface(effect),operand=T.program_input(part),value=part.expected)]
    goal=T.PublicPreparation("goal",0,[1,2,3],Dict("id"=>2),(;kind=:joint_effect_values,rows),["training"],nothing)
    function needs(history)
        obs=T.PublicObservation("counter","s",[frame],"NOT_FINISHED",0,1,
            Dict("id"=>(isempty(history) ? 0 : last(history))),[1,2,3],false)
        return T.goal_producer_needs(knowledge,goal,obs,history,0,())
    end
    matched=needs([3,2])
    open_goal(what,condition)=T.PublicPreparation(what,0,[1,2,3],Dict("id"=>2),condition,["training"],nothing)
    satisfied=open_goal("satisfied",(;kind=:joint_public_rows,rows=[(1,1,3)]))
    wrong=open_goal("wrong",(;kind=:joint_effect_values,rows=[merge(only(rows),(value=100,))]))
    missing=open_goal("other",(;kind=:joint_public_rows,rows=[(1,1,4)]))
    function batch(goals,mode;history=[3,2],screen=false,audit=nothing)
        obs=T.PublicObservation("counter","s",[frame],"NOT_FINISHED",0,1,Dict("id"=>last(history)),[1,2,3],false)
        trace=T.ExecutionTrace("","offline",ReentrantLock(),"","",0,0,Dict(),Dict())
        result=Base.ScopedValues.with(T.ACTIVE_EXECUTION=>trace) do
            T.goal_producer_batch(knowledge,goals,obs,history,0,();mode,screen,audit)
        end
        return result,trace
    end
    for mode in (:observe,:verify,:reuse)
        targets=[wrong,satisfied,goal,missing,goal]
        result,trace=batch(targets,mode)
        @test getproperty.(result,:goal)==targets
        @test result[2].initial.preparation==T.proven
        @test length.(getproperty.(result,:needs))==[0,0,1,0,1]
        @test result[3].needs==result[5].needs==matched
        @test result[3].needs!==result[5].needs
        @test only(result[3].needs).truth==T.disproven
        stats=T.reuse_summary(trace.reuse[:goal_producer])
        @test stats.first==stats.scopes==1 && stats.requests==4
        @test stats.reused==3*(mode==:reuse) && stats.declined==3*(mode==:observe)
        @test stats.compared==3*(mode==:verify) && stats.invalidations==0
        @test trace.counters["goal_inputs"]==5 && trace.counters["goal_inputs_satisfied"]==1
        @test stats.executions==trace.counters["goal_producer_evaluations"]
        @test stats.requests==trace.counters["goal_producer_applications"]
        audit=T.GoalProducerAudit()
        bounded,v=batch(targets,mode;screen=true,audit)
        @test bounded==result
        @test only(only(values(audit.profiles)).exclusions).reason==:missing_patch
        @test getproperty.(only(audit.evaluations).bindings,:target)==[3,5]
        @test only(audit.evaluations).typed && !only(audit.evaluations).projected
        @test v.counters["goal_filter_pairs"]==4 && v.counters["goal_filter_retained"]==3
        @test v.counters["goal_filter_excluded"]==0 && v.reuse[:goal_producer].requests==3
        rejected,w=batch([missing],mode;screen=true)
        @test w.counters["goal_filter_excluded"]==w.counters["goal_filter_rules"]==1
        @test isempty(w.reuse) && isempty(only(rejected).needs)
        changed,t=batch(targets,mode;history=[3,1])
        @test all(row->isempty(row.needs),changed)
        @test t.reuse[:goal_producer].first==1
    end
    for goals in ([satisfied],T.PublicPreparation[])
        result,trace=batch(goals,:reuse)
        @test length(result)==length(goals) && all(row->isempty(row.needs),result)
        @test isempty(trace.reuse)
    end
    @test length(matched)==1
    if !isempty(matched)
        need=only(matched)
        @test need.truth==T.disproven && need.establishes==[:preparation]
        @test only(need.contract.rows).value==part.expected && need.action==action
    end
    for history in (Int[],[0],[2,7],[3,1],[1,2])
        @test isempty(needs(history))
    end
end
