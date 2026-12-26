module NativeDiagrams
using TddESCat, Test, Random
const T=TddESCat
const N=T.NativeActionCategory
const registry=T.evidence_signature()
registry["add"]=T.primitive(["Integer","Integer"],"Integer")
registry["commit"]=T.primitive(["Integer"],"Integer")
const boundary=("commit",)
const source=(index=0,source="before",phase="before",ref="slot",sort="Integer")
const other=(;source...,index=1,ref="other")
const editable=(;source...,writable=true,writers=boundary)
const commit=T.Call("commit",T.Slot(1))
function assert_contract()
    a=T.Slot(0)
    g=T.open_relation_program([a,commit,a],[editable,other],registry;boundary)
    @test T.open_program_schedule(g,registry)==[1,1,2,3]
    @test T.open_program_schedule(g,registry;layers=[2,1,3,4])==[2,1,3,4]
    @test length(T.lower_relation_program(g,registry;boundary,layers=[2,1,3,4]))==3
    for layers in ([2,1,2,3],[1,1,2,2],[3,1,2,4],[1,1,3,2],[1,2,2,3],[1,2],[-1,1,2,3])
        @test_throws ArgumentError T.lower_relation_program(g,registry;boundary,layers)
    end
    for change in ((;copyable=false),(;writable=false))
        denied=merge(g,(;ports=[merge(editable,change),other]))
        @test_throws ArgumentError T.lower_relation_program(denied,registry;boundary)
    end
    one=T.open_relation_program([a],[source,(;other...,discardable=false)],registry)
    @test_throws ArgumentError T.lower_relation_program(one,registry)
    dual=T.open_relation_program([T.Call("add",a,a)],[source],registry)
    @test T.open_program_schedule(dual,registry)==[1,1,2]
    @test T.run_relation_diagram(dual,Dict("slot"=>3)).value==[6]
    @test T.run_relation_diagram(dual,Dict("slot"=>3);invalid=["before"]).status==:unknown
    wrong=deepcopy(dual)
    wrong.wires[1]=merge(wrong.wires[1],(;sort="Color"))
    @test_throws ArgumentError T.open_program_schedule(wrong,registry)
    @test_throws ArgumentError T.open_program_schedule(merge(dual,(;outputs=[1,3])),registry)
    @test_throws ArgumentError T.open_program_schedule(merge(dual,(;outputs=Int[])),registry)
    again=T.open_relation_program([commit,commit],[editable,other],registry;boundary)
    @test T.open_program_schedule(again,registry)==[1,2,1,3]
    @test_throws ArgumentError T.open_program_schedule(again,registry;layers=[1,2,1,2])
    @test isempty(T.open_program_schedule(T.open_relation_program(T.ConceptTerm[],[source],registry),registry))
end
@testset "端口读写、顺序与资源许可" begin
    assert_contract()
    N.with_backend(N.contract()) do
        assert_contract()
        rng=MersenneTwister(591)
        worker=N.CHANNEL[]
        for _ in 1:180
            terms=T.ConceptTerm[rand(rng,(T.Slot(0),T.Slot(1),commit)) for _ in 1:rand(rng,1:10)]
            g=T.open_relation_program(terms,[editable,other],registry;boundary)
            ports,demands=T.wire_incidence(g,registry)
            expected=T.recorded_wire_schedule(length(g.wires),ports,demands,nothing)
            got=T.open_program_schedule(g,registry)
            @test got==expected
            fill!(got,-1)
            count=worker.kernel.sequence
            @test T.open_program_schedule(g,registry)==expected
            @test worker.kernel.sequence==count
        end
        Base.include(Module(),joinpath(@__DIR__,"v21_open_programs.jl"))
    end
end
end
