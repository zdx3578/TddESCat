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
function assert_interfaces(worker)
    rng=MersenneTwister(8100)
    ports=Any[[1,2],[1],[2],[1,1],[3,4],[1,2,3,4],Int[],(read="a",n=2),(read="b",n=2)]
    cases=Any[
        ([(0,0),(1,0)],[[1],[2]],[[1,2]]),
        ([(0,1)],[[1]],[[2]]),
        ([(0,0)],[[1,2]],[[2,1]]),
        ([(0,0),(1,0)],Any[(n=1,),[2]],[[1,2]]),
        ([(0,0),(1,0)],[[1],[1]],[[1]]),
        ([(0,0),(1,0)],[[1],[2]],[[1,3]]),
        ([(0,0),(0,1),(1,1)],[[1],[2]],[[1],[2]])]
    @test T.program_wire_reasons(worker,cases)==collect(0:6)
    for _ in 1:250
        a=rand(rng,ports,rand(rng,1:4))
        b=rand(rng,ports,rand(rng,1:4))
        pairs=[(rand(rng,0:length(a)-1),rand(rng,0:length(b)-1)) for _ in 1:rand(rng,0:6)]
        push!(cases,(pairs,a,b))
    end
    expected=[T.recorded_program_interfaces_match(c...) for c in cases]
    @test (T.program_wire_reasons(worker,cases).==0)==expected
    @test !T.program_interfaces_match([(-1,0)],[[1]],[[1]])
    @test T.program_interfaces_match([(0,0),(1,1)],[[1],[1]],[[1],[1]])
    @test T.program_interfaces_match([(0,0),(0,0)],[[1,2]],[[1,2]])
end

function assert_clicks(worker)
    shape(x,y,u,c)=[(x+dx,y+dy,c) for dx in 0:u-1 for dy in 0:u-1]
    @test T.program_address_runs([(0,1,1),(63,0,1),(62,0,1),(0,1,1),(63,63,2)])==[62,64,4095,4095]
    @test_throws ErrorException T.program_address_runs([(64,0,1)])
    original=shape(0,0,2,5)
    groups=[original,shape(5,6,4,5),shape(8,9,1,5),shape(0,0,2,4),shape(4,8,2,5)]
    step=Dict("before_ref"=>"s","action"=>Dict("id"=>6,"x"=>1,"y"=>0),"effects"=>Any[],
        "command_role"=>Dict("before_ref"=>"s","support"=>original))
    source=T.recorded_program_click(step)
    first=T.program_click_clause(step,source,nothing)
    links=[(0,0),(1,0)]
    outputs=[original[1:2],original[3:4]]
    connected=(;first...,links,outgoing=outputs)
    legacy=(;first...,contract=merge(source.contract,Dict("appearance"=>nothing)))
    locked=(;first...,fixed=true,support=groups[5])
    bad=(;first...,contract=merge(source.contract,Dict("offset"=>[2,0],"denominator"=>4)))
    absent=(;first...,contract=merge(source.contract,Dict("geometry"=>"unbound")))
    clauses=[first,connected,locked,bad,legacy,absent,first]
    data=T.native_program_clicks(worker,clauses,groups,true)
    @test data[1].hits==T.recorded_program_click_bindings(step,groups)
    @test data[1]==data[end]
    @test [length(x.hits) for x in data]==[3,1,1,0,4,0,3]
    @test data[1].hits[2].action==Dict("id"=>6,"x"=>7,"y"=>6)
    @test only(data[2].hits).support===original
    @test only(data[3].hits).support===groups[5]
    @test data[4].rejected[11]==4 && data[4].rejected[9]==1
    @test data[6].rejected[8]==5
    @test all(x->isempty(x.hits) && x.rejected[7]==length(groups),
        T.native_program_clicks(worker,clauses,groups,false))
    program=(steps=[step,step],shared=[links],parameters=[(command="k",),(command="k",)])
    owner=(;program,next_step=2,outputs,substitution=Dict("k"=>(value=original,)))
    @test T.program_click_bindings(step,groups;cursor=owner)==
        Base.ScopedValues.with(()->T.program_click_bindings(step,groups;cursor=owner),N.CHANNEL=>nothing)
    for starts in (true,false),available in ([1,6],[5])
        args=((programs=[program,program],),owner,groups,available)
        opts=(include_starts=starts,continuations=(owner,owner))
        oracle=Base.ScopedValues.with(()->T.program_click_actions(args...;opts...),N.CHANNEL=>nothing)
        @test T.program_click_actions(args...;opts...)==oracle
    end
end

include("v22_joint_parents.jl")

@testset "端口读写、顺序与资源许可" begin
    joint_parent_products(MersenneTwister(784))
    joint_parent_scenarios()
    assert_contract()
    N.with_backend(N.contract()) do
        assert_contract()
        rng=MersenneTwister(591)
        worker=N.CHANNEL[]
        joint_parent_scenarios()
        joint_parent_projection()
        assert_interfaces(worker)
        assert_clicks(worker)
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
