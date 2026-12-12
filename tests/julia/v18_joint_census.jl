using Test, TddESCat

@testset "联合读数按相容解释集合合并，保留多值与通配" begin
    T = TddESCat
    for width in (2, 13, 65)
        columns=fill([0,1],width)
        rows=[(values=fill(x,width),) for x in (0,1,nothing)]
        compact=T.joint_survivor_graph(rows,columns)
        @test parse(BigInt,compact.paths_hex;base=16)==big(2)^width
        @test Set(Tuple.(compact.terminals))==Set([(1,3),(2,3),(3,)])
        @test compact.edges == 6width-6
        @test isnothing(T.joint_survivor_graph(rows,columns;max_states=2))
        @test isnothing(T.joint_survivor_graph(rows,columns;max_reads=compact.reads-1))
        @test isnothing(T.joint_survivor_graph(rows,columns;max_edges=compact.edges-1))
        @test T.joint_survivor_graph(rows,columns;max_edges=compact.edges,max_reads=compact.reads)==compact
        exact=T.joint_survivor_graph(rows[1:2],columns)
        @test exact.paths_hex=="2" && exact.terminals==[[1],[2]]
    end
    # Check every binary word through the graph, including unreachable labels.
    columns=fill([0,1],5)
    rows=[(;values=[0,1,nothing,nothing,0]),(;values=[nothing,0,nothing,1,nothing]),
          (;values=[0,0,1,1,nothing])]
    graph=T.joint_survivor_graph(rows,columns)
    for word in Iterators.product(columns...)
        at=1
        for (index,symbol) in enumerate(word)
            at==0 && break
            at=graph.layers[index][at][symbol+1]
        end
        expected=findall(row->all(isnothing(v) || v==x for (v,x) in zip(row.values,word)),rows)
        @test (at==0 ? Int[] : graph.terminals[at])==expected
    end
    reader(id)=(reader=id,family=:count,window=:final,phase=-1,required=false)
    science(id)=(readers=[reader(id)],domain="same",status=:compared,conditional=1,guaranteed=0)
    comparable(a,b)=T.comparable_action_scores([(;goal=nothing,science=science(i)) for i in (a,b)];compact=true)
    @test isnothing(comparable(1,2))
    @test comparable(1,1).values==[1,1]
end
