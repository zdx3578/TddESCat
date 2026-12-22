using Test, TddESCat

@testset "成员反驳只重开可分离的新条件且独立核实其前驱" begin
    T=TddESCat
    idx=T.DependencyIndex()
    known=Set{String}()
    groups=Dict("e$i"=>"g$i" for i in 1:12)
    function scene(left,a,b;command=1)
        frame=zeros(UInt8,6,14)
        frame[3:4,left+1:11].=3
        frame[1,1]=a
        frame[1,4]=b
        T.PublicObservation("g","s",[frame],"NOT_FINISHED",0,1,Dict("id"=>command),[1,2,7],false)
    end
    event(i,cmd)=Dict{String,Any}("before_ref"=>"e$(i-1)","event_id"=>"e$i","sequence"=>i,
        "action"=>Dict("id"=>cmd),"response_blob"=>"b$i","completion"=>"confirmed")
    function propose(ix,frame,i;cmd=1,omit=())
        T.member_forecast(ix,known,frame,"e$(i-1)",Dict("id"=>cmd);revise=true,omit)
    end
    frames=[scene(0,4,5),scene(1,4,5),scene(2,6,7),scene(2,4,5),scene(2,4,5;command=2),scene(3,4,5)]
    history=T.member_history()
    history.groups["e1"]="g1"
    for i in 2:5
        a=i==5 ? 2 : 1
        e=event(i,a)
        b,f=frames[i-1],frames[i]
        d=propose(idx,b,i;cmd=a)
        result=T.settle_members!(idx,b,f,e,groups,d;revise=true)
        if i==4
            @test only(result.answers).result=="refuted"
            @test length(result.retired)==1
        end
        decision=Dict{String,Any}("unclaimed_version"=>6)
        isnothing(d) || (decision["member_forecast"]=d)
        audit=Dict("coverage"=>Dict("confirmation_group"=>groups["e$i"]),"member_concepts"=>result)
        T.verify_member_record!(history,b,f,e,decision,audit)
    end
    @test isnothing(T.verify_member_index(idx,history))
    @test isnothing(T.member_forecast(idx,known,frames[5],"e5",Dict("id"=>1)))
    read=propose(idx,frames[5],6)
    @test read.active==1 && length(read.readings)==1
    test=only(read.reopenings)
    @test test.status=="reopened" && test.distinct==2
    @test [c.ink for c in test.columns]==[4,5]
    @test T.member_reads(read)==["e1","e2","e3","e4"]
    @test only(only(read.readings).proofs).revision==T.semantic_hash(test)
    for column in [4,5]
        weaker=propose(idx,frames[5],6;omit=(column,))
        @test only(weaker.reopenings).status=="reopened"
        @test only(weaker.readings).partition==only(read.readings).partition
        @test only(weaker.readings).reader!=only(read.readings).reader
    end
    for (frame,omit,reason) in [(frames[5],(4,5),"inseparable"),(scene(2,6,7),(),"excluded"),
                                (scene(2,4,7),(),"ambiguous")]
        changed=propose(idx,frame,6;omit)
        @test only(changed.reopenings).status==reason && isempty(changed.readings)
    end
    action=Dict("id"=>1)
    record=Dict{String,Any}("unclaimed_version"=>6,"member_forecast"=>read,"command_id"=>"c6",
        "before_ref"=>"e5","action"=>action)
    choice=(;action,source=:base,question="q",control=false)
    ticket=T.receipt_dispatch_inputs(record,"hash","e5",nothing,choice).decision_record
    @test isnothing(T.check_member_permissions(idx,ticket,action,"e5";obs=frames[5]))
    @test_throws ErrorException T.check_member_permissions(idx,ticket,action,"e5";obs=scene(2,4,7))
    @test_throws ErrorException T.check_member_permissions(idx,Dict("unclaimed_version"=>6),action,"e5";obs=frames[5])
    @test_throws ErrorException T.check_member_permissions(idx,ticket,action,"e5")
    @test T.check_scoped_dispatch(T.parse_json(T.JSON.json(record)),ticket)==0
    for ref in ("e1",T.member_area_key("e4"),first(test.sources).id)
        withdrawn=deepcopy(idx)
        T.invalidate_dependents!(withdrawn,[ref])
        probe=propose(withdrawn,frames[5],6)
        @test isnothing(probe) || isempty(probe.readings)
        @test_throws ErrorException T.check_member_permissions(withdrawn,ticket,action,"e5";obs=frames[5])
        @test_throws ErrorException T.settle_members!(withdrawn,frames[5],frames[6],event(6,1),groups,read;revise=true)
    end
    @test read==propose(idx,frames[5],6)
    for (group,status) in [("g1","shared_group"),("g4","shared_group"),("g5","shared_group"),
                           (nothing,"missing_group"),("g6","outside_revision")]
        gs=Dict{String,Union{Nothing,String}}(groups)
        gs["e6"]=group
        payment=T.settle_members!(deepcopy(idx),frames[5],frames[6],event(6,1),gs,read;revise=true)
        @test only(payment.answers).groups==[status]
        @test only(payment.answers).independent==(group=="g6")
    end
    # Version 7 keeps the complete answer alongside its exact, retractable
    # search restriction. A paid success from a shared group never owns it.
    function advance(ix,i,prev,next,cmd=1;gs=groups)
        frozen=T.member_forecast(ix,known,prev,"e$(i-1)",Dict("id"=>cmd);revise=true,reuse=true)
        result=T.settle_members!(ix,prev,next,event(i,cmd),gs,frozen;revise=true,reuse=true)
        return frozen,result
    end
    for group in ("g5","g2",nothing)
        gs=Dict{String,Union{Nothing,String}}(groups)
        gs["e6"]=group
        _,payment=advance(deepcopy(idx),6,frames[5],frames[6];gs)
        @test !hasproperty(payment,:methods)
    end
    ablated=deepcopy(idx)
    frozen,first_use=advance(ablated,6,frames[5],frames[6])
    method=only(first_use.methods)
    @test method.parent===nothing && method.event=="e6"
    @test method.columns==[(ink=4,area=1),(ink=5,area=1)]
    @test method.id==T.member_method_key(Base.structdiff(method,(;id=nothing)))
    @test T.settle_members!(ablated,frames[5],frames[6],event(6,1),groups,frozen;revise=true,reuse=true)==first_use
    @test_throws ErrorException T.settle_members!(ablated,frames[5],frames[6],event(6,1),groups,frozen;revise=true)
    @test !hasproperty(only(propose(ablated,frames[6],7).reopenings),:reuse)
    next=scene(3,4,5;command=2)
    advance(ablated,7,frames[6],next,2)
    function again(ix;obs=next,omit=())
        T.member_forecast(ix,known,obs,"e7",action;revise=true,reuse=true,omit)
    end
    chosen=again(ablated)
    routing=only(chosen.reopenings).reuse
    @test routing.method==method.id && routing.event==method.event
    @test routing.checked==2 && routing.eligible==2
    @test only(chosen.readings).partition==only(propose(ablated,next,8).readings).partition
    for s in (next,scene(3,4,7;command=2),scene(3,6,7;command=2))
        a=only(again(ablated;obs=s).reopenings)
        @test Base.structdiff(a,(;reuse=nothing))==only(propose(ablated,s,8).reopenings)
    end
    @test !hasproperty(only(again(ablated;omit=(4,)).reopenings),:reuse)
    @test only(again(ablated;omit=(4,5)).reopenings).status=="inseparable"
    before_use=deepcopy(ablated)
    restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(ablated))))
    @test again(restored)==chosen
    forged=deepcopy(before_use)
    empty!(forged.owners[method.id].origin.data.columns)
    @test_throws ErrorException again(forged)
    for altered in (:counts,:groups)
        cut=deepcopy(before_use)
        origin=cut.owners[T.member_area_key("e6")].origin
        if altered==:counts
            origin.counts[9]=1
        else
            origin.groups[2]="foreign"
        end
        @test_throws ErrorException again(cut)
    end
    record7=merge(record,Dict("unclaimed_version"=>7,"member_forecast"=>chosen,"before_ref"=>"e7"))
    @test isnothing(T.check_member_permissions(ablated,record7,action,"e7";obs=next))
    for root in (method.id,method.example,"e6",T.member_area_key("e6"))
        cut=deepcopy(before_use)
        T.invalidate_dependents!(cut,[root])
        @test method.id in cut.invalid
        @test again(cut)==propose(cut,next,8)
        @test_throws ErrorException T.check_member_permissions(cut,record7,action,"e7";obs=next)
        @test_throws ErrorException T.settle_members!(cut,next,scene(4,4,5),event(8,1),groups,chosen;revise=true,reuse=true)
    end
    unrelated=deepcopy(before_use)
    T.invalidate_dependents!(unrelated,["unused"])
    @test again(unrelated)==chosen
    _,second_use=advance(ablated,8,next,scene(4,4,5))
    descendant=only(second_use.methods)
    @test descendant.parent==method.id
    T.invalidate_dependents!(ablated,[method.id])
    @test descendant.id in ablated.invalid
    @test descendant.example ∉ ablated.invalid && method.example ∉ ablated.invalid
    @test !hasproperty(only(T.member_forecast(ablated,known,scene(4,4,5),"e8",action;
        revise=true,reuse=true).reopenings),:reuse)
    # Rebuild the method and validate its reverse edges from independent receipts.
    trace=deepcopy(history)
    decision7=merge(record,Dict("unclaimed_version"=>7))
    check7=Dict("coverage"=>Dict("confirmation_group"=>"g6"),"member_concepts"=>first_use)
    T.verify_member_record!(trace,frames[5],frames[6],event(6,1),decision7,check7)
    genuine=deepcopy(idx)
    advance(genuine,6,frames[5],frames[6])
    @test isnothing(T.verify_member_index(genuine,trace))
    delete!(genuine.readers[method.example],method.id)
    @test_throws ErrorException T.verify_member_index(genuine,trace)
    # Once a negative has the very same inputs no separator may silently survive.
    lost=deepcopy(idx)
    fail=T.settle_members!(lost,frames[5],scene(2,4,5),event(6,1),groups,read;revise=true)
    @test only(fail.answers).result=="refuted"
    @test only(propose(lost,scene(2,4,5),7).reopenings).status=="inseparable"
    paid=T.settle_members!(idx,frames[5],frames[6],event(6,1),groups,read;revise=true)
    @test only(paid.answers).result=="supported"
    @test T.settle_members!(idx,frames[5],frames[6],event(6,1),groups,read;revise=true)==paid
    @test_throws ErrorException T.settle_members!(idx,frames[5],frames[6],event(6,1),groups,read)
    receipt=Dict("coverage"=>Dict("confirmation_group"=>"g6"),"member_concepts"=>paid)
    T.verify_member_record!(history,frames[5],frames[6],event(6,1),record,receipt)
    @test isnothing(T.verify_member_index(idx,history))
    idx.owners[T.member_area_key("e4")].origin.counts[4]=1
    @test_throws ErrorException T.verify_member_index(idx,history)
end
