module MarkerEffectTests
using Test, TddESCat
const E=TddESCat.AdjacentEffects

function readout(mem,frame,command;requested=(),clock=Dict{Int,Int}())
    trace=NamedTuple[]
    held=E.RebindWrite[]
    writes=E.rebind_predict(mem,frame,command;trace,held,requested,clock)
    @test all(t->issubset(t.reads,[r.event for r in mem.records]) &&
        issubset(t.support,t.reads) && issubset(t.counterexamples,t.reads),trace)
    @test sort(held)==sort!(unique!(E.RebindWrite[e for t in trace if t.status==:issued for e in t.held]))
    @test all(e->e[4]==e[5]==frame[e[3]+1,e[2]+1],held)
    @test writes==sort!(unique!(E.RebindWrite[e for t in trace if t.status==:issued for e in t.edits]))
    issued=filter(t->t.kind==:marker && t.status==:issued,trace)
    out=copy(frame)
    for row in issued, (_,x,y,a,b) in row.edits
        @assert out[y+1,x+1]==a && a!=b
        out[y+1,x+1]=b
    end
    (;issued,out,trace)
end

function observe!(mem,before,command,after)
    E.rebind_learn!(mem,before,command,(after,))
    after
end

function fixture(n,vertical,palette)
    back,one,two,marker=UInt8.(palette)
    function render(a,b,on;raised=0,missing=false)
        grid=fill(back,8n+8,14n+12)
        for i in 1:2
            missing && i==2 && continue
            start=i==1 ? 3n+a*n : 10n+b*n
            for x in -n:n, y in -n:n
                i==2 && abs(x)+abs(y)>n && continue
                value=i==on && x==y==0 ? marker : i==1 ? one : two
                grid[4n+raised+y+1,start+x+1]=value
            end
        end
        vertical ? permutedims(grid) : grid
    end
    render
end

@testset "重新读取当前角色后才转移相容的标记作用" begin
    forward=(1,-1,-1)
    reverse=(4,-1,-1)
    select=(2,-1,-1)
    for (n,vertical,palette) in ((2,false,(3,10,6,0)),(3,true,(9,7,1,13)))
        frame=fixture(n,vertical,palette)
        mem=E.RebindMemory()
        original=frame(0,0,1)
        moved=observe!(mem,original,forward,frame(1,0,1))
        observe!(mem,moved,reverse,original)
        selected=observe!(mem,original,select,frame(0,0,2))
        ready=readout(mem,selected,select)
        @test length(ready.issued)==1 && ready.out==original
        @test "3" in only(ready.issued).support
        E.rebind_break!(mem)
        @test length(mem.markers.prior)==1
        @test isempty(readout(mem,original,select).issued)
        fresh=frame(0,0,1;raised=1)
        active=observe!(mem,fresh,select,frame(0,0,2;raised=1))
        after=frame(0,1,2;raised=1)
        predicted=readout(mem,active,forward)
        @test length(predicted.issued)==1 && predicted.out==after
        @test "1" in only(predicted.issued).support && "4" in only(predicted.issued).support
        observe!(mem,active,forward,active)
        blocked=readout(mem,active,forward)
        @test isempty(blocked.issued)
        @test any(t->t.kind==:marker && "5" in t.counterexamples,blocked.trace)
        @test E.rebind_withdraw!(mem,"5")
        # Removing the last observation severs temporal continuity.
        @test isempty(readout(mem,active,forward).issued)
        observe!(mem,fresh,select,active)
        @test readout(mem,active,forward).out==after
        @test E.rebind_withdraw!(mem,"3")
        @test isempty(readout(mem,active,forward).issued)
        @test isempty(readout(E.RebindMemory(),active,forward).issued)

        # A missing second shape cannot be located using an old pose.
        newmem=E.RebindMemory()
        observe!(newmem,original,forward,moved)
        observe!(newmem,moved,reverse,original)
        observe!(newmem,original,select,selected)
        E.rebind_break!(newmem)
        onlyone=frame(1,0,1;missing=true)
        observe!(newmem,frame(0,0,1;missing=true),forward,onlyone)
        @test isempty(readout(newmem,onlyone,select).issued)
    end
end
end
