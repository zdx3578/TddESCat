if !isdefined(@__MODULE__,:SharedBindingTests)
    Base.include(@__MODULE__,joinpath(@__DIR__,"v21_common_bindings.jl"))
end
module RepeatedBindingTests
using Test
using ..SharedBindingTests: T,A,C,fixture,scene,observe!,certificate

function evaluate(history,image;repeated=true,invalid=Set{String}(),proof=certificate)
    menu=[6]
    bind=C.legal_bindings(menu,scene(image))
    coordinates=C.observed_coordinates(history,bind;repeated)
    C.representative_model(history,image,menu,keys(bind);repeated,coordinates,invalid,binding_proof=proof)
end

@testset "单一实测坐标需不同输入，保持非代表权限，遇无变化撤证" begin
    for swap in (false,true),scale in (2,4)
        (;key,image)=fixture(scale,[3,6,1,2,5,4];swap,offset=3)
        h=A.CommonHistory()
        k=key(1,:edge)
        observe!(h,image(0),k,image(1))
        @test isempty(evaluate(h,image(1)).certified)
        observe!(h,image(1),k,image(2))
        @test isempty(evaluate(h,image(2);repeated=false).certified)
        item=only(evaluate(h,image(2)).certified)
        @test item.command==k && item.mode==:coordinate
        @test item.evidence==:repeated_coordinate && item.aliases==[k] && item.sources==["1","2"]
        @test item.representative!=k && k[2:3] in item.button
        @test isempty(evaluate(h,image(2);invalid=Set(["1"])).certified)
        @test isempty(h.shared_scopes)
        @test isempty(evaluate(h,image(2);proof=(args...)->nothing).certified)
        @test isempty(evaluate(h,image(1)).certified)
        @test !isempty(h.shared_scopes)
        off=deepcopy(h)
        observe!(off,image(2),key(2,:edge),image(2))
        @test !isempty(off.shared_scopes)
        gap=deepcopy(h)
        observe!(gap,image(2),key(1,:gap),image(2))
        @test isempty(gap.shared_scopes)
        observe!(h,image(2),k,image(2))
        @test isempty(evaluate(h,image(2)).certified)
        @test isempty(h.shared_scopes)
    end
end

@testset "重复实测仍需同一控件和原始来源，不能升格为代表点" begin
    (;key,image)=fixture(2,[3,6,1,2,5,4])
    h=A.CommonHistory()
    k=key(1,:edge)
    observe!(h,image(0),k,image(1))
    observe!(h,image(1),k,image(2))
    worker=T.ComputeWorker(Cmd([joinpath(@__DIR__,"../../target/release/factor-kernel")]))
    try
        T.declare_compute_backend!(worker,"factor_kernel","atddc",["common_experiment"])
        obs=(;levels_completed=0,frames=[image(2)],available_actions=[6])
        for mode in (:exact,:representative,:observed)
            offers=NamedTuple[]
            p=C.attach!(offers,C.Memory(),h,obs,scene(image(2)),"2",worker,Set{String}();binding_mode=mode)
            @test p.status==:no_question && isempty(offers)
        end
        book=C.Memory()
        offers=NamedTuple[]
        p=C.attach!(offers,book,h,obs,scene(image(2)),"2",worker,Set{String}();
            binding_mode=:repeated,binding_proof=certificate)
        @test p.status==:offered && p.purpose==:reach && p.command==k
        option=only(offers)
        @test option.probe==:coordinate && option.reason=="retest_observed_coordinate" && isnothing(option.goal)
        @test C.measured_coordinate(option,k)
        claim=option.common_probe.binding
        change(x)=merge(option,(;common_probe=merge(option.common_probe,(;binding=merge(claim,x)))))
        @test !C.measured_coordinate(change((;aliases=[k,key(1,:other)])),k)
        @test !C.measured_coordinate(change((;sources=["2"])),k)
        @test !C.measured_coordinate(change((;evidence=:other)),k)
        @test !C.measured_coordinate(option,key(1,:center))
        baseline=(;action=T.click_action(key(2,:center)[2:3]),reason="uncovered")
        arb=T.task_arbitration(baseline,nothing,[option],nothing,nothing;
            program=false,conditional=false,continuing_contact=false,object_probes=true)
        selected=only(x for x in arb.candidates if hasproperty(x,:common_probe))
        @test !selected.control && selected.source==:intervention
        issued=C.commitment(p,option,k)
        score=C.settle(issued,A.action_frame_diff("3","2",k,image(2),[image(3)]),[image(3)])
        @test score.continuation && !score.advanced
        C.feedback!(book,issued,score)
        observe!(h,image(2),k,image(3))
        updated=merge(obs,(;frames=[image(3)]))
        followup=C.attach!(NamedTuple[],book,h,updated,scene(image(3)),"3",worker,Set{String}();
            binding_mode=:repeated,binding_proof=certificate)
        @test followup.purpose==:continue && followup.id==issued.id
        revoked=C.attach!(NamedTuple[],book,h,updated,scene(image(3)),"3",worker,Set(["1"]);
            binding_mode=:repeated,binding_proof=certificate)
        @test revoked.status==:withdrawn && isnothing(book.live)
    finally
        close(worker)
    end
end
end
