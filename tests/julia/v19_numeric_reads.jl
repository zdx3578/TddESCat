using Test, TddESCat
include("audit_numeric_reads.jl")

@testset "整数读集按已读行共享且保留补证顺序" begin
    T=TddESCat
    f=T.ScalarFrontier()
    append!(f.order,["early","later","final"])
    meter=(face=(source="common",),calibrated_at="calibration")
    for name in f.order
        f.rows[name]=(;reads=[name,"common"],guard_input=(instance="origin",meters=(meter,)))
    end
    f.role_language["proof"]=(;reads=["guard-role","common"],parent="p")
    f.role_language["input"]=(;reads=["operand","guard-role"],parent="target")
    f.role_language["condition"]=(;reads=["condition","operand"],parent="condition-parent")
    term=T.ScalarProgram(0,("input",))
    state=(slots=Dict("input"=>4),features=Dict("condition"=>1))
    proof=(;literals=(("proof",1),))
    for name in ("alpha","beta","gamma","condition")
        mask=name=="gamma" ? (:positive,:unresolved,:outside) : (:unresolved,:outside,:positive)
        f.claims[(term,((name,1),))]=(;answers=Dict(zip(f.order,mask)),numeric_cover=proof)
    end
    f.claims[(term,())]=(;answers=Dict(zip(f.order,(:unresolved,:outside,:positive))))
    initial=deepcopy(f.claims)
    function results(instance)
        blocks,images=T.numeric_image_batch(f,state,4;instance)
        expected=sort!(unique!([r for image in images for r in image.reads]))
        aggregate=T.numeric_image_reads(blocks)
        @test aggregate==expected && typeof(aggregate)===typeof(expected)
        @test images==T.numeric_images(f,state,4;instance)
        if !isempty(aggregate)
            aggregate[1]="changed"
            @test T.numeric_image_reads(blocks)==expected
            @test all(i->"changed" ∉ i.reads,images)
        end
        images
    end
    byname(rows,name)=only(i for i in rows if i.expression.guard==((name,1),))
    for instance in ("origin","shifted",nothing)
        images=results(instance)
        @test images==NumericReadsAudit.reference(f,state,4;instance)
        @test length(images)==5
        a=byname(images,"alpha")
        b=byname(images,"beta")
        @test a.reads==b.reads && a.reads!==b.reads
        @test a.definitions==b.definitions==["target"] && a.definitions!==b.definitions
        @test a.applicable==T.unknown_truth && byname(images,"condition").applicable==T.proven
        @test only(i for i in images if isempty(i.expression.guard)).reads==["later","common","final","operand","guard-role"]
        if instance=="origin"
            @test a.reads==["later","common","final","early","calibration","guard-role","operand"]
            @test byname(images,"gamma").reads==["early","common","final","later","calibration","guard-role","operand"]
            @test byname(images,"condition").reads==[a.reads;"condition"]
            @test byname(images,"condition").definitions==["target","condition-parent"]
        else
            @test "early" ∉ a.reads && "calibration" ∉ a.reads
        end
        a.reads[1]="corrupt"
        push!(a.definitions,"altered")
        @test b.reads[1]=="later" && b.definitions==["target"]
        @test byname(results(instance),"alpha").reads==b.reads
        @test f.claims==initial && f.rows["later"].reads==["later","common"]
    end
    @test all(i->isnothing(i.value),T.numeric_images(f,T.numeric_state(3),3;instance="origin"))
    f.role_language["proof"].reads[1]="replacement"
    @test "replacement" in byname(results("origin"),"alpha").reads
    empty!(f.claims)
    @test isempty(results("origin"))
end

@testset "缺失行掩码不受历史长度限制，校准仅依合格证明加载" begin
    T=TddESCat
    f=T.ScalarFrontier()
    for i in 1:133
        name="item-$i"
        push!(f.order,name)
        f.rows[name]=(;reads=[name])
    end
    term=T.ScalarProgram(0)
    for i in (1,65,129)
        answers=Dict(k=>:positive for k in f.order)
        answers[f.order[i]]=:unresolved
        f.claims[(term,(("choice-$i",0),))]=(;answers)
    end
    state=T.numeric_state(1)
    blocks,images=T.numeric_image_batch(f,state,1)
    @test T.numeric_image_reads(blocks)==sort!(unique!([r for image in images for r in image.reads]))
    @test images==NumericReadsAudit.reference(f,state,1)
    @test length(images)==3 && all(image->length(image.reads)==132,images)
    @test length(Set(i.reads for i in images))==3
    broken=first(values(f.claims)).answers
    broken["other"]=pop!(broken,"item-3")
    @test_throws KeyError T.numeric_images(f,state,1)
end

@testset "汇总仅读取当前适用声明的来源，保留空集和无定义结果" begin
    T=TddESCat
    for demanded in (false,true), covered in (false,true), attached in (false,true)
        Base.ScopedValues.with(T.NUMERIC_ROLE_DEMAND=>demanded) do
            f=T.ScalarFrontier()
            f.order=["e1","e2"]
            meter=(face=(source="face",),calibrated_at="cal")
            for e in f.order
                f.rows[e]=(;reads=attached ? [e,"common",e] : String[],
                    guard_input=(instance="unit",meters=(meter,)))
            end
            f.role_language["miss"]=(;reads=["unread"],parent="off")
            f.role_language["held"]=(;reads=["excluded"],parent="deferred")
            live=T.ScalarProgram(0,("x",))
            state=(;slots=Dict{String,Int}(),features=Dict("miss"=>0))
            proof=(;literals=(("held",1),))
            answers=Dict("e1"=>:positive,"e2"=>:unresolved)
            f.claims[live,(("miss",1),)]=(;answers,numeric_cover=proof)
            f.claims[live,(("unknown",1),)]=(;answers,numeric_cover=covered ? proof : nothing)
            for instance in ("unit","other",nothing)
                blocks,images=T.numeric_image_batch(f,state,1;instance)
                aggregate=T.numeric_image_reads(blocks)
                @test length(images)==1 && isnothing(only(images).value)
                @test images==NumericReadsAudit.reference(f,state,1;instance)
                previous=sort!(unique!([r for image in images for r in image.reads]))
                @test aggregate==previous && typeof(aggregate)===typeof(previous)
                @test "unread" ∉ aggregate
                @test ("excluded" in aggregate)==(covered && instance=="unit")
                @test ("cal" in aggregate)==(covered && instance=="unit")
            end
        end
    end
end
