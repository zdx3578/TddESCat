using TddESCat,Test

@testset "同一解释下比较开放端点、结算次序和覆盖余量" begin
    T=TddESCat
    span(a,b;scope="a",clock="response",unit="phase",kw...)=T.temporal_window(scope,clock,unit,a,b;kw...)
    read=T.temporal_reading
    for i in (true,false),j in (true,false)
        a=span(0,4;finish_closed=i)
        b=span(4,5;start_closed=j)
        @test read(a,b).overlap==(i && j ? T.proven : T.disproven)
        @test read(a,span(0,4;finish_closed=j)).covers==(i || !j ? T.proven : T.disproven)
        @test read(span(0,4;start_closed=i),span(0,4;start_closed=j)).covers==(i || !j ? T.proven : T.disproven)
    end
    overlap=read(span(2,6),span(1,5))
    @test overlap.overlap==overlap.deadline==T.proven && overlap.covers==T.disproven && overlap.opening== -1
    for i in (0,1,2,nothing)
        answer=read(span(0,4;finish_order=i),span(1,4;finish_order=1))
        @test answer.margin==0 && answer.deadline==answer.covers==
            (isnothing(i) ? T.unknown_truth : i==0 ? T.disproven : T.proven)
    end
    @test read(span(0,4;finish_closed=false,finish_order=2),span(0,4;finish_order=1)).covers==T.proven
    @test read(span(3,3),span(3,3)).covers==T.proven
    for invalid in (span(4,2),span(2,2;start_closed=false),span(false,4),span(0,4;finish_order=true),
            span(0,4;finish_closed=1),span(0,4;clock="unknown"),span(0,4;unit=""),nothing)
        @test read(invalid,span(1,3)).covers==T.unknown_truth
    end
    @test read(span(0,5;clock="UNKNOWN"),span(1,4;clock="UNKNOWN")).covers==T.unknown_truth
    @test_throws ArgumentError T.sampled_coverage("test","response","phase",[true],false,0)
    @test T.sampled_coverage("test","response","phase",[1],0,0).status==:unknown
    @test read(span(0,5),span(1,4;scope="b")).reason==:different_interpretation
    @test read(span(typemin(Int),typemax(Int)),span(typemin(Int),typemin(Int))).margin==
        big(typemax(Int))-typemin(Int)
    mapping=(;scope="a",from_clock="move",from_unit="move",to_clock="response",to_unit="phase",
        lower=0,upper=3,numerator=2,denominator=1,offset=1,preserves_order=true,reads=["clock-proof"])
    mapped(m)=read(span(0,3;clock="move",unit="move"),span(1,6);mapping=m)
    @test mapped(mapping).covers==T.proven && mapped(mapping).margin==1
    for bad in (nothing,(;scope="b"),(;preserves_order=false),(;upper=2),(;denominator=4),
            (;reads=String[]),(;numerator=0),(;to_clock="move"))
        @test mapped(isnothing(bad) ? bad : merge(mapping,bad)).reason==:unmapped_clock
    end
    paths=[(;available=span(0,5),required=span(1,4)),
           (;available=span(0,9;scope="b"),required=span(1,8;scope="b"))]
    answer=T.temporal_alternatives(paths;complete=true)
    @test answer.truth==T.proven && answer.lower==1
    @test isnothing(T.temporal_alternatives(paths).lower)
    @test isnothing(T.temporal_alternatives([paths;paths];complete=true).lower)
    broken=[paths[1],merge(paths[2],(;required=span(1,10;scope="b")))]
    @test T.temporal_alternatives(broken;complete=true).truth==T.unknown_truth
    @test T.temporal_alternatives(broken;complete=true).lower== -1
    @test T.temporal_alternatives(broken[2:2];complete=true).truth==T.disproven
    crossed=[(;available=paths[1].available,required=paths[2].required)]
    @test isnothing(T.temporal_alternatives(crossed;complete=true).lower)
    row=T.parse_json(T.JSON.json((;paths[1]...,margin=1)))
    for op in (:overlap,:covers,:deadline)
        rules=T.order_constraints((),[(op,"available","required")])
        @test T.assignment_truth(row,rules)==T.proven
    end
    @test T.constraint_truth(row,(:time_margin,"available","required","margin"))==T.proven
    row["margin"]=true
    @test T.constraint_truth(row,(:time_margin,"available","required","margin"))==T.unknown_truth
    # The order index must retain the same pair in both the exact join
    # and a resumed scan, and drop the proof after source withdrawal.
    index=T.AssociationOrders()
    tick=T.order_value(:time,"phases",[0,1])
    for (i,path) in enumerate(paths)
        data=T.parse_json(T.JSON.json((;path...,margin=1)))
        T.revise_order!(index,"alternative-$i",tick,data;reads=["read-$i"])
    end
    T.close_order_domain!(index,tick.axis,tick.domain)
    run(;kw...)=T.query_orders(index,[(;value=tick)];constraints=[
        (:covers,"available","required"),(:time_margin,"available","required","margin")],kw...)
    @test run().complete && length(run().rows)==2
    cut=run(compressed=false,max_work=1)
    @test cut.status==:partial && run(compressed=false,cursor=cut.cursor).rows==run().rows
    T.invalidate_order_read!(index,"read-1")
    @test run(compressed=false,cursor=cut.cursor).status==:invalidated
    @test !run().complete && only(run().rows)["available"]["scope"]=="b"
    @test only(run().unknown)["available"]["scope"]=="a"
    left=Dict("left"=>row["available"])
    right=Dict("right"=>T.parse_json(T.JSON.json(paths[2].required)))
    @test T.constraint_truth(merge(left,right),(:covers,"left","right"))==T.unknown_truth
    scope=Dict{String,Any}("a"=>1,"b"=>2,"c"=>2,"d"=>3,"clock"=>"unknown")
    @test T.constraint_truth(scope,(:overlap,"a","b","c","d","clock","clock"))==T.unknown_truth
