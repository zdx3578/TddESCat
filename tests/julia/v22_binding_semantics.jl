module BindingSemanticsTests
using Test,TddESCat
const T=TddESCat
const F=T.FactorUses

input(i)=(;symbol="input//1/0",port=i,args=Int[])
node(symbol,args...)=(;symbol,port=0,args=Int[args...])
function check_coverage()
    seen=Set{Tuple{Int,Int}}()
    cases=0
    tables=0
    members=0
    atoms=[T.binding_program(T.binding_bit(i)) for i in 1:32]
    @test all(i->T.check_binding(atoms[i])==T.binding_bit(i),1:32)
    # Derive the membership oracle from sets, independently of bit positions.
    for n in 1:6
        for rows in Iterators.product(ntuple(_->0:3,n)...)
            view=T.binding_pair_view(rows)
            s=findfirst(==(Tuple(sort!(unique(collect(rows))))),T.BINDING_TABLES)
            indices=T.binding_indices(view)
            tables+=1
            members+=length(rows)
            for (row,i) in zip(rows,indices)
                push!(seen,(s,row))
                @test T.BINDING_CASES[i]==(s,row)
                for k in 1:32
                    !iszero(T.binding_bit(k) & T.binding_bit(i))==(T.BINDING_CASES[k]==(s,row)) ||
                        error("Different canonical atom")
                    cases+=1
                end
            end
        end
    end
    @test (tables,members,cases,length(seen))==(5460,30948,990336,32)
    @test T.BINDING_PORTS==(0xc90d4d4f,0xa5a84af9)
    left=input(1)
    right=input(2)
    diff=[left,right,node("difference/1.1/1/0",1,2)]
    other=[left,right,node("complement/1/1/0",2),node("meet/1.1/1/0",1,3)]
    @test T.check_binding(diff)==T.check_binding(other)
    @test T.check_binding(diff)!=T.check_binding([right,left,node("difference/1.1/1/0",1,2)])
    examples=[T.relation_example(T.binding_pair_view([2,2]),1,[true,true])]
    target=T.binding_target(examples)
    @test target.extensions==2^31 && target.accepted==target.covered==0x00000002
    @test T.binding_prediction(target,T.binding_pair_view([2]))==[true]
    @test T.binding_prediction(target,T.binding_pair_view([2,1]))==[nothing,nothing]
    push!(examples,T.relation_example(T.binding_pair_view([2]),1,[false]))
    @test T.binding_target(examples)==(;state=:conflict,core=[(1,1),(2,1)])
    full=[T.relation_example(T.binding_pair_view(rows),1,BitVector(isodd.(collect(rows))))
        for rows in T.BINDING_TABLES]
    answer=T.binding_target(full)
    @test answer.extensions==1 && answer.accepted==last(T.BINDING_PORTS)
    @test T.check_binding(answer.known)==typemax(UInt32)
    @test T.check_binding(answer.answer)==answer.accepted
end

function check_splits()
    codes=UInt32[0,0xf0000000,T.BINDING_PORTS...,0xc90d4d4f,0x2,0x3,0x01]
    splits=T.binding_splits(codes)
    @test length(splits)==length(unique(codes))-1
    for i in eachindex(codes),j in 1:i-1
        witness=filter(w->(i in w.no && j in w.yes) || (j in w.no && i in w.yes),splits)
        if codes[i]==codes[j]
            @test isempty(witness)
            continue
        end
        q=only(witness)
        δ=codes[i]⊻codes[j]
        @test length(q.rows)==minimum(count_ones(s) for (k,(s,r)) in pairs(T.BINDING_CASES)
            if !iszero(δ & T.binding_bit(k)))
        view=T.binding_pair_view(q.rows)
        @test T.binding_indices(view)[q.member]==q.bit
        @test T.execute_relation(T.binding_program(codes[i]),view,1)[q.member]!=
              T.execute_relation(T.binding_program(codes[j]),view,1)[q.member]
    end
end

function boundaries()
    view=T.binding_pair_view([0,1,2,3])
    for patch in ((;roles=[2,1]),(;headers=[3,1]),(;domain=(4,2)),(;complete=false),
                  (;phase="receipt"),(;inputs=[view.inputs[1],Any[true,false,nothing,true]]))
        @test_throws ArgumentError T.binding_indices(merge(view,patch))
    end
    @test_throws ArgumentError T.binding_indices(view,0)
    @test_throws ArgumentError T.binding_value([input(1)];language="other")
    for graph in ([],[input(3)],[input(1),input(2)],[input(1),node("count/1/1/0",1)],
                  [input(1),node("image/1/0/1",1)], [input(1),node("union/0.0/0/0",1,1)],
                  [input(2),node("complement/1/1/0",2)],[merge(input(1),(;effect=:write))],
                  [input(1),input(2),node("meet/1.1/1/0",2,1)])
        @test_throws ArgumentError T.binding_value(graph)
    end
    images=[[1,1],[1,2],[1,1]]
    @test F.check_order(images,[2,1],[1,1])==(;allowed=[1,3],comparisons=3)
    @test F.check_order(images,[1,2],[1,1])==(;allowed=[1,3],comparisons=4)
    images[1][2]=3
    @test F.check_order(images,[1,2],[1,1]).allowed==[3]
    for order in ([1],[2,2],[2,0],[true,2.0])
        @test_throws ArgumentError F.check_order(images,order,[1,1])
    end
    @test_throws ArgumentError F.check_order([[1]],[1,2],[1,1])
end

@testset "双端口真值、可表达性、最小区分表与权限覆盖" begin
    check_coverage()
    check_splits()
    boundaries()
end
end
