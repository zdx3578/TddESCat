using Test,TddESCat
module RebindTests
using TddESCat,Test
const A=TddESCat.AdjacentEffects
const cmd=(2,-1,-1)

function moving(k;axis=false,ink=9,base=1)
    frame=fill(UInt8(base),10,23)
    frame[4:5,k:k+1].=ink
    frame[6,k]=ink
    axis ? permutedims(frame) : frame
end
function answer(memory,frame,key)
    trace=NamedTuple[]
    pred=A.rebind_predict(memory,frame,key;trace)
    actual=Set(pred)
    @test actual==Set(e for b in trace if b.status==:issued for e in b.edits)
    @test length(pred)==length(actual)
    @test all(b->all(s->any(e->e.event==s,memory.records),b.reads),trace)
    actual
end

@testset "成员程序在新位置、转置与新内容上重新生成" begin
    for axis in (false,true), (ink,base) in ((9,1),(7,0)), d in (-2,2)
        mem=A.RebindMemory()
        img(k)=moving(k;axis,ink,base)
        a,b,c=img(6),img(6+d),img(14)
        A.rebind_learn!(mem,a,cmd,[b];event="a")
        @test isempty(answer(mem,c,(7,-1,-1)))
        @test isempty(answer(mem,c,(6,-1,-1)))
        @test answer(mem,c,cmd)==Set((0,e...) for e in A.edits(c,img(14+d)))
        @test_throws ArgumentError A.rebind_learn!(mem,b,cmd,[c];event="a")
        A.rebind_break!(mem)
        @test isempty(mem.covered)
        @test answer(mem,c,cmd)==Set((0,e...) for e in A.edits(c,img(14+d)))
        A.rebind_learn!(mem,c,cmd,[copy(c)];event="b")
        @test isempty(answer(mem,c,cmd))
        @test A.rebind_withdraw!(mem,"b")
        @test answer(mem,c,cmd)==Set((0,e...) for e in A.edits(c,img(14+d)))
        @test !A.rebind_withdraw!(mem,"missing")
        @test A.rebind_withdraw!(mem,"a")
        @test isempty(answer(mem,c,cmd))
    end
end

@testset "共用成员的前值、交集和整组冲突" begin
    pairs=Tuple{Int,Int}[]
    equalize(xs)=(append!(pairs,xs); A.local_equalizer(xs))
    state=(;writes=Dict{Tuple{Int,Int},UInt8}(),equalize)
    frame=zeros(UInt8,4,5)
    note=NamedTuple[]
    source=[(;event="1")]
    function put(group)
        A.rebind_commit!(state,Dict(group),note,:binding,frame,source)
    end
    put([(0,0)=>0x03,(3,2)=>0x01])
    put([(0,0)=>0x03,(1,1)=>0x02])
    @test length(state.writes)==3
    put([(0,0)=>0x02,(4,2)=>0x02])
    @test last(note).status==:conflict && !haskey(state.writes,(4,2))
    @test pairs==[(3,3),(3,2)]
    body=[(0,0,0,3),(1,1,0,2),(2,2,0,4)]
    proposal=[(0,0,0,0,3),(0,1,1,0,5)]
    out,proof=A.apply_rebinding(frame,body,proposal,equalize)
    @test proof==(;overlap=2,agreed=1,opposed=[(1,1,0,2)])
    @test sort(out)==[(0,0,0,3),(1,1,0,5),(2,2,0,4)]
    @test_throws ErrorException A.apply_rebinding(frame,body,proposal,x->Bool[])
    @test_throws ErrorException A.apply_rebinding(frame,body,[(0,0,0,1,3)],equalize)
end

@testset "移去独立过程后的同屏投影须在所有后继上一致" begin
    a=moving(3)
    h=size(a,1)
    first=A.EffectTrial(a,moving(5),cmd,"b","a",0,1)
    x=copy(a)
    x[1,2]=7
    mask=Dict(h+1=>4)
    @test isnothing(A.projected_effect([first],x,cmd,Dict{Int,Int}()))
    @test isnothing(A.projected_effect([first],x,cmd,Dict(h+1=>-1)))
    @test A.projected_effect([first],x,cmd,mask).edits==A.edits(a,moving(5))
    next=A.EffectTrial(x,moving(4),cmd,"d","c",0,2)
    @test isnothing(A.projected_effect([first,next],x,cmd,mask))
    none=A.EffectTrial(x,a,cmd,"f","e",0,3)
    @test isempty(A.projected_effect([none],x,cmd,mask).edits)
end
end