end

@testset "原始响应时钟上的持续时间与端点分开结算" begin
    T=TddESCat
    function scene(point)
        pixels=zeros(UInt8,8,12)
        pixels[4:6,6].=3
        if !isnothing(point)
            x,y=point
            pixels[y+1,x+1:x+2].=2
        end
        return pixels
    end
    observation(path,id)=T.PublicObservation("g","s",scene.(path),"NOT_FINISHED",0,2,Dict("id"=>id),[1,2],false)
    p=(1,4)
    before=observation([p],1)
    model=T.SpatialLearning()
    model.role=T.ColorCell[(0,0,0x02),(1,0,0x02)]
    model.role_reads=["early","source"]
    scope=T.spatial_probe_version(T.spatial_probe_scope(before,p),model.role,model.orientations)
    proposal=(;probe_scope=scope,id=2,role=p,reads=model.role_reads,destination=nothing)
    query=T.spatial_probe_contract(model,proposal,before,"source")
    @test query.occupation_version==2
    answer(path;q=query)=T.spatial_probe_answer(q,before,observation(path,2))
    across=(4,1)
    landed=(8,4)
    motion=[across,landed,(9,4)]
    result=answer(motion)
    @test result.status==:resolved && result.observed.occupation.timing.status==:covered
    ref=only(result.observed.occupation.references)
    @test ref.time_coverage.status==:covered && ref.time_coverage.margin_lower==1
    @test ref.time_coverage.required.finish==1 && ref.time_coverage.available.finish==2
    gap=[across,nothing,landed]
    held=answer(gap)
    @test held.status==:pending && held.observed.first_landing==across && held.observed.final.point==landed
    @test held.observed.occupation.timing.missing==[1]
    @test only(held.observed.occupation.references).time_coverage.reason==:missing_binding
    old=answer(gap;q=merge(query,(;occupation_version=1)))
    @test old.status==:resolved && !hasproperty(old.observed.occupation,:timing)
    directed=merge(query,(;forecast=(destination=landed,orientation=nothing)))
    @test answer(gap;q=directed).observed.forecast_agreement==:supported
    @test answer(gap;q=directed).status==:resolved
    @test only(answer([landed]).observed.occupation.references).time_coverage.reason==:unsampled
    split=only(answer([across,landed,across,landed]).observed.occupation.references).time_coverage
    @test split.status==:refuted && split.failed==[1] && isnothing(split.margin_lower)
    @test_throws ArgumentError answer(motion;q=merge(query,(;occupation_version=true)))
    @test_throws ArgumentError T.occupation_program(query,scene(p),scene.(motion),
        reverse(result.observed.phases),:continuous)
end

@testset "每条接触准备分支逐命令维持，不能借用兄弟结束证据" begin
    T=TddESCat
    Node=T.PolicyNode{Int,Int,String}
    leaf(i)=Node(Set([i]),nothing,Dict(),Dict())
    step(i,branches)=Node(Set([i]),1,branches,Dict())
    tree=step(1,Dict("left"=>step(2,Dict("finish"=>leaf(4))),"right"=>leaf(3)))
    rows=NamedTuple[(;maintain=true,settled=i>=3) for i in 1:4]
    check(;phase="command_boundary")=T.obligation_certificate(tree,(;scope=(;phase),rows))
    @test check()
    @test !check(phase="response_phase")
    for state in (1,2,3,4),value in (false,nothing)
        saved=rows[state]
        rows[state]=merge(saved,(;maintain=value))
        @test !check()
        rows[state]=saved
    end
    rows[4]=(;maintain=true,settled=false)
    @test !check()
    rows[4]=(;maintain=true,settled=true)
    tree.branches["right"]=step(3,Dict())
    @test !check()
end
