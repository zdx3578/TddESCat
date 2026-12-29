module FinitePaymentsTests
using Test, TddESCat
const T=TddESCat
const N=T.NativeActionCategory
const rows=[[0,0,0,0,0,0],[0,0,1,0,0,1],[0,1,0,1,0,0],[0,1,1,0,1,0],[0,1,2,0,0,1]]
function setup(items=rows;sig=T.portfolio_interface())
    k=T.OnlineKnowledge()
    built=T.construct_finite!(k,sig,"purpose",[(;at=1,before="0",event="1",rows=items)])
    k,built.definition
end

@testset "有限程序的登记凭据不得由调用者替填答案" begin
    N.with_backend(N.contract()) do
        k,id=setup()
        direct(ports)=T.apply_finite!(k,id,"purpose","read",2,"1",(1,-1,-1),[0,1,0],ports)
        # No callback can attach a false output to a real definition.
        substitute=Ref(false)
        stub=q->(substitute[]=true; [88])
        @test !isdefined(T,:call_finite!) ||
            !applicable(T.call_finite!,stub,k,id,"purpose","read",2,"1",(1,-1,-1),[0,1,0],[1])
        @test !applicable(T.apply_finite!,stub,k,id,"purpose","read",2,"1",(1,-1,-1),[0,1,0],[1])
        for ports in ([true],[1.0],[1,1],[4],Int[])
            @test_throws ArgumentError direct(ports)
        end
        @test isempty(k.constructions.capability_uses) && !substitute[]
        @test direct([2,1]).value==[0,1]
    end
end

@testset "一个程序按独立端口组共享求值，常量、缺席与零值各自有界" begin
    N.with_backend(N.contract()) do
        k,id=setup()
        req(reader,selected)=(;reader,selected,arguments=(;dispatch="frozen"))
        readers=[req("a",[2,1]),req("b",[3]),req("other",[1,3])]
        counts=Dict((4,4,4)=>11,(5,5,6)=>3,(0,1,0)=>2,(2,3,2)=>5,(3,4,4)=>8)
        batch(raw;rs=readers,bank=k,definition=id,at=2)=T.apply_finite_counts!(bank,definition,
            "purpose",at,"1",(1,-1,-1),rs,raw;reads=["2"])
        @test batch(counts;at=1).status==:future_source
        for bad in (Dict((1,1,1)=>false),Dict((1,1,1)=>0),Dict((1,1,17)=>1),
                    Dict((1,1)=>1),Dict((1,1,1)=>1.0),Dict((true,1,0)=>1))
            @test_throws ArgumentError batch(bad)
        end
        @test_throws OverflowError batch(Dict((0,1,1)=>typemax(Int),(1,2,2)=>1))
        for bad in (req("bad",[true]),req("bad",[1.0]),req("bad",[1,1]),req("",[1]),first(readers))
            @test_throws ArgumentError batch(counts;rs=[readers;bad])
        end
        @test isempty(k.constructions.capability_uses)
        first_use=batch(counts)
        @test first_use.status==:read && first_use.needed==[15,29,29]
        @test first_use.evaluations==4
        @test getproperty.(first_use.uses,:value)==[(;counts=[8,7],missing=0),
            (;counts=[3],missing=0),(;counts=[7,3],missing=0)]
        @test batch(Dict(reverse(collect(counts))))==first_use
        @test length(k.constructions.capability_uses)==3
        same=Dict((0,0,0)=>3)
        u=batch(same)
        v=batch(Dict((0,0,1)=>3))
        @test u.uses[1]==v.uses[1] && u.uses[2]!=v.uses[2]
        @test batch(same;rs=readers[1:1]).evaluations==0
        @test batch(same;rs=readers[1:1]).uses[1]==u.uses[1]
        T.invalidate_dependents!(k.dependencies,["2"])
        @test all(x->x.receipt.id in k.dependencies.invalid,first_use.uses)
        @test batch(counts).status==:withdrawn
        weak,old=setup(rows[1:4])
        missing=batch(Dict((1,0,7)=>2,(1,0,0)=>4);bank=weak,definition=old)
        @test missing.uses[1].value==(;counts=[4,0],missing=2)
        @test missing.uses[2].value==(;counts=[0],missing=2)
        # Irrelevant late ports neither split an evaluation nor affect a receipt.
        sig=T.finite_signature([2],[1,1,1],[1,1],Vector{Int}[];available=[1,0,1],phase=1)
        every=[[a,b,c,a,b] for a in 0:1 for b in 0:1 for c in 0:1]
        mixed,token=setup(every;sig)
        mix(raw)=batch(raw;bank=mixed,definition=token,rs=[req("one",[1]),req("two",[2])])
        compact=mix(Dict((1,1,0)=>8))
        @test compact==mix(Dict((1,1,0)=>3,(1,1,1)=>5))
        @test compact.needed==[8,0] && compact.evaluations==1
        @test compact.uses[1].value==(;counts=[8],missing=0)
        @test compact.uses[2].value==(;counts=[8],missing=0)
        mixed_use=mix(Dict((1,1,0)=>3,(0,1,1)=>5))
        @test mixed_use.uses[2]==compact.uses[2] && mixed_use.uses[1].value.counts==[3]
        # No visible inputs and non-Boolean outputs.
        sig=T.finite_signature([2,3],[2],[2],[[2,2,0,2,1,2,0]];available=[1],phase=1)
        other,key=setup([[0,2],[1,0],[2,1]];sig)
        value=batch(Dict((0,)=>3,(1,)=>4,(2,)=>5);bank=other,definition=key,rs=[req("fourth",[1])])
        @test value.needed==[12] && value.evaluations==3
        @test only(value.uses).value==(;counts=[11],missing=0)
    end
end
end
