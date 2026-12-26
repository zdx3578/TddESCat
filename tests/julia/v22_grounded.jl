module GroundedTests
using TddESCat, Test
const T=TddESCat
const N=T.NativeActionCategory

function trial(drop)
    g=T.DependencyIndex()
    register=(name,paths)->T.register_consumer!(g,name,(;kind=:evidence,proof_paths=paths);reads=["version"])
    register("claim",[["left"],["right"]])
    register("child",[["claim"]])
    register("claim",[["left"],["child"],["right"]])
    T.track_reads!(g,"command",["claim","child"])
    T.track_reads!(g,"outside",["other"])
    prefix=T.pack_cognition(g)
    result=T.revalidate_consumers!(g;withdrawn=drop)
    restored=T.unpack_cognition(T.parse_json(T.JSON.json(prefix)))
    @test T.revalidate_consumers!(restored;withdrawn=drop)==result
    @test restored.invalid==g.invalid && "outside" ∉ g.invalid
    (;result,g.invalid)
end

function registrations()
    restore(g)=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(g))))
    graph=T.DependencyIndex()
    claim=(;kind=:answer,proof_paths=[["left"],["right"]])
    reg(g,owner=claim;reads=["source"],proofs=["clock"])=
        T.register_consumer!(g,"answer",owner;reads,proofs)
    reg(graph)
    T.track_reads!(graph,"command",["answer"])
    T.invalidate_dependents!(graph,["left","right"])
    serial=graph.generation
    reg(graph) # a duplicate is never a new attempt, even after withdrawal
    @test serial==graph.generation && "answer" in graph.invalid
    @test_throws ArgumentError reg(graph,merge(claim,(;changed=true)))
    @test serial==graph.generation && graph.owners["answer"].origin.kind==:answer
    reg(graph,(;kind=:answer,proof_paths=[["right"],["new"]]))
    @test "answer" ∉ graph.invalid && "command" in graph.invalid
    @test restore(graph).invalid==graph.invalid
    # Every declared input is posted, but the recovered origin has dropped
    # obligations. Previously an explicit required vector could hide a read.
    for damage in (:required,:proof,:extra,:path,:empty)
        g=deepcopy(graph)
        o=g.owners["answer"]
        if damage==:required
            filter!(!=("source"),o.origin.required_reads)
        elseif damage==:proof
            filter!(!=("clock"),o.origin.required_reads)
            push!(o.origin.proof_paths,["clock"])
        elseif damage==:extra
            push!(o.reads,"unused")
            T.post_reads!(g,"answer",["unused"])
        elseif damage==:path
            push!(o.origin.proof_paths,["unlisted"])
        else
            push!(o.origin.proof_paths,String[])
        end
        T.track_reads!(g,"recent",["answer"])
        @test Set(["answer","recent"])<=restore(g).invalid
    end
    g=restore(graph)
    T.forget_consumer!(g,"answer")
    reg(g,(;kind=:different);reads=["fresh"],proofs=String[])
    @test "answer" in g.invalid
    graph.invalid
end

function registration_sharing()
    N.begin_dispatch!()
    w=N.CHANNEL[]
    g=T.DependencyIndex()
    calls=w.kernel.sequence
    for i in 1:128
        T.register_consumer!(g,"owner-$i",(;kind=:item,i);reads=["source-$i"])
    end
    @test w.kernel.sequence==calls+1 && length(w.ledger.registrations)==1
    @test length(g.owners)==length(g.readers)==128
    T.invalidate_dependents!(g,["source-2"])
    @test g.invalid==Set(["source-2","owner-2"])
    N.begin_dispatch!()
    @test isempty(w.ledger.registrations)
    T.register_consumer!(g,"owner-129",(;kind=:item,i=129);reads=["source-129"])
    @test w.kernel.sequence==calls+2
    T.register_consumer!(g,"same-source",(;kind=:other);reads=["source-2"])
    @test "same-source" in g.invalid && "owner-129" ∉ g.invalid
    @test w.kernel.sequence==calls+3 && length(w.ledger.registrations)==2
end

function check_reads()
    # Use raw order to distinguish a stopped query from an eager read.
    graph=T.DependencyIndex()
    paths=[["common","left"],["common","right"],["last"]]
    row=(;reads=String[],proofs=String[],origin=(;proof_paths=paths,required_reads=["must"]))
    function ask(must,left,right,last)
        seen=String[]
        votes=Dict("must"=>must,"common"=>true,"left"=>left,"right"=>right,"last"=>last)
        reader=id->begin
            push!(seen,id)
            votes[id]
        end
        result=T.dependency_proof_status(graph,"claim",row,reader)
        result,seen
    end
    @test ask(false,true,true,true)==(:withdrawn,["must"])
    @test ask(nothing,nothing,true,true)==(:recheck,["must","common","left"])
    @test ask(true,true,true,true)==(:preserved,["must","common","left"])
    @test ask(true,false,true,true)==(:preserved,["must","common","left","right"])
    @test ask(true,false,false,nothing)==(:recheck,["must","common","left","right","last"])
    @test ask(true,false,false,false)==(:withdrawn,["must","common","left","right","last"])
    push!(graph.invalid,"common")
    @test ask(true,true,true,false)==(:withdrawn,["must","last"])
    @test ask(true,true,true,true)==(:preserved,["must","last"])
end

@testset "独立外根、必需条件、撤证与同一证据重建" begin
    drops=(["left"],["right"],["right","left"],["version"],["version","right"])
    @test isnothing(N.CHANNEL[])
    frozen=map(trial,drops)
    recovered=registrations()
    @test "claim" ∉ frozen[1].invalid && "command" ∉ frozen[2].invalid
    @test all(t->all(in(t.invalid),("claim","child","command")),frozen[3:end])
    N.with_backend(N.contract()) do
        w=N.CHANNEL[].kernel
        previous=w.sequence
        live=map(trial,drops)
        @test w.sequence>previous && live==frozen
        @test registrations()==recovered
        registration_sharing()
        check_reads()
        for file in ("v21_order_invalidation.jl","v21_dependency_reproof.jl","v21_control_service.jl","v21_control.jl")
            Base.include(Module(),joinpath(@__DIR__,file))
        end
    end
    @test isnothing(N.CHANNEL[])
end
end
