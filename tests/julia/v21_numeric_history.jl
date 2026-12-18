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
