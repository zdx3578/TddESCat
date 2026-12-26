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

function qualification_changes(native)
    g=T.DependencyIndex()
    changes=NamedTuple[]
    definition=(;owner=:relation,identity="test")
    scope=T.response_digest(definition)
    use=(;definition,scope,grant=nothing,question="task",before_ref="before",training=["training"])
    evidence=(;scope,event="validated",group="outside",status=:supported,source_outside=true,
        proof_paths=[(;reads=["training","validation"])])
    event=Dict{String,Any}("sequence"=>2,"event_id"=>"validated","response_blob"=>"frame")
    apply(u,e,f;learn=true)=T.apply_control_evidence!(g,u,e,f;changes,learn)
    @test isnothing(apply(use,evidence,event;learn=false).admitted)
    @test isnothing(apply(use,merge(evidence,(;source_outside=false)),event).admitted)
    @test isnothing(apply(use,merge(evidence,(;proof_paths=NamedTuple[],)),event).admitted)
    @test isempty(g.owners) && isempty(changes)
    @test_throws ErrorException apply(use,merge(evidence,(;scope="other",)),event)
    @test_throws ErrorException apply(use,merge(evidence,(;event="other",)),event)
    grant=apply(use,evidence,event).admitted
    @test T.active_control_grant(g,scope)==grant
    other=merge(event,Dict("event_id"=>"counter","sequence"=>3))
    bad=merge(evidence,(;event="counter",status=:refuted))
    forged=merge(use,(;grant=merge(grant,(;proof="forged",))))
    @test_throws ErrorException apply(forged,bad,other)
    @test T.active_control_grant(g,scope)==grant
    valid=merge(use,(;grant,))
    @test apply(valid,bad,other).withdrawal.grant==grant.id
    @test isnothing(T.active_control_grant(g,scope))
    g=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(g))))
    generation=g.generation
    previous=native ? N.CHANNEL[].kernel.sequence : 0
    @test isnothing(apply(use,evidence,event).admitted)
    @test isnothing(apply(valid,bad,other).withdrawal)
    @test length(changes)==2 && g.generation==generation
    native && @test N.CHANNEL[].kernel.sequence==previous+2
    @test isnothing(T.active_control_grant(g,scope))
    old=g
    g=T.DependencyIndex()
    @test !isnothing(apply(use,bad,other).rejection)
    @test isnothing(apply(use,bad,other).rejection)
    @test isnothing(apply(use,evidence,event).admitted)
    old.invalid,changes,g.owners[scope].origin.withdrawal
end

function scoped_sources(native)
    pending=(;id="first",scope="control",proof="proof",reader="r",purpose="control",sequence=10,
        group="one",eligible=true,outcome=:awaiting_successor)
    paid=merge(pending,(;id="second",sequence=11,group="two",outcome=:supported,resolves="first"))
    negative=merge(pending,(;id="third",sequence=12,group="other",outcome=:refuted))
    reduce=T.reduce_scoped_facts
    @test reduce([]).status==:unresolved
    @test reduce([pending]).unread==["first"]
    @test reduce([pending,paid,paid])==reduce([paid,pending])==
        (;status=:supported,support=["two"],against=String[],proofs=["proof"],unread=String[])
    @test_throws ErrorException reduce([pending,paid,merge(paid,(;id="double",))])
    @test_throws ErrorException reduce([pending,merge(paid,(;reader="other",))])
    @test_throws ErrorException reduce([pending,merge(paid,(;proof="other",))])
    @test_throws ErrorException reduce([pending,merge(paid,(;purpose="motion_return",))])
    @test_throws ErrorException reduce([pending,merge(paid,(;sequence=10,))])
    @test reduce([negative,pending,paid]).status==:conflict
    if native
        N.begin_dispatch!()
        before=N.CHANNEL[].kernel.sequence
        for i in 1:128
            claim=merge(pending,(;id="id-$i",scope="scope-$i",group="g-$i",proof="p-$i",outcome=:supported))
            judgment=reduce([claim])
            @test judgment.support==[claim.group] && judgment.proofs==[claim.proof]
        end
        @test N.CHANNEL[].kernel.sequence==before+1
        N.begin_dispatch!()
    end
    reduce([paid,negative,pending])
end

function fresh_reproof()
    g=T.DependencyIndex()
    register(id;paths=[],reads=[],proofs=[])=T.register_consumer!(g,id,(;kind=:trial,proof_paths=paths);
        reads,proofs)
    register("relabel";reads=["old"])
    register("drop";reads=["old","second"])
    for id in ("broken","self","valid","mandatory")
        register(id;paths=[["old"]])
    end
    T.track_reads!(g,"pending",["drop"])
    T.invalidate_dependents!(g,["broken","self","valid","mandatory","relabel","drop","missing"])
    register("broken";paths=[["old"],["missing","extra"]])
    register("self";paths=[["old"],["self"]])
    register("relabel";proofs=["old"])
    register("drop";reads=["old"])
    @test g.owners["drop"].retired_inputs==["second"]
    @test !haskey(g.readers,"second")
    g=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(g))))
    generation=g.generation
    register("drop";reads=["old"])
    @test g.generation==generation && g.owners["drop"].retired_inputs==["second"]
    register("drop";reads=["old","second"])
    register("valid";paths=[["old"],["fresh"]])
    register("mandatory";paths=[["old"]],proofs=["new-input"])
    @test g.invalid==Set(["broken","self","relabel","drop","missing","pending"])
    register("drop";reads=["latest"])
    @test "drop" ∉ g.invalid && "pending" in g.invalid
    @test !hasproperty(g.owners["drop"],:retired_inputs)
    g.invalid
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
    reproof=fresh_reproof()
    observed=qualification_changes(false)
    supported=scoped_sources(false)
    @test "claim" ∉ frozen[1].invalid && "command" ∉ frozen[2].invalid
    @test all(t->all(in(t.invalid),("claim","child","command")),frozen[3:end])
    N.with_backend(N.contract()) do
        w=N.CHANNEL[].kernel
        previous=w.sequence
        live=map(trial,drops)
        @test w.sequence>previous && live==frozen
        @test registrations()==recovered
        registration_sharing()
        @test fresh_reproof()==reproof
        @test qualification_changes(true)==observed
        @test scoped_sources(true)==supported
        check_reads()
        for file in ("v21_order_invalidation.jl","v21_dependency_reproof.jl","v21_control_service.jl","v21_control.jl",
                     "v21_control_components.jl","v21_goal_settlements.jl")
            Base.include(Module(),joinpath(@__DIR__,file))
        end
    end
    @test isnothing(N.CHANNEL[])
end
end
