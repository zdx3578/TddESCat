module TrajectoryEffectTests
using Test, TddESCat
const E=TddESCat.AdjacentEffects

function readout(mem,frame,command)
    trace=NamedTuple[]
    held=E.RebindWrite[]
    writes=E.rebind_predict(mem,frame,command;trace,held)
    @test all(t->issubset(t.reads,[r.event for r in mem.records]) &&
        issubset(t.support,t.reads) && issubset(t.counterexamples,t.reads),trace)
    @test sort(held)==sort!(unique!(E.RebindWrite[e for t in trace if t.status==:issued for e in t.held]))
    @test all(e->e[4]==e[5]==frame[e[3]+1,e[2]+1],held)
    @test writes==sort!(unique!(E.RebindWrite[e for t in trace if t.status==:issued for e in t.edits]))
    issued=filter(t->t.kind==:track && t.status==:issued,trace)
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

function pattern(n,active,copies,indicator,gate;transposed=false)
    surface=fill(UInt8(1),19n,23n)
    for p in [copies...,active]
        x,y=p
        color=p==active ? 12 : 9
        surface[y+1:y+n,x+1:x+2n].=color
        surface[y+n+1:y+2n,x+1:x+n].=color
    end
    surface[2,2:4].=indicator
    if gate==active || gate in copies
        surface[17n,10n:13n].=5
    end
    transposed ? permutedims(surface) : surface
end

@testset "轨迹从已观测位移复用，静止不消耗相位，重合只计可见占位" begin
    first_step=(2,-1,-1)
    other_step=(4,-1,-1)
    return_to_start=(1,-1,-1)
    wait=(3,-1,-1)
    for n in (1,2), transposed in (false,true), period in (2,3)
        mem=E.RebindMemory()
        home=(3n,3n)
        a,b,c=(7n,3n),(11n,3n),(11n,7n)
        d,e,f=(3n,7n),(3n,11n),(7n,11n)
        image(active,copies,signal)=pattern(n,active,copies,signal,b;transposed)
        frame=image(home,[],2)
        frame=observe!(mem,frame,first_step,image(a,[],2))
        frame=observe!(mem,frame,first_step,image(b,[],2))
        frame=observe!(mem,frame,other_step,image(c,[],2))
        frame=observe!(mem,frame,return_to_start,image(home,[],3))
        @test isempty(readout(mem,frame,other_step).issued)
        frame=observe!(mem,frame,other_step,image(d,[a],3))
        frame=observe!(mem,frame,wait,frame)
        forecast=readout(mem,frame,other_step)
        @test length(forecast.issued)==1 && forecast.out==image(e,[b],3)
        frame=observe!(mem,frame,other_step,image(e,[b],3))
        @test readout(mem,frame,first_step).out==image(f,[c],3)
        frame=observe!(mem,frame,first_step,image(f,[c],3))
        @test readout(mem,frame,first_step).out==image((11n,11n),[c],3)
        indicator=period==2 ? 2 : 7
        frame=observe!(mem,frame,return_to_start,image(home,[],indicator))
        if period==3
            @test readout(mem,frame,first_step).out==image(a,[d],indicator)
        end
        visible=period==3 ? [d] : Tuple{Int,Int}[]
        frame=observe!(mem,frame,first_step,image(a,visible,indicator))
        @test only(E.track_protocol(mem.track).periods)==period
        expected=image(b,period==3 ? [e] : Tuple{Int,Int}[],indicator)
        @test readout(mem,frame,first_step).out==expected
        # A new occupation inconsistent with every prior path vetoes
        # the trajectory model while leaving the public receipt intact.
        frame=observe!(mem,frame,first_step,image(b,[(16n,11n)],indicator))
        @test isempty(readout(mem,frame,other_step).issued)
        @test isnothing(E.track_protocol(mem.track))
        @test E.rebind_withdraw!(mem,last(mem.records).event)
        @test isempty(readout(mem,frame,other_step).issued)
    end
end
end
