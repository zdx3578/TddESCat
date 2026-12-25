module PanelExchangeTests
using Test,TddESCat
const A=TddESCat.AdjacentEffects

function read_panel(mem,frame,key;clock=Dict{Int,Int}())
    trace=NamedTuple[]
    taken=(;writes=Dict{A.RebindPoint,UInt8}(),equalize=A.local_equalizer)
    A.exchange_predict!(taken,mem,frame,key,trace,A.RebindWrite[],clock)
    @test all(t->issubset(t.support,t.reads) && issubset(t.counterexamples,t.reads),trace)
    trace
end

function toggle(p,x,y,n,value)
    frame=copy(p)
    frame[y+1:y+n,x+1:x+n].=value
    frame
end

@testset "由一次前像提出可检验的还原" begin
    for (old,new,ground) in ((3,4,9),(2,1,0)), n in (2,3), dx in (-1,0,1)
        x,y=2n,3
        a=toggle(fill(UInt8(ground),12,15),x,y,n,old)
        b=toggle(a,x,y,n,new)
        cmd=(6,x+dx,y)
        mem=A.RebindMemory()
        @test isempty(read_panel(mem,a,cmd))
        A.rebind_learn!(mem,a,cmd,[b];event="support")
        first_claim=only(read_panel(mem,b,cmd))
        @test first_claim.status==:issued && first_claim.kind==:exchange
        @test first_claim.support==["support"]
        @test Set(Base.tail(e) for e in first_claim.edits)==Set(A.edits(b,a))
        @test isempty(read_panel(mem,a,cmd))
        @test isempty(read_panel(mem,b,(6,x+dx,y+1)))
        @test isempty(read_panel(mem,b,cmd;clock=Dict(x*size(b,1)+y+1=>new)))
        c=copy(b)
        c[y,x+1]=old
        @test isempty(read_panel(mem,c,cmd))
        A.rebind_learn!(mem,b,cmd,[b];event="counter")
        A.rebind_learn!(mem,b,(2,-1,-1),[a];event="other")
        A.rebind_learn!(mem,a,cmd,[b];event="again")
        refused=only(read_panel(mem,b,cmd))
        @test refused.status==:counterexample && refused.counterexamples==["counter"]
        @test isempty(refused.edits)
        @test A.rebind_withdraw!(mem,"counter")
        @test only(read_panel(mem,b,cmd)).status==:issued
    end
end

@testset "电平仍在起点时也能读到非零相位" begin
    frame=fill(UInt8(0),10,14)
    p=(;duration=10,phase=1,external=false,gated=true)
    axes=NamedTuple[(;axis=(0,i,1,0,14,0,3),q=0,stride=2,delta=0) for i in (0,1)]
    axes[1]=merge(first(axes),(;quantized=p))
    edits=A.Edit[(5,4,0,1),(5,5,0,1)]
    claims=[(;kind=:exchange,status=:issued,edits=[(0,e...) for e in edits])]
    values=Dict{Int,Int}()
    A.exchange_meter!(values,axes,frame,claims,edits[1:1])
    @test isempty(values) && !haskey(axes[1].quantized,:trigger)
    A.exchange_meter!(values,axes,frame,claims,edits)
    @test values==Dict(1=>3,2=>3,11=>3,12=>3)
    @test axes[1].quantized.trigger==1 && axes[1].delta==axes[2].delta==2
end
end
