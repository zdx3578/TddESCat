using Test,TddESCat

@testset "有序端口、纯分支、失效、越界、外部调用与往返" begin
    T=TddESCat
    registry=T.evidence_signature()
    for (name,inputs) in (("less",["Integer","Integer"]),("add",["Integer","Integer"]),
        ("choose",["Boolean","Integer","Integer"]))
        registry[name]=T.primitive(inputs,T.pure_scalar_ports(name,inputs))
    end
    registry["external"]=T.primitive(["Integer"],"Integer")
    ports=[(index=i,ref=r,phase="before",source="pre",sort="Integer") for (i,r) in [(0,"a"),(1,"b")]]
    a,b=T.Slot(0),T.Slot(1)
    literal=T.Literal("Integer",1)
    term=T.Call("choose",T.Call("less",a,b),T.Call("add",a,literal),b)
    terms=[term,a]
    graph=T.open_relation_program(terms,ports,registry)
    @test T.render_term.(T.lower_relation_program(graph,registry))==T.render_term.(terms)
    @test length(graph.outputs)==2 && length(graph.ports)==2
    for x in (-1,0,1),y in (-1,0,1)
        row=Dict("a"=>x,"b"=>y)
        computed=T.run_relation_diagram(graph,row)
        @test computed==T.run_relation_terms(terms,ports,row)
        @test computed.reads==[0,1,0,1,0] && computed.calls==["less","add","choose"]
        @test computed.value==[x<y ? x+1 : y,x]
        @test only(computed.branches)==(8,x<y ? 2 : 3)
        for (lost,n) in (("a",1),("b",2))
            invalid=[("pre","before",lost)]
            missing=T.run_relation_terms(terms,ports,row;invalid)
            @test missing==T.run_relation_diagram(graph,row;invalid)
            @test missing.status==:unknown && missing.failed==n && isempty(missing.calls)
        end
    end
    row=Dict("a"=>typemax(Int),"b"=>1)
    result=T.run_relation_terms(terms,ports,row)
    @test result==T.run_relation_diagram(graph,row)
    @test result.status==:overflow && result.failed==6
    boundary=("external",)
    external=[T.Call("external",a)]
    blocked=T.open_relation_program(external,ports,registry;boundary)
    @test_throws ArgumentError T.lower_relation_program(blocked,registry)
    result=T.run_relation_terms(external,ports,row;boundary)
    @test result.status==:boundary && isempty(result.calls) && result==T.run_relation_diagram(blocked,row)
    @test_throws ArgumentError T.open_relation_program(terms,[ports;ports[2]],registry)
    @test_throws ArgumentError T.open_relation_program(terms,[ports[1],(;ports[2]...,ref="a")],registry)
    @test_throws ArgumentError T.open_relation_program([T.Call("less",a,T.Literal("Color",2))],ports,registry)
    bad=deepcopy(graph)
    push!(bad.wires[3].args,3)
    @test_throws ArgumentError T.lower_relation_program(bad,registry)
    bad=deepcopy(graph)
    reverse!(bad.wires[3].reads)
    @test_throws ArgumentError T.lower_relation_program(bad,registry)
    @test_throws ArgumentError T.lower_relation_program((;graph...,outputs=[first(graph.outputs)]),registry)
    @test T.join_effect_roles([(event="p",ref="s1"),(event="other",ref="s2")]).conflict.reason==:different_event
end
