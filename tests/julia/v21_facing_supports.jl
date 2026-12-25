module FacingEffectTests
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
    issued=filter(t->t.kind==:facing && t.status==:issued,trace)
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


function render(pattern,k,x,y,turn,wall)
    form=pattern
    for _ in 1:turn
        form=reverse(permutedims(form);dims=2)
    end
    frame=zeros(UInt8,39,53)
    frame[wall+1,:].=1
    grid=repeat(form;inner=(k,k))
    frame[y+1:y+size(grid,1),x+1:x+size(grid,2)].=grid
    frame
end

@testset "同一位移在对象坐标中复用，遮挡时只转向，尺度重读" begin
    for n in (2,3), pattern in ([8 4;8 4],[7 7;7 0],[3 6;5 6])
        x,y=18,12
        d=n*size(pattern,1)
        paint=(u,v,t,k=n)->render(pattern,k,u,v,t,y+d)
        mem=E.RebindMemory()
        left,right,down,up=[(i,-1,-1) for i in (2,3,1,4)]
        click=(6,x,y)
        initial=paint(x,y,0)
        frame=observe!(mem,initial,down,paint(x,y,1))
        @test isnothing(mem.facing)
        frame=observe!(mem,frame,left,paint(x-d,y,2))
        @test !isnothing(mem.facing)
        @test isempty(readout(mem,frame,down).issued)
        @test isempty(readout(mem,frame,up).issued)
        frame=observe!(mem,frame,right,initial)
        @test readout(mem,frame,right).out==paint(x+d,y,0)
        @test readout(mem,frame,down).out==paint(x,y,1)
        @test readout(mem,frame,left).out==paint(x-d,y,2)
        @test isempty(readout(mem,frame,up).issued)
        frame=observe!(mem,frame,down,paint(x,y,1))
        frame=observe!(mem,frame,down,frame)
        idx=findfirst(v->v>1,frame)
        point=(idx[2]-1,idx[1]-1)
        key=LinearIndices(frame)[idx]
        req=[(point...,Int(frame[idx]),0),(2,3,0,Int(frame[idx]))]
        held=readout(mem,frame,down;requested=req)
        @test held.out==frame
        @test only(only(held.issued).held)[2:3]==point
        @test isempty(readout(mem,frame,down;requested=req,clock=Dict(key=>0)).issued)
        for action in (down,left)
            forced=Dict(point=>UInt8(13))
            binding=(;writes=copy(forced),equalize=E.local_equalizer)
            trace=NamedTuple[]
            holds=E.RebindWrite[]
            E.facing_predict!(binding,mem,frame,action,trace,holds,req,Dict{Int,Int}())
            @test only(trace).status==:conflict
            @test isempty(holds) && binding.writes==forced
        end
        frame=observe!(mem,frame,click,paint(x+4,y,1,1))
        @test !haskey(mem.facing.motions,down)
        @test readout(mem,frame,down).out==paint(x+4,y+2,1,1)
        @test readout(mem,frame,right).out==paint(x+6,y,0,1)
        @test isempty(readout(mem,frame,click).issued)
        previous=copy(frame)
        frame=observe!(mem,frame,click,max.(frame,paint(x+9,y,0,1)))
        @test isempty(readout(mem,frame,down).issued)
        frame=observe!(mem,frame,click,previous)
        frame=observe!(mem,frame,right,frame)
        disputed=readout(mem,frame,right)
        @test isempty(disputed.issued)
        @test any(r->r.kind==:facing && last(mem.records).event in r.counterexamples,disputed.trace)
        @test readout(mem,frame,left).out==paint(x+2,y,2,1)
        @test E.rebind_withdraw!(mem,last(mem.records).event)
        @test isempty(readout(mem,frame,right).issued)
        frame=observe!(mem,frame,click,frame)
        @test readout(mem,frame,right).out==paint(x+6,y,0,1)
        E.rebind_break!(mem)
        @test isempty(readout(mem,frame,right).issued)
        @test readout(mem,initial,right).out==paint(x+d,y,0)
        @test E.rebind_withdraw!(mem,first(mem.records).event)
        @test isempty(readout(mem,initial,right).issued)
        @test isempty(readout(E.RebindMemory(),frame,right).issued)
    end
end
end
