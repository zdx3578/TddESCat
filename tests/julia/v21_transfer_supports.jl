module TransferEffectTests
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
    issued=filter(t->t.kind==:transfer && t.status==:issued,trace)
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


function fixture(n,swapped,reflected;palette=(1,13,5))
    a,b,signal=palette
    w=14n
    lines=(2:5n+1,6n+2:12n+2,13n+3:18n+4)
    controls=((last(lines[1])-n+1):last(lines[1]),first(lines[2]):(first(lines[2])+n-1),
        (last(lines[2])-n+1):last(lines[2]),first(lines[3]):(first(lines[3])+n-1))
    function point(x,y)
        u=reflected ? w-x : x-1
        v=y-1
        swapped ? (v,u) : (u,v)
    end
    function press(index;inset=0)
        (6,point(w-inset,first(controls[index]))...)
    end
    function render(faces;mask=true)
        grid=fill(UInt8(10),last(lines[3])+1,w)
        for (lane,rows) in pairs(lines)
            s=faces[lane]*n
            grid[rows,2:s].=a
            grid[rows,s+1:end].=b
            middle=first(rows)+2n
            grid[middle:middle+n-1,s].=9
            grid[middle,s-1]=6
        end
        for (k,level) in enumerate((3n,4n))
            rows=last(lines[k])+1:first(lines[k+1])-1
            grid[rows,2:level].=a
            grid[rows,level+1:end].=8
        end
        if mask
            for rows in controls
                grid[rows,w-n+1:w].=signal
            end
        end
        reflected && reverse!(grid;dims=2)
        swapped ? permutedims(grid) : grid
    end
    (;render,press,point)
end

@testset "等幅反向的联动从一次共同差分发现，保持标记与控制遮挡" begin
    for n in (1,3), swapped in (true,false), reflected in (true,false)
        p=reflected ? (2,7,12) : (1,13,5)
        (;render,press,point)=fixture(n,swapped,reflected;palette=p)
        mem=E.RebindMemory()
        frame=render((8,9,11))
        @test isempty(readout(mem,frame,press(1)).issued)
        frame=observe!(mem,frame,press(1),render((7,10,11)))
        @test !isnothing(mem.transfer)
        @test mem.transfer.step==-n
        @test length(mem.transfer.bands)==3
        @test readout(mem,frame,press(1;inset=n-1)).out==render((6,11,11))
        @test readout(mem,frame,press(2)).out==render((8,9,11))
        @test readout(mem,frame,press(4)).out==render((7,11,10))
        for s in 12:14
            expected=render((7,21-s,s))
            @test readout(mem,frame,press(3)).out==expected
            frame=observe!(mem,frame,press(3),expected)
        end
        blocked=readout(mem,frame,press(3))
        @test !isempty(blocked.issued)
        @test blocked.out==frame
        @test !isempty(only(blocked.issued).held)
        frame=observe!(mem,frame,press(3),frame)
        @test readout(mem,frame,press(4)).out==render((7,8,13))
        # Only this port is contradicted. The other orientation remains available.
        frame=observe!(mem,frame,press(4),frame)
        conflict=readout(mem,frame,press(4))
        @test isempty(conflict.issued)
        @test any(t->t.kind==:transfer && t.counterexamples==[last(mem.records).event],conflict.trace)
        @test readout(mem,frame,press(1)).out==render((6,8,14))
        @test E.rebind_withdraw!(mem,last(mem.records).event)
        @test isempty(readout(mem,frame,press(4)).issued)
        frame=observe!(mem,frame,press(3),frame)
        @test readout(mem,frame,press(4)).out==render((7,8,13))
        first_sample=first(mem.records).event
        @test E.rebind_withdraw!(mem,first_sample)
        @test all(row->row.event!=first_sample,mem.transfer.evidence)
        @test readout(mem,frame,press(4)).out==render((7,8,13))
    end
end

@testset "先前反例、控制证据、外侧时钟与原子冲突" begin
    (;render,press,point)=fixture(2,false,false)
    initial=render((8,9,11))
    moved=render((7,10,11))
    mem=E.RebindMemory()
    observe!(mem,initial,press(1),initial)
    observe!(mem,initial,press(1),moved)
    bad=readout(mem,moved,press(1))
    @test isempty(bad.issued)
    @test any(t->t.kind==:transfer && "1" in t.counterexamples,bad.trace)
    @test E.rebind_withdraw!(mem,"1")
    @test readout(mem,moved,press(1)).out==render((6,11,11))
    guard=point(4,3)
    clock=Dict(guard[1]*size(initial,1)+guard[2]+1=>7)
    requested=[(guard...,1,7),(point(1,3)...,10,8)]
    active=readout(mem,moved,press(1);requested)
    @test any(e->e[2:3]==guard,only(active.issued).held)
    filtered=readout(mem,moved,press(1);requested,clock)
    @test isempty(only(filtered.issued).held)
    forced=Dict(guard=>UInt8(7))
    binding=(;writes=copy(forced),equalize=E.local_equalizer)
    trace=NamedTuple[]
    held=E.RebindWrite[]
    E.transfer_predict!(binding,mem,moved,press(1),trace,held,requested,Dict{Int,Int}())
    @test only(trace).status==:conflict
    @test isempty(held) && binding.writes==forced
    bare=E.RebindMemory()
    observe!(bare,render((8,9,11);mask=false),press(1),render((7,10,11);mask=false))
    @test isnothing(bare.transfer)
end
end
