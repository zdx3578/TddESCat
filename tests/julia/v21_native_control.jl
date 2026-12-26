module NativeControlProofs
using Test,TddESCat,Random
include("v21_common_bindings.jl")
const B=SharedBindingTests
const N=TddESCat.NativeActionCategory
const A=TddESCat.AdjacentEffects
const C=TddESCat.CommonControl
const T=TddESCat

function worker_plan(;single=false)
    (;key,image)=B.fixture(2,[3,6,1,2,5,4])
    h=A.CommonHistory()
    pairs=NamedTuple[]
    for (i,part) in enumerate(single ? (:edge,:edge) : (:other,:edge))
        click=key(1,part)
        B.observe!(h,image(i-1),click,image(i))
        push!(pairs,(;command=click,before=vec(image(i-1)),after=vec(image(i))))
    end
    worker=T.ComputeWorker(Cmd([joinpath(@__DIR__,"../../target/release/factor-kernel")]))
    try
        T.declare_compute_backend!(worker,"factor_kernel","atddc",["common_experiment"])
        N.begin_dispatch!()
        options=NamedTuple[]
        obs=(;levels_completed=0,frames=[image(2)],available_actions=[6])
        p=C.attach!(options,C.Memory(),h,obs,B.scene(image(2)),"2",worker,Set{String}();
                    binding_proof=N.binding_proof,binding_mode=single ? :repeated : :observed)
        @test p.status==:offered && p.purpose==:reach && p.command==key(1,:edge)
        @test p.binding_review.work.queries==1 && p.binding_review.accepted==1
        baseline=(;action=T.click_action(key(2,:center)[2:3]),reason="uncovered")
        arb=T.task_arbitration(baseline,nothing,options,nothing,nothing;
            program=false,conditional=false,continuing_contact=false,object_probes=true)
        action=arb.choice.action
        control=C.commitment(p,arb.choice,T.action_key(action))
        @test control.matched==(p.command==T.action_key(action))
        @test control.step==1 && control.plan.answer.status==:yes
        @test !only(filter(x->hasproperty(x,:common_probe),arb.candidates)).control
        @test only(control.plan.shared_bindings).proof.method==:callback
        claim=only(control.plan.shared_bindings)
        @test length(claim.aliases)==(single ? 1 : 2)
        @test get(claim,:evidence,nothing)==(single ? :repeated_coordinate : nothing)
        category=N.certificate()
        @test length(category.bindings)==1 && only(category.bindings).uses==1
        ticket=(;version=T.COMMON_ACTION_VERSION,category,control,before="2",reads=sort!(copy(control.sources)))
        decision=(;action,adjacent_effect=ticket,task_arbitration=arb)
        @test T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(ticket))))==ticket
        if haskey(ENV,"TDDE_BINDING_CASE")
            path=ENV["TDDE_BINDING_CASE"]*(single ? ".single" : "")
            T.atomic_json(path,(;decision,pairs,extent=size(image(2)),session=(;
                native_action_category=N.contract(),common_action_version=T.COMMON_ACTION_VERSION)))
        end
    finally
        close(worker)
    end
end

function exercise()
    rng=MersenneTwister(607)
    @test_throws ErrorException N.binding_proof([1],[1],[1])
    N.with_backend(N.contract()) do
        for n in 1:17
            labels=rand(rng,1:n,n)
            left=Int.(indexin(labels,unique(labels)))
            move=randperm(rng,n)
            right=left[invperm(move)]
            N.begin_dispatch!()
            reply=N.binding_proof(move,left,right)
            @test A.binding_commutes(reply,(;left,right))
            @test Set(zip(reply.left,reply.right))==Set((i,j) for i in 1:n for j in 1:n if left[i]==right[j])
            @test N.binding_proof(copy(move),copy(left),copy(right))==reply
            proof=N.certificate()
            @test only(proof.bindings).uses==2 && proof.version==2
            N.begin_dispatch!()
            @test isempty(N.certificate().bindings) && only(proof.bindings).uses==2
        end
        @test_throws ErrorException N.binding_proof([1,1],[1,2],[1,2])
        @test_throws ErrorException N.binding_proof([2,1],[1,2],[1,2])
        @test_throws ErrorException N.binding_proof([2,1],[3,2],[2,3])
        worker_plan()
        worker_plan(;single=true)
    end
end

@testset "原生共同控件证书随 Rust 仲裁计划签发" begin
    if isnothing(N.contract())
        @test_skip exercise()
    else
        exercise()
    end
end
end
