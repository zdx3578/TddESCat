using Test, TddESCat

@testset "端点有限像只复用同一原始输入，每个坐标独立重绑和核对" begin
    T=TddESCat
    frame=zeros(UInt8,6,9)
    frame[2,2]=0x03
    frame[3,2]=0x03
    frame[2,3]=0x02
    frame[3,3]=0x04
    view=T.EndpointView(frame,T.public_components(frame))
    for operation in (("copy",1,0),("lookup",1,0,(2,5),(4,7)),
                      ("joint_lookup",1,0,(0,1),(2,3,4),(4,0,6)))
        image=T.compile_support_image(operation)
        proof=(;row_image=image)
        inputs=IdDict{Any,NamedTuple}()
        rule=T.SupportTransform(3,0,[T.support_selector("color")],operation,false)
        function read(origin,ref;cache=inputs,selected=rule)
            T.support_image_input(selected,view,origin,proof,ref;support_inputs=cache)
        end
        trace=NamedTuple[]
        Base.ScopedValues.with(T.RELATION_REQUEST_TRACE=>trace) do
            @test read((0,0),"a")==read((0,0),"a";cache=nothing)
            slot=inputs[image]
            shifted=read((2,3),"a")
            @test shifted==read((2,3),"a";cache=nothing)
            @test inputs[image].evaluation===slot.evaluation
            @test shifted!==read((2,3),"a")
            @test length(trace)==5
            @test all(row->row.result==trace[1].result && row.context==trace[1].context &&
                row.occurrences==trace[1].occurrences,trace)
            # A different before reference must not reuse the original witnesses.
            @test read((2,3),"b")==read((2,3),"b";cache=nothing)
            @test inputs[image].evaluation!==slot.evaluation
            @test inputs[image].prepared===slot.prepared
            slot=inputs[image]
            # An offset pixel changes a binding without changing the selected set.
            frame[2,3]=0x04
            @test read((2,3),"b")==read((2,3),"b";cache=nothing)
            @test inputs[image].evaluation!==slot.evaluation
            frame[2,3]=0x02
            altered=T.SupportTransform(3,0,[T.support_selector("coordinate";dx=1,dy=1)],operation,false)
            @test read((0,0),"a";selected=altered)==read((0,0),"a";selected=altered,cache=nothing)
            @test read((0,1),"a";selected=altered)==read((0,1),"a";selected=altered,cache=nothing)
            @test read((0,4),"a";selected=altered)===nothing
        end
    end
end

@testset "作用像区分部分证据、原地修订和不同程序" begin
    T=TddESCat
    cache=IdDict{Any,NamedTuple}()
    image=T.compile_support_image(("copy",1,0))
    rows=Tuple[(0,0,2)]
    read_image(i,complete)=T.support_image_table!(cache,i,rows,"source",nothing,complete)
    a=read_image(image,true)
    first_input=cache[image].evaluation
    b=read_image(image,false)
    @test a.domain_complete && !b.domain_complete
    @test first_input!==cache[image].evaluation
    second=cache[image].evaluation
    rows[1]=(0,0,4)
    c=read_image(image,false)
    @test (0,0,4) in keys(c.rows) && (0,0,2) ∉ keys(c.rows)
    @test second!==cache[image].evaluation
    other=deepcopy(image)
    @test T.same_relation(c,read_image(other,false))
    @test cache[image].evaluation!==cache[other].evaluation
    @test length(cache)==2
end

@testset "条件表、程序内容与证据撤回各自生效" begin
    T=TddESCat
    cache=IdDict{Any,NamedTuple}()
    image=T.compile_support_image(("lookup",0,0,(2,7)))
    other=deepcopy(image)
    rows=Tuple[(0,0,2)]
    predict(i,cases)=T.support_image_table!(cache,i,rows,"first",cases,true)
    old=predict(image,((2,7),))
    stable=predict(other,((2,7),))
    @test T.same_relation(old,stable)
    @test (0,0,7) in keys(old.rows)
    T.withdraw_relation_premises!(cache[other].evaluation,["first"])
    @test isempty(T.live_relation_table(cache[other].evaluation,stable).rows)
    @test T.same_relation(old,predict(image,((2,7),)))
    @test (0,0,1) in keys(predict(image,((2,1),)).rows)
    old_compiled=cache[image].prepared
    image.signature["signature_id"]="updated-support-image"
    @test (0,0,1) in keys(predict(image,((2,1),)).rows)
    @test cache[image].prepared!==old_compiled
    image.signature["schema_version"]=0
    @test_throws ErrorException predict(image,((2,1),))
end
