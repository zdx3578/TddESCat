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
    results(instance)=T.numeric_images(f,state,4;instance)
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
    images=T.numeric_images(f,state,1)
    @test images==NumericReadsAudit.reference(f,state,1)
    @test length(images)==3 && all(image->length(image.reads)==132,images)
    @test length(Set(i.reads for i in images))==3
    broken=first(values(f.claims)).answers
    broken["other"]=pop!(broken,"item-3")
    @test_throws KeyError T.numeric_images(f,state,1)
end
