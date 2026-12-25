module ExtensionEffectTests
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
    issued=filter(t->t.kind==:extension && t.status==:issued,trace)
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


function fixture(height,width,pitch,swapped,mirror)
    n,m=4,4
    left=4
    start=width+left
    top=height+2
    function render(at,occupants)
        position,count=at
        f=fill(UInt8(0),top+(n+1)*height+3,start+(m+1)*pitch)
        f[top:top+n*height-1,start:start+m*pitch-1].=5
        for i in 1:n
            y=top+(i-1)*height
            f[y:y+height-1,left:start-1].=8
            f[y,start-1]=i
        end
        y=top+(position-1)*height
        f[y:y+height-1,left:start-1].=9
        f[y+1:y+height-2,left+1:start-2].=13
        for j in 1:count
            x=start+(j-1)*pitch
            f[y+1,x:x+pitch-1].=1
            f[y+1,x+1:2:x+pitch-1].=2
        end
        for ((i,j),color) in occupants
            u=top+(i-1)*height
            v=start+(j-1)*pitch
            f[u+1:u+2,v+1:v+2].=color
        end
        mirror && reverse!(f;dims=2)
        swapped ? permutedims(f) : f
    end
    render
end

@testset "可变成员与主体独立读出，单步联合位移从接触先例学习" begin
    for (h,w,p) in ((4,4,7),(6,5,8)), swapped in (false,true), mirror in (false,true)
        image=fixture(h,w,p,swapped,mirror)
        mem=E.RebindMemory()
        advance,retreat,grow,shrink=[(i,-1,-1) for i in (4,3,1,2)]
        initial=Dict((2,4)=>12,(3,4)=>7)
        frame=image((1,1),initial)
        frame=observe!(mem,frame,advance,image((2,1),initial))
        frame=observe!(mem,frame,retreat,image((1,1),initial))
        @test isnothing(mem.extension)
        frame=observe!(mem,frame,shrink,image((1,0),initial))
        @test !isnothing(mem.extension)
        frame=observe!(mem,frame,grow,image((1,1),initial))
        @test readout(mem,frame,advance).out==image((2,1),initial)
        frame=observe!(mem,frame,retreat,frame)
        frame=observe!(mem,frame,advance,image((2,1),initial))
        for i in 2:3
            @test readout(mem,frame,grow).out==image((2,i),initial)
            frame=observe!(mem,frame,grow,image((2,i),initial))
        end
        frame=observe!(mem,frame,grow,image((2,4),initial))
        @test isempty(readout(mem,frame,advance).issued)
        carried=Dict((3,4)=>12,(4,4)=>7)
        frame=observe!(mem,frame,advance,image((3,4),carried))
        focus=first(mem.extension.shape.sockets[3])
        x,y=divrem(focus-1,size(frame,1))
        a=frame[focus]
        request=[(x,y,a,8)]
        blocked=readout(mem,frame,advance;requested=request)
        @test blocked.out==frame
        @test any(e->e[2:3]==(x,y),only(blocked.issued).held)
        protected=readout(mem,frame,advance;requested=request,clock=Dict(focus=>8))
        @test all(e->e[2:3]!=(x,y),only(protected.issued).held)
        forced=Dict((x,y)=>UInt8(8))
        binding=(;writes=copy(forced),equalize=E.local_equalizer)
        trace=NamedTuple[]
        holds=E.RebindWrite[]
        E.extension_predict!(binding,mem,frame,advance,trace,holds,request,Dict{Int,Int}())
        @test only(trace).status==:conflict
        @test isempty(holds) && binding.writes==forced
        frame=observe!(mem,frame,advance,frame)
        @test readout(mem,frame,retreat).out==image((2,4),Dict((2,4)=>12,(4,4)=>7))
        frame=observe!(mem,frame,shrink,image((3,3),Dict((3,3)=>12,(4,4)=>7)))
        @test readout(mem,frame,shrink).out==image((3,2),Dict((3,2)=>12,(4,4)=>7))
        E.rebind_break!(mem)
        # A discontinuity requires an independent, exact read of all
        # current members, even when the prior pose would have matched.
        frame=image((2,0),initial)
        @test readout(mem,frame,advance).out==image((3,0),initial)
        incompatible=copy(frame)
        incompatible[first(mem.extension.shape.sockets[2])]=15
        @test isempty(readout(mem,incompatible,advance).issued)
        expanded=copy(frame)
        expanded[first(mem.extension.shape.rim)]=mem.extension.shape.bare
        @test isempty(readout(mem,expanded,advance).issued)
        frame=observe!(mem,frame,advance,frame)
        bad=readout(mem,frame,advance)
        @test isempty(bad.issued)
        @test any(r->r.kind==:extension && last(mem.records).event in r.counterexamples,bad.trace)
        @test E.rebind_withdraw!(mem,last(mem.records).event)
        @test readout(mem,frame,advance).out==image((3,0),initial)
        @test isempty(readout(E.RebindMemory(),frame,advance).issued)
    end
end
end
