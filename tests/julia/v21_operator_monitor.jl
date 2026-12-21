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
